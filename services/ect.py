"""
ECT (Expected Completion Time) calculator.

Pure functions — no state. This is the heart of ProblemSpecification.md §8.5:

    ECT(τ, n | A) = t_ready(τ | A) + startup(τ, n) + transfer(τ, n | A) + μ_{τ,n,b}

Used by AdaptivePolicy to score every (task, node) candidate and by the
action-set builder to compute J(A).

See ImplementationArchitecture.md Part V.4.
"""

from __future__ import annotations

import math
from statistics import median
from typing import Dict, Optional, Tuple

from models.cluster import Node, ClusterScenario
from models.enums import DependencyType, TaskState
from models.profile import MIN_OBSERVATIONS_PER_NODE, Observation, estimate_recent
from models.workload import (
    TaskInstance, TaskTemplate, WorkflowInstance, WorkflowTemplate,
)
from models.profile_store import ProfileStore
from services.data_placement import DataPlacement
from services.transfer_prediction import TransferPlan


# ---------------------------------------------------------------------------
# Default fallbacks when ProfileStore has no data for a (task, node) pair.
# ---------------------------------------------------------------------------
DEFAULT_STARTUP_S = 2.0
DEFAULT_RUNTIME_S = 10.0


def _observations(store: ProfileStore, template_id: str, node: Node) -> list[Observation]:
    profile = store.get_profile(template_id)
    metrics = profile.metrics_by_node.get(node.node_id) if profile else None
    return metrics.observations if metrics else []


def _context(cpu: float, memory: float, headroom: Optional[float]) -> tuple:
    return (
        "low" if cpu < 0.3 else "high" if cpu > 0.7 else "medium",
        "low" if memory < 0.5 else "high",
        None if headroom is None else
        "low" if headroom < 10 else "high" if headroom > 25 else "medium",
    )


def _runtime_samples(observations: list[Observation], node: Node) -> tuple[list[float], str]:
    """§11.3: drop temperature, memory, then CPU as the sample gets sparse."""
    key = _context(node.cpu_usage_ratio, node.memory_usage_ratio, node.thermal_headroom)
    rows = [
        (_context(o.node_cpu_at_start, o.node_memory_at_start,
                  node.thermal_throttle_temp_c - o.temperature_at_start
                  if o.temperature_at_start is not None else None), o.runtime)
        for o in observations if math.isfinite(o.runtime) and o.runtime >= 0
    ]
    for depth in range(3 if key[2] is not None else 2, 0, -1):
        values = [runtime for context, runtime in rows if context[:depth] == key[:depth]]
        if len(values) >= MIN_OBSERVATIONS_PER_NODE:
            return values, "/".join(key[:depth])
    return [runtime for _, runtime in rows], "node" if rows else "default"


def _startup_samples(observations: list[Observation], node: Node, image_name: str):
    warm = image_name in node.warm_images if image_name else None
    valid = [o for o in observations if math.isfinite(o.startup) and o.startup >= 0]
    matches = [o.startup for o in valid if warm is not None and o.image_warm is warm
               and (not o.image_name or o.image_name == image_name)]
    return matches or [o.startup for o in valid], warm, len(matches)


def prediction_diagnostics(store: ProfileStore, task_template_id: str, node: Node,
                           image_name: str = "") -> dict:
    """Contextual predictions for opt-in scoring or shadow diagnostics."""
    observations = _observations(store, task_template_id, node)
    runtimes, context = _runtime_samples(observations, node)
    startups, warm, matches = _startup_samples(observations, node, image_name)
    runtime = estimate_recent(runtimes, DEFAULT_RUNTIME_S)
    startup = estimate_recent(startups, DEFAULT_STARTUP_S)
    return {
        "cpu_ratio": node.cpu_usage_ratio, "memory_ratio": node.memory_usage_ratio,
        "runtime_bucket": context, "runtime_s": runtime.value,
        "runtime_samples": runtime.samples, "runtime_confidence": runtime.confidence,
        "runtime_uncertainty_s": runtime.uncertainty, "runtime_drift": runtime.drifting,
        "image_warm": warm, "image_samples": matches, "startup_s": startup.value,
        "startup_samples": startup.samples, "startup_confidence": startup.confidence,
        "startup_uncertainty_s": startup.uncertainty, "startup_drift": startup.drifting,
    }


