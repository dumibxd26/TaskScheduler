"""Forecast-based workflow policy selection (FWPS), with a non-acting shadow mode."""
from __future__ import annotations

import json
import math
import os
import time
from copy import deepcopy

from services.forecast import Infeasible, replay
from services.ect import prediction_diagnostics
from services.workflow_policy import WorkflowRoundRobinPolicy


OBJECTIVES = ("self", "global", "makespan", "fairness", "balanced", "network", "deadline")
CANDIDATES = ("heft-ra-cap", "eft", "heft", "adaptive-no-preempt")


class ForecastPolicy(WorkflowRoundRobinPolicy):
    def __init__(self, *, objective="global", shadow=False, arbitration="round-robin",
                 budget_ms=100.0, margin=0.05, reforecast=False, interference=None):
        super().__init__(arbitration=arbitration)
        if objective not in OBJECTIVES:
            raise ValueError(f"Unknown TS_OBJECTIVE: {objective}")
        if not math.isfinite(budget_ms) or budget_ms <= 0 or not 0 <= margin < 1:
            raise ValueError("FWPS requires a positive budget and a margin in [0,1)")
        if interference is not None and not 0 <= interference <= 1:
            raise ValueError("FWPS interference budget must be in [0,1]")
        self.objective = objective
        self.shadow = shadow
        self.budget_ms = budget_ms
        self.margin = margin
        self.reforecast = reforecast
        self.interference = interference
        self.decisions = {}
        self._links = {}
        self._nodes = set()
        self._dirty = set()
        self._restored = {}
        self.changed = False

    def saved_assignments(self):
        return {d["uid"]: {"workflow": name, "selected": d["selected"],
                           "objective": self.objective, "shadow": self.shadow}
                for name, d in self.decisions.items() if d["uid"]}

    def restore(self, records):
        self._restored = {uid: row for uid, row in records.items()
                          if row.get("objective") == self.objective and row.get("shadow") == self.shadow
                          and row.get("selected") in CANDIDATES}

    @classmethod
    def configured(cls, mode):
        cap = os.getenv("TS_INTERFERENCE_BUDGET", "0.1" if mode == "ibws" else "")
        return cls(objective=os.getenv("TS_OBJECTIVE", "global"), shadow=mode == "fwps-shadow",
                   arbitration=os.getenv("TS_ARBITRATION", "round-robin"),
                   budget_ms=float(os.getenv("TS_FORECAST_BUDGET_MS", "100")),
                   margin=float(os.getenv("TS_FORECAST_MARGIN", "0.05")),
                   reforecast=os.getenv("TS_REFORECAST", "off") == "on",
                   interference=float(cap) if cap else None)

    def forget(self, workflow_id):
        super().forget(workflow_id)
        self._assignments.pop(workflow_id, None)
        self.decisions.pop(workflow_id, None)
        self._dirty.discard(workflow_id)
        self.changed = True

    def _candidate(self, name, candidate):
        arbiter = WorkflowRoundRobinPolicy({**self._assignments, name: candidate}, self.arbitration)
        arbiter._rotation = deepcopy(self._rotation)
        arbiter._egress._recent_flows = list(self._egress._recent_flows)
        return arbiter

    def _select(self, state, wf, trigger):
        start = time.perf_counter()
        until = start + self.budget_ms / 1000
        name = wf.workflow_instance_id
        baseline = self.policy_for(name)
        results = {}
        recommended = baseline
        reason = "forecast"
        uncertainty = 0.0
        try:
            for candidate in CANDIDATES:
                outcome = replay(state, self._candidate(name, candidate), until)
                results[candidate] = {
                    "score": outcome.score(self.objective, name),
                    "finishes": outcome.finishes, "bytes": outcome.transferred,
                }
            if time.perf_counter() > until:
                raise TimeoutError("forecast budget exhausted")
            reference = results[baseline]
            eligible = []
            for label, result in results.items():
                delay = max((finish / max(1e-6, reference["finishes"][other]) - 1
                             for other, finish in result["finishes"].items() if other != name),
                            default=0)
                result["max_neighbor_delay"] = max(0, delay)
                if self.interference is None or delay <= self.interference:
                    eligible.append(label)
            best = min(eligible, key=lambda label: results[label]["score"])
            unknown = False
            for key in set(wf.dag.get("tasks", {}).values() or
                           [task.task_template_id for task in wf.task_instances.values()]):
                template = state.workflow_templates[wf.workflow_template_id].tasks.get(key)
                for node in state.cluster.nodes:
                    if template and node.node_type not in template.compatible_node_types:
                        continue
                    quality = prediction_diagnostics(state.profile_store, key, node)
                    if quality["runtime_samples"] < 3 or quality["runtime_drift"]:
                        unknown = True
                    spread = quality["runtime_uncertainty_s"] or 0
                    uncertainty = max(uncertainty, min(1, spread / max(quality["runtime_s"], 1e-6)))
            if unknown:
                reason = "uncalibrated task"
            elif results[best]["score"] >= reference["score"] * (1 - max(self.margin, uncertainty)):
                reason = "no material gain"
            else:
                recommended = best
        except (Infeasible, TimeoutError, KeyError, ValueError, RecursionError) as exc:
            reason = f"fallback: {exc}"
        selected = baseline if self.shadow else recommended
        self._assignments[name] = selected
        decision = dict(workflow=name, uid=wf.uid, objective=self.objective,
                        trigger=trigger, at=state.now, priority=wf.priority.name,
                        recommended=recommended, selected=selected, shadow=self.shadow,
                        minimum_gain=max(self.margin, uncertainty),
                        reason=reason, candidates=results, arbitration=self.arbitration,
                        elapsed_ms=(time.perf_counter() - start) * 1000)
        self.decisions[name] = decision
        self.changed = True
        print(f"[FWPS] {json.dumps(decision, allow_nan=False)}")

    def decide(self, state):
        nodes = {n.node_id for n in state.cluster.nodes}
        rates = state.transfer_plan.rates if state.transfer_plan else state.cluster.bandwidth_matrix
        if self.reforecast and (nodes != self._nodes or rates.keys() != self._links.keys()
                or any(abs(rate / self._links[link] - 1) > 0.3 for link, rate in rates.items())):
            self._dirty.update(self.decisions)
        self._links, self._nodes = dict(rates), nodes
        active = {e.workflow.workflow_instance_id: e.workflow for e in state.sorted_tasks
                  if not e.workflow.paused}
        for name, wf in active.items():
            last = self.decisions.get(name)
            restored = self._restored.pop(wf.uid, None)
            if restored and restored["workflow"] == name and not last:
                self._assignments[name] = restored["selected"]
                self.decisions[name] = dict(**restored, uid=wf.uid, priority=wf.priority.name,
                                            at=state.now, trigger="restart")
                continue
            if not last:
                self._select(state, wf, "admission")
            elif self.reforecast and state.now - last["at"] >= 10:
                if last["priority"] != wf.priority.name:
                    self._select(state, wf, "priority")
                elif name in self._dirty:
                    self._select(state, wf, "cluster-change")
                self._dirty.discard(name)
        return super().decide(state)
