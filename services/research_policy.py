"""Opt-in live research variants, deliberately outside the default portfolio."""
from functools import lru_cache, partial
from math import inf

from services.ect import _get_expected_runtime, _get_startup
from services.forecast import future_template
from services.policy import (
    ActionSet, AdaptivePolicy, CapacityAwareHEFTRAPolicy, HEFTPolicy, HoldAction,
    estimated_finish, feasible_nodes, place_units, scheduling_units, task_template_for,
)


class OptimisticCostPolicy(HEFTPolicy):
    """PEFT: rank by mean optimistic cost table, place by EFT plus OCT."""

    def order(self, state):
        self.table = {}
        for entry in state.sorted_tasks:
            wf = entry.workflow
            if wf.workflow_instance_id not in self.table:
                self.table[wf.workflow_instance_id] = self._table(state, wf)
        return sorted(state.sorted_tasks, key=lambda e: (
            -self._rank(e), e.enqueue_time))

    def _rank(self, entry):
        row = self.table[entry.workflow.workflow_instance_id].get(entry.task.task_name, {})
        return sum(row.values()) / len(row) if row else entry.task.upward_rank

    @staticmethod
    def _table(state, wf):
        dag = wf.dag
        templates = dict(state.workflow_templates[wf.workflow_template_id].tasks)
        for key, spec in dag.get("resources", {}).items():
            if key not in templates:
                templates[key] = future_template(key, spec)
        successors = {name: [] for name in dag.get("tasks", {})}
        for parent, child, kind, size in dag.get("edges", []):
            successors[parent].append((child, size if kind == "DATA" else 0))
        visiting = set()

        @lru_cache(None)
        def oct_cost(name, source):
            if name in visiting:
                raise ValueError(f"Cyclic workflow through {name}")
            visiting.add(name)
            result = 0.0
            for child, size in successors[name]:
                key = dag["tasks"][child]
                spec = templates.get(key)
                best = inf
                for node in state.cluster.nodes:
                    if spec and (node.node_type not in spec.compatible_node_types
                                 or spec.cpu_request > node.total_cpu
                                 or spec.memory_request > node.total_memory):
                        continue
                    cost = (_get_expected_runtime(state.profile_store, key, node)
                            + _get_startup(state.profile_store, key, node)
                            + size / state.cluster.get_bandwidth(source, node.node_id)
                            + oct_cost(child, node.node_id))
                    best = min(best, cost)
                if best != inf:
                    result = max(result, best)
            visiting.remove(name)
            return result

        return {name: {n.node_id: oct_cost(name, n.node_id) for n in state.cluster.nodes}
                for name in successors}

    def score(self, state, entry, node, tmpl):
        row = self.table[entry.workflow.workflow_instance_id].get(entry.task.task_name, {})
        return estimated_finish(state, entry, node, tmpl) + row.get(node.node_id, 0)


class AdaptiveCapacityPolicy(CapacityAwareHEFTRAPolicy):
    """Adaptive-NP ordering and risk adjustment with capacity-aware lookahead."""

    def __init__(self):
        super().__init__()
        self.adaptive = AdaptivePolicy()

    def order(self, state):
        return self.adaptive.order(state)

    def score(self, state, entry, node, tmpl):
        adjustment = (self.adaptive.score(state, entry, node, tmpl)
                      - estimated_finish(state, entry, node, tmpl))
        return super().score(state, entry, node, tmpl) + adjustment


class MarginalPlacement(HEFTPolicy):
    """One-step IAMP: charge the largest predicted displacement per competing DAG."""

    def score(self, state, entry, node, tmpl):
        own = estimated_finish(state, entry, node, tmpl)
        penalties = {}
        for other in state.sorted_tasks:
            if other.workflow is entry.workflow or any(
                    other.task.task_instance_id in n.active_tasks for n in state.cluster.nodes):
                continue
            spec = task_template_for(state, other)
            possible = feasible_nodes(state.cluster, spec)
            if node not in possible or (node.free_cpu >= tmpl.cpu_request + spec.cpu_request
                                        and node.free_memory >= tmpl.memory_request + spec.memory_request):
                continue
            here = estimated_finish(state, other, node, spec)
            alternative = min((estimated_finish(state, other, n, spec)
                               for n in possible if n is not node), default=inf)
            delay = max(0, min(own - state.now, alternative - here))
            key = other.workflow.workflow_instance_id
            penalties[key] = max(penalties.get(key, 0), delay)
        return own + sum(penalties.values())