def remaining_seconds(store: ProfileStore, task_template_id: str, node: Node,
                      elapsed_s: float, *, startup_s: float = 0.0,
                      transfer_s: float = 0.0) -> float:
    """Condition on still running; elapsed is measured from bind, not queue entry."""
    elapsed = max(0.0, elapsed_s)
    overhead = startup_s + transfer_s
    if not store.contextual_predictions:
        return max(0.0, overhead + _get_expected_runtime(store, task_template_id, node) - elapsed)
    values, _ = _runtime_samples(_observations(store, task_template_id, node), node)
    estimate = estimate_recent(values, DEFAULT_RUNTIME_S)
    survivors = [v for v in values[-estimate.samples:] if overhead + v > elapsed]
    runtime = median(survivors) if survivors else estimate.value
    return max(0.0, overhead + runtime - elapsed)


def _get_expected_runtime(store: ProfileStore, task_template_id: str,
                          node: Node) -> float:
    """Median runtime from the profile store, or a cold-start default.

    When the node has a current temperature reading, prefer the
    thermal-bucketed median so hot/cold contexts are scored separately.
    """
    if store.contextual_predictions:
        values, _ = _runtime_samples(_observations(store, task_template_id, node), node)
        return estimate_recent(values, DEFAULT_RUNTIME_S).value
    if node.cpu_temperature is not None:
        # Lazy import to avoid a circular dependency at module import time.
        from services.thermal import ThermalCollector
        bucket = ThermalCollector.thermal_bucket(
            node.cpu_temperature, node.cooling_class)
        bucketed = store.get_bucketed_runtime(
            task_template_id, node.node_id, bucket)
        if bucketed is not None:
            return bucketed
    rt = store.get_node_median_runtime(task_template_id, node.node_id)
    if rt is not None:
        return rt
    return DEFAULT_RUNTIME_S


def _get_startup(store: ProfileStore, task_template_id: str,
                 node: Node, image_name: str = "") -> float:
    """Median startup from the profile store, or a default."""
    if store.contextual_predictions:
        values, _, _ = _startup_samples(_observations(store, task_template_id, node),
                                        node, image_name)
        return estimate_recent(values, DEFAULT_STARTUP_S).value
    profile = store.get_profile(task_template_id)
    if profile and node.node_id in profile.metrics_by_node:
        m = profile.metrics_by_node[node.node_id]
        if m.count > 0:
            return m.median_startup
    return DEFAULT_STARTUP_S


# ---------------------------------------------------------------------------
# Transfer cost
# ---------------------------------------------------------------------------

def transfer_seconds(task: TaskInstance, tmpl: TaskTemplate,
                     node: Node, wf: WorkflowInstance,
                     wf_tmpl: WorkflowTemplate,
                     dp: DataPlacement,
                     bw_matrix: Dict[Tuple[str, str], float],
                     cluster: ClusterScenario) -> float:
    """
    Sum of (bytes / bandwidth) for every DATA-edge parent whose output is
    NOT resident on ``node``. Zero when all parents ran on the same node
    (Channel C) or when there are no DATA edges.

    Falls back to ``parent_instance.assigned_node_id`` when the DataPlacement
    registry has no record (typical in simulation, where the data plane is
    stubbed). This keeps the ECT estimate honest about co-location.
    """
    if task.input_bytes_by_node:
        return sum(
            size_bytes / cluster.get_bandwidth(producer_node, node.node_id)
            for producer_node, size_bytes in task.input_bytes_by_node.items()
            if producer_node != node.node_id and size_bytes > 0
        )

    total = 0.0
    for edge in wf_tmpl.edges:
        if edge.child_task_id != task.task_template_id:
            continue
        if edge.dependency_type != DependencyType.DATA:
            continue

        parent_instance = wf.task_instances.get(edge.parent_task_id)
        if parent_instance is None:
            continue

        for field_name in edge.data_field_names:
            # Where does this field currently live?
            producer_node = dp.get_producer_node(
                wf.workflow_instance_id, edge.parent_task_id, field_name)

            # Fallback: the parent's actual assigned node (set when the
            # engine dispatched it). Zero-cost if same as candidate node.
            if producer_node is None:
                producer_node = parent_instance.assigned_node_id

            if producer_node is None:
                # Parent hasn't run yet; use template hint for bytes, assume
                # worst-case: it will run on a different node.
                size = edge.expected_bytes_by_field.get(
                    field_name, tmpl.expected_output_bytes)
                bw = cluster.default_bandwidth_bytes_per_s
                if size > 0 and bw > 0:
                    total += size / bw
                continue

            if producer_node == node.node_id:
                continue  # Channel C — same node, zero cost

            size = dp.get_output_size(
                wf.workflow_instance_id, edge.parent_task_id, field_name)
            if size <= 0:
                size = edge.expected_bytes_by_field.get(
                    field_name, tmpl.expected_output_bytes)

            bw = cluster.get_bandwidth(producer_node, node.node_id)
            if size > 0 and bw > 0:
                total += size / bw

    return total


