"""Side-effect-free, event-driven replay of a live scheduling snapshot."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from math import inf
from time import perf_counter

from models.enums import NodeType, TaskClass, TaskState
from models.workload import TaskInstance, TaskTemplate
from services.dag_metrics import compute_live_upward_ranks
from services.ect import _get_expected_runtime, _get_startup, remaining_seconds
from services.policy import SchedulerState
from services.quantities import cpu_cores, memory_mib
from services.queue_manager import TaskEntry
from services.transfer_prediction import TransferPlan


class Infeasible(Exception):
    """An incomplete snapshot or a DAG that cannot make progress."""


@dataclass(frozen=True)
class Outcome:
    finishes: dict[str, float]
    transferred: int
    elapsed: dict[str, float]
    critical_path: dict[str, float]
    deadlines: dict[str, float]

    def score(self, objective: str, incoming: str) -> float:
        if objective == "self":
            return self.finishes[incoming]
        if objective == "global":
            return sum(self.finishes.values())
        if objective == "makespan":
            return max(self.finishes.values())
        if objective == "network":
            return self.transferred
        if objective == "balanced":
            return (self.finishes[incoming] + sum(self.finishes.values()) / len(self.finishes)) / 2
        if objective == "fairness":
            return max((self.elapsed[w] + finish) / self.critical_path[w]
                       for w, finish in self.finishes.items())
        if objective == "deadline":
            if not self.deadlines:
                raise Infeasible("no workflow deadlines supplied")
            return sum(max(0, self.elapsed[w] + self.finishes[w] - limit)
                       for w, limit in self.deadlines.items())
        raise ValueError(f"Unknown objective: {objective}")


def future_template(key, spec):
    return TaskTemplate(
        task_template_id=key, name=key, task_class=TaskClass[spec["taskClass"]],
        cpu_request=cpu_cores(spec["cpuRequest"]), memory_request=memory_mib(spec["memoryRequest"]),
        image_name=spec["image"],
        compatible_node_types=[NodeType[n] for n in spec.get("compatibleNodeTypes") or ["GENERAL"]],
        gang_group_id=spec.get("gangGroupId"), expected_output_bytes=spec.get("expectedOutputBytes", 0))


def replay(snapshot: SchedulerState, policy, until: float = inf) -> Outcome:
    """Run a private policy copy. Profiles are read-only; no binds or observations."""
    cluster, queue, templates, ready = deepcopy((
        snapshot.cluster, snapshot.queue, snapshot.workflow_templates, snapshot.sorted_tasks))
    nodes = {n.node_id: n for n in cluster.nodes}
    if not nodes:
        raise Infeasible("no workers")
    rates = cluster.bandwidth_matrix
    mean_bw = sum(rates.values()) / len(rates) if rates else cluster.default_bandwidth_bytes_per_s
    plan = (snapshot.transfer_plan.copy() if snapshot.transfer_plan else
            TransferPlan(dict(rates), min(rates.values(), default=cluster.default_bandwidth_bytes_per_s)))
    start = now = snapshot.now
    store = snapshot.profile_store
    ready = [e for e in ready if not e.workflow.paused]
    entries = {e.task.task_instance_id: e for e in ready}
    running = {}
    ends = {}
    waiting = {}
    parents = defaultdict(list)
    unfinished = defaultdict(int)
    finishes, elapsed, critical, deadlines = {}, {}, {}, {}
    transferred = 0
    for wf_id, wf in queue.admitted_workflows.items():
        tasks = {t.task_name or t.task_instance_id: t for t in wf.task_instances.values()}
        template = templates[wf.workflow_template_id]
        dag = wf.dag
        ranks = compute_live_upward_ranks(dag, store, mean_bw) if dag else {}
        for name, key in dag.get("tasks", {}).items():
            if name in tasks or wf.paused:
                continue
            if key not in template.tasks:
                spec = dag.get("resources", {}).get(key)
                if not spec:
                    raise Infeasible(f"missing resource profile for {key}")
                template.tasks[key] = future_template(key, spec)
            instance = TaskInstance(f"future:{wf_id}:{name}", wf_id, key,
                                    task_name=name, upward_rank=ranks[name])
            gang = template.tasks[key].gang_group_id
            if gang:
                instance.gang_size = sum(
                    dag.get("resources", {}).get(t, {}).get("gangGroupId") == gang
                    for t in dag["tasks"].values())
            tasks[name] = instance
            wf.task_instances[instance.task_instance_id] = instance
        if not wf.paused:
            for parent, child, kind, count in dag.get("edges", []):
                size = count if kind == "DATA" else 0
                parents[tasks[child].task_instance_id].append((tasks[parent], size))
                if tasks[parent].state == TaskState.WAITING:
                    tasks[parent].children.append((child, tasks[child].task_template_id, size))
        for task in tasks.values():
            pod = task.task_instance_id
            if task.state in (TaskState.FINISHED, TaskState.FAILED):
                continue
            if task.state == TaskState.RUNNING:
                node = nodes.get(task.assigned_node_id)
                if node is None or pod not in node.active_tasks:
                    raise Infeasible("running reservation not in inventory")
                record = node.active_tasks[pod]
                runtime = _get_expected_runtime(store, task.task_template_id, node)
                running[pod] = (task, node, runtime)
                if pod not in plan.pulls:
                    age = max(0, now - (task.start_time or record.start_time))
                    if store.contextual_predictions:
                        startup = _get_startup(store, task.task_template_id, node,
                                               template.tasks[task.task_template_id].image_name)
                        ends[pod] = now + remaining_seconds(
                            store, task.task_template_id, node, age, startup_s=startup)
                    else:
                        ends[pod] = now + max(0, (record.expected_runtime or runtime) - age)
            elif wf.paused:
                continue
            elif pod not in entries:
                waiting[pod] = (wf, task)
            if not wf.paused:
                unfinished[wf_id] += 1
        if wf_id in unfinished:
            elapsed[wf_id] = max(0, start - (wf.arrival_time if wf.arrival_time is not None else start))
            critical[wf_id] = max(1e-6, max((t.upward_rank for t in tasks.values()), default=0))
            if wf.deadline_seconds is not None:
                deadlines[wf_id] = wf.deadline_seconds

    while unfinished:
        if perf_counter() >= until:
            raise TimeoutError("forecast budget exhausted")
        for pod, (wf, task) in list(waiting.items()):
            if not all(t.state == TaskState.FINISHED for t, _ in parents[pod]):
                continue
            for parent, size in parents[pod]:
                src = parent.assigned_node_id
                if size and not src:
                    raise Infeasible("unknown input location")
                if size:
                    task.input_bytes_by_node[src] = task.input_bytes_by_node.get(src, 0) + size
            task.state = TaskState.READY
            entry = TaskEntry(task, wf, task.task_template_id, wf.priority, wf.priority, now)
            entries[pod] = entry
            ready.append(entry)
            del waiting[pod]

        queue.task_entries = ready
        queue._apply_aging(age_background=True, now=now, log=False)
        ready.sort(key=lambda e: (-e.effective_priority.value, e.enqueue_time))
        state = replace(snapshot, cluster=cluster, queue=queue, workflow_templates=templates,
                        now=now, sorted_tasks=ready,
                        transfer_plan=plan if snapshot.transfer_plan is not None else None)
        actions = policy.decide(state)
        for action in actions.place:
            pod = action.task_instance_id
            entry = entries.pop(pod)
            task = entry.task
            node = nodes[action.node_id]
            task.state, task.assigned_node_id, task.start_time = TaskState.RUNNING, node.node_id, now
            node.active_tasks[pod].start_time = now
            startup = action.prediction["startup_s"]
            runtime = _get_expected_runtime(store, entry.task_template_id, node)
            running[pod] = (task, node, runtime)
            if state.transfer_plan is None:
                plan.add(pod, node.node_id, task.input_bytes_by_node, startup)
            if pod not in plan.pulls:
                ends[pod] = now + startup + runtime
            transferred += sum(size for src, size in task.input_bytes_by_node.items()
                               if src != node.node_id)
            policy.binding_result(action, True)
        ready = [entry for entry in ready if entry.task.task_instance_id in entries]
        transfer_end = min((now + duration + plan.pulls[pod].delay
                            for pod, duration in plan.durations().items()), default=inf)
        next_time = min(transfer_end, min(ends.values(), default=inf))
        if next_time == inf:
            raise Infeasible("unfinished DAG with no feasible event")
        delta = max(0, next_time - now)
        # Absolute epoch timestamps can round just below a transfer boundary.
        if transfer_end == next_time:
            delta += 1e-6
        queue.update_vruntime(cluster, delta)
        for pod in plan.advance(delta):
            if pod in running:
                ends[pod] = now + delta + running[pod][2]
        now += delta
        for pod, finish in list(ends.items()):
            if finish > now:
                continue
            del ends[pod]
            task, node, _ = running.pop(pod)
            node.unregister_task(pod)
            task.state = TaskState.FINISHED
            wf_id = task.workflow_instance_id
            if wf_id in unfinished:
                unfinished[wf_id] -= 1
                if unfinished[wf_id] == 0:
                    finishes[wf_id] = now - start
                    del unfinished[wf_id]
    return Outcome(finishes, transferred, elapsed, critical, deadlines)