class TransferOrWait(HEFTPolicy):
    """Bounded non-preemptive delay for inputs resident on a busy worker."""

    def decide(self, state):
        units, holds = scheduling_units(state, self.order(state))
        actions = ActionSet(hold=holds)
        for unit in units:
            entry = unit[0]
            spec = task_template_for(state, entry)
            possible = feasible_nodes(state.cluster, spec)
            if len(unit) == 1 and possible and entry.task.input_bytes_by_node:
                earliest = min(self.score(state, entry, n, spec) for n in possible)
                if self._wait(state, entry, spec, earliest):
                    actions.hold.append(HoldAction(entry.task.task_instance_id, "wait_for_local_input"))
                    continue
            place_units(state, [unit], partial(self.choose, state), actions)
        return actions

    def _wait(self, state, entry, spec, earliest):
        for node in state.cluster.nodes:
            if node.node_id not in entry.task.input_bytes_by_node or node.node_type not in spec.compatible_node_types:
                continue
            cpu, memory = node.free_cpu, node.free_memory
            if cpu >= spec.cpu_request and memory >= spec.memory_request:
                continue
            releases = sorted((max(0, rt.start_time + rt.expected_runtime - state.now),
                               rt.cpu_request, rt.memory_request)
                              for rt in node.active_tasks.values() if rt.expected_runtime is not None)
            for wait, cores, mib in releases:
                cpu += cores
                memory += mib
                if cpu >= spec.cpu_request and memory >= spec.memory_request:
                    if (0 < wait <= 30 - (state.now - entry.enqueue_time)
                            and wait + self.score(state, entry, node, spec) < earliest):
                        return True
                    break
        return False


class FanoutReplication(CapacityAwareHEFTRAPolicy):
    """FAPR: one producer copy per destination rather than one per sibling."""

    def _lookahead(self, state, entry, node, own_finish):
        remote = set()
        latest = own_finish
        slots = {n.node_id: [n.free_cpu, n.free_memory] for n in state.cluster.nodes}
        templates = state.workflow_templates[entry.workflow.workflow_template_id].tasks
        for _, key, size in sorted(entry.task.children):
            spec = templates.get(key)
            if not spec and key in entry.workflow.dag.get("resources", {}):
                spec = future_template(key, entry.workflow.dag["resources"][key])
            spec = spec or task_template_for(state, entry)
            options = []
            for candidate in state.cluster.nodes:
                dest = candidate.node_id
                cpu, mem = slots[dest]
                if candidate.node_type not in spec.compatible_node_types or cpu < spec.cpu_request or mem < spec.memory_request:
                    continue
                destinations = remote | ({dest} if dest != node.node_id and size else set())
                cost = (_get_expected_runtime(state.profile_store, key, candidate)
                        + _get_startup(state.profile_store, key, candidate))
                if dest != node.node_id and size:
                    cost += size * len(destinations) / self._bandwidth(state, node.node_id, dest)
                options.append((cost, dest))
            if not options:
                return super()._lookahead(state, entry, node, own_finish)
            cost, dest = min(options)
            if dest != node.node_id and size:
                remote.add(dest)
            slots[dest][0] -= spec.cpu_request
            slots[dest][1] -= spec.memory_request
            latest = max(latest, own_finish + cost)
        return latest


class InterferenceAwareDataScheduling(TransferOrWait):
    """Combined variant: bounded waiting, fan-out placement and marginal cost."""

    def __init__(self):
        self.marginal = MarginalPlacement()
        self.fanout = FanoutReplication()

    def score(self, state, entry, node, tmpl):
        own = self.marginal.score(state, entry, node, tmpl)
        return self.fanout._lookahead(state, entry, node, own)


EXPERIMENTAL = {
    "peft": OptimisticCostPolicy,
    "adaptive-ra-cap": AdaptiveCapacityPolicy,
    "iamp": MarginalPlacement,
    "tows": TransferOrWait,
    "fapr": FanoutReplication,
    "iadcs": InterferenceAwareDataScheduling,
}