# ---------------------------------------------------------------------------
# Single-task ECT
# ---------------------------------------------------------------------------

def task_finish_time(task: TaskInstance, tmpl: TaskTemplate,
                     node: Node, wf: WorkflowInstance,
                     wf_tmpl: WorkflowTemplate,
                     store: ProfileStore, dp: DataPlacement,
                     cluster: ClusterScenario,
                     now: float,
                     occupancy: Optional[Dict[str, float]] = None,
                     transfer_plan: Optional[TransferPlan] = None) -> float:
    """
    Predicted wall-clock time at which ``task`` finishes if placed on ``node``
    now. ``occupancy`` is a per-node "earliest free at" map the planner has
    accumulated (from earlier placements in the same tick).
    """
    occ = occupancy or {}
    t_ready = max(now, occ.get(node.node_id, now))
    startup = _get_startup(store, task.task_template_id, node, tmpl.image_name)
    if transfer_plan is not None and task.input_bytes_by_node:
        xfer = transfer_plan.estimate(task.task_instance_id, node.node_id,
                                      task.input_bytes_by_node, t_ready - now + startup)
    else:
        xfer = transfer_seconds(task, tmpl, node, wf, wf_tmpl, dp, {}, cluster)
    runtime = _get_expected_runtime(store, task.task_template_id, node)
    return t_ready + startup + xfer + runtime


# ---------------------------------------------------------------------------
# Workflow-level ECT (critical-path finish time under a partial plan)
# ---------------------------------------------------------------------------

def workflow_ect(wf: WorkflowInstance, wf_tmpl: WorkflowTemplate,
                 store: ProfileStore,
                 plan: Dict[str, str],
                 cluster: ClusterScenario,
                 dp: DataPlacement,
                 now: float) -> float:
    """
    Critical-path finish time for a workflow given a (partial) plan mapping
    task_template_id → node_id.  Tasks not in ``plan`` use the best predicted
    node (argmin ECT across compatible nodes).
    """
    # Build finish-time map bottom-up through the DAG.
    finish: Dict[str, float] = {}
    nodes_by_id = {n.node_id: n for n in cluster.nodes}

    def _finish(task_id: str) -> float:
        if task_id in finish:
            return finish[task_id]

        task_inst = wf.task_instances.get(task_id)
        if task_inst is None:
            return now

        # Already finished — use actual finish time.
        if task_inst.finish_time is not None:
            finish[task_id] = task_inst.finish_time
            return task_inst.finish_time

        tmpl = wf_tmpl.tasks[task_id]

        if (store.contextual_predictions and task_inst.state == TaskState.RUNNING
                and task_inst.start_time is not None
                and task_inst.assigned_node_id in nodes_by_id):
            node = nodes_by_id[task_inst.assigned_node_id]
            finish[task_id] = now + remaining_seconds(
                store, task_id, node, now - task_inst.start_time,
                startup_s=_get_startup(store, task_id, node, tmpl.image_name),
                transfer_s=transfer_seconds(task_inst, tmpl, node, wf, wf_tmpl, dp, {}, cluster))
            return finish[task_id]

        # t_ready = max(parent finish times)
        parents = [e.parent_task_id for e in wf_tmpl.edges
                   if e.child_task_id == task_id]
        t_ready = max((_finish(pid) for pid in parents), default=now)
        if store.contextual_predictions:
            t_ready = max(t_ready, now)

        # Which node?
        nid = plan.get(task_id)
        if nid and nid in nodes_by_id:
            node = nodes_by_id[nid]
        else:
            # Pick the best predicted node.
            best_cost = float("inf")
            node = cluster.nodes[0] if cluster.nodes else None
            for n in cluster.nodes:
                if n.node_type not in tmpl.compatible_node_types:
                    continue
                c = _get_expected_runtime(store, task_id, n)
                if c < best_cost:
                    best_cost = c
                    node = n

        startup = _get_startup(store, task_id, node, tmpl.image_name)
        xfer = transfer_seconds(
            task_inst, tmpl, node, wf, wf_tmpl, dp, {}, cluster)
        runtime = _get_expected_runtime(store, task_id, node)
        ft = t_ready + startup + xfer + runtime
        finish[task_id] = ft
        return ft

    # The workflow ECT is the max of all leaf-task (sink) finish times; a sink
    # is a task that is never the parent of an edge.
    all_parents = {e.parent_task_id for e in wf_tmpl.edges}
    all_tasks = set(wf_tmpl.tasks.keys())
    leaves = all_tasks - all_parents
    if not leaves:
        leaves = all_tasks
    return max((_finish(tid) for tid in leaves), default=now)
