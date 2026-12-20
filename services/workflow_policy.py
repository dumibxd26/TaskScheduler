"""Priority-aware workflow arbitration over non-preemptive placement policies."""

from __future__ import annotations

import json
import os
from collections import OrderedDict, defaultdict, deque
from dataclasses import replace
from functools import partial

from models.enums import PriorityClass
from services.policy import (
    ActionSet, AdaptivePolicy, CapacityAwareHEFTRAPolicy, EFTPolicy, HEFTPolicy,
    PlaceAction, Policy, SchedulerState, ScoredPolicy, place_units, scheduling_units,
)
from services.queue_manager import TaskEntry


class WorkflowRoundRobinPolicy(Policy):
    """Give each ready workflow one feasible unit per round within a priority."""

    age_background = True

    def __init__(self, assignments: dict[str, str] | None = None,
                 arbitration: str = "round-robin"):
        if arbitration not in ("round-robin", "weighted-fair", "shortest-path"):
            raise ValueError(f"Unknown workflow arbitration: {arbitration}")
        self.arbitration = arbitration
        self._egress = CapacityAwareHEFTRAPolicy()
        self._policies: dict[str, ScoredPolicy] = {
            "eft": EFTPolicy(),
            "heft": HEFTPolicy(),
            "heft-ra-cap": self._egress,
            "adaptive-no-preempt": AdaptivePolicy(),
        }
        self._assignments = dict(assignments or {})
        for workflow, label in self._assignments.items():
            if not workflow or not isinstance(label, str) or label not in self._policies:
                raise ValueError(f"Invalid workflow policy assignment {workflow!r}: {label!r}")
        self._default = self._assignments.pop("*", "heft-ra-cap")
        self._rotation: dict[PriorityClass, OrderedDict[str, None]] = {}
        self._turns: dict[str, tuple[PriorityClass, str]] = {}

    @classmethod
    def from_env(cls) -> WorkflowRoundRobinPolicy:
        assignments = json.loads(os.environ.get("TS_WORKFLOW_POLICIES", "{}"))
        if not isinstance(assignments, dict):
            raise ValueError("TS_WORKFLOW_POLICIES must map workflow names to policies")
        return cls(assignments, os.environ.get("TS_ARBITRATION", "round-robin"))

    def forget(self, workflow_id: str) -> None:
        for rotation in self._rotation.values():
            rotation.pop(workflow_id, None)

    def policy_for(self, workflow_id: str) -> str:
        return self._assignments.get(workflow_id, self._default)

    def decide(self, state: SchedulerState) -> ActionSet:
        actions = ActionSet()
        self._turns.clear()
        self._egress.begin_tick(state)
        groups: dict[str, list[TaskEntry]] = defaultdict(list)
        for entry in state.sorted_tasks:
            if entry.workflow.paused:
                continue
            groups[entry.workflow.workflow_instance_id].append(entry)

        tiers: dict[PriorityClass, dict[str, deque[list[TaskEntry]]]] = defaultdict(dict)
        for workflow, entries in groups.items():
            policy = self._policies[self.policy_for(workflow)]
            ordered = policy.order(replace(state, sorted_tasks=entries))
            units, holds = scheduling_units(state, ordered)
            actions.hold.extend(holds)
            for unit in units:
                # An aged member cannot split an atomic gang across priority tiers.
                priority = max(entry.effective_priority for entry in unit)
                tiers[priority].setdefault(workflow, deque()).append(unit)

        for priority in list(self._rotation):
            if priority not in tiers:
                del self._rotation[priority]
        for priority in sorted(tiers, reverse=True):
            queues = tiers[priority]
            rotation = self._rotation.setdefault(priority, OrderedDict())
            for workflow in list(rotation):
                if workflow not in queues:
                    del rotation[workflow]
            for workflow in queues:
                rotation.setdefault(workflow, None)

            remaining = deque(rotation)
            service = {name: groups[name][0].workflow.vruntime for name in queues}
            while remaining:
                if self.arbitration == "weighted-fair":
                    first = min(remaining, key=lambda n: service[n] / groups[n][0].workflow.weight)
                    remaining.rotate(-remaining.index(first))
                elif self.arbitration == "shortest-path":
                    first = min(remaining, key=lambda n: max(
                        e.task.upward_rank for unit in queues[n] for e in unit))
                    remaining.rotate(-remaining.index(first))
                workflow = remaining.popleft()
                label = self.policy_for(workflow)
                choose = partial(self._policies[label].choose, state)
                pending = queues[workflow]
                while pending:
                    before = len(actions.place)
                    place_units(state, [pending.popleft()], choose, actions, egress=self._egress)
                    if len(actions.place) == before:
                        continue  # Try a smaller unit before yielding the turn.
                    for action in actions.place[before:]:
                        action.prediction["workflow_policy"] = label
                        action.prediction["effective_priority"] = priority.name
                        action.prediction["arbitration"] = self.arbitration
                        if self.arbitration == "weighted-fair":
                            node = next(n for n in state.cluster.nodes if n.node_id == action.node_id)
                            service[workflow] += (node.active_tasks[action.task_instance_id].cpu_request
                                                  / sum(n.total_cpu for n in state.cluster.nodes))
                        self._turns[action.task_instance_id] = (priority, workflow)
                    if pending:
                        remaining.append(workflow)
                    break
        return actions

    def binding_result(self, action: PlaceAction, succeeded: bool) -> None:
        self._egress.binding_result(action, succeeded)
        priority, workflow = self._turns.pop(action.task_instance_id)
        if succeeded:
            self._rotation[priority].move_to_end(workflow)
