"""Summarize one completed run and evaluate admission choices against measured holdouts."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from graphlib import TopologicalSorter
from pathlib import Path

from run_k8s_experiment import epoch, holdout_assignments, trial_schedule, write_results
from services.forecast import Outcome


def critical_paths(calibration, batch):
    """Freeze fairness denominators from calibration, not the candidate outcomes."""
    samples = defaultdict(list)
    for workflow in calibration["workflows"]:
        for task in workflow["tasks"]:
            if task["state"] == "FINISHED":
                samples[task["template"]].append(task["metrics"]["runtime_seconds"])
    paths = {}
    for workflow in batch["workflows"]:
        tasks = {t["name"]: t for t in workflow["tasks"]}
        parents = {name: [d["parent"] for d in task.get("dependsOn", [])]
                   for name, task in tasks.items()}
        ends = {}
        for name in TopologicalSorter(parents).static_order():
            duration = statistics.median(samples[tasks[name]["template"]])
            ends[name] = duration + max((ends[p] for p in parents[name]), default=0)
        paths[workflow["name"]] = max(ends.values())
    return paths


def actual_score(trial, batch, objective, target, paths):
    workflows = {w["shape"]: w for w in trial["workflows"]}
    times = {shape: w["response_seconds"] for shape, w in workflows.items()}
    deadlines = {w["name"]: w["deadlineSeconds"] for w in batch["workflows"]
                 if "deadlineSeconds" in w}
    elapsed = {shape: 0 for shape in times}
    transferred = 0
    if objective == "makespan":
        start = min(w["admitted_epoch"] for w in workflows.values())
        times = {shape: w["completion_epoch"] - start for shape, w in workflows.items()}
    if objective == "deadline":
        elapsed = {shape: w["admitted_epoch"] - epoch(w["creation_timestamp"])
                   for shape, w in workflows.items()}
    if objective == "network":
        for workflow in workflows.values():
            for task in workflow["tasks"]:
                metrics = task.get("metrics")
                if (not metrics or task.get("attempts", 1) != 1
                        or (task.get("transfer_mode") == "remote" and "remote_bytes" not in metrics)):
                    raise ValueError("incomplete network outcome")
                transferred += metrics.get("remote_bytes", 0)
    return Outcome(times, transferred, elapsed, paths, deadlines).score(objective, target)


def check_trial(trial, batch):
    expected = {w["name"]: {t["name"] for t in w["tasks"]} for w in batch["workflows"]}
    workflows = trial["workflows"]
    if (len(workflows) != len(expected) or {w["shape"] for w in workflows} != set(expected)
            or not trial["finished_at"] or trial["scheduler_events"].get("scheduler_errors")
            or trial["scheduler_events"].get("error_lines")):
        raise ValueError(f"incomplete trial or scheduler errors: {trial['trial_id']}")
    for w in workflows:
        if (w["state"] != "FINISHED" or w["response_seconds"] is None
                or not math.isfinite(w["response_seconds"]) or w["response_seconds"] < 0
                or {t["name"] for t in w["tasks"]} != expected[w["shape"]]
                or any(t["state"] != "FINISHED" or t.get("collection_error") for t in w["tasks"])):
            raise ValueError(f"incomplete workflow: {w['name']}")


def evaluate_shadow(document, batch, block, candidates):
    shadow = block["fwps-shadow"]
    target = document.get("shadow_target") or batch["workflows"][0]["name"]
    workflow, = [w for w in shadow["workflows"] if w["shape"] == target]
    name = workflow["name"]
    decisions = [d for d in shadow["scheduler_events"]["fwps"]
                 if d["workflow"] == name and d.get("trigger", "admission") == "admission"]
    if len(decisions) != 1:
        raise ValueError(f"expected one admission decision for {name}")
    decision = decisions[0]
    objective = document["objective"]
    for trial in [shadow, *(block[f"holdout-{c}"] for c in candidates)]:
        scheduler = trial["scheduler"]
        if (not scheduler.get("warm_profile_loaded") or scheduler.get("objective") != objective
                or scheduler.get("arbitration") != document["arbitration"]):
            raise ValueError("unmatched shadow trial settings")
    if (not decision["shadow"] or decision["selected"] != "heft-ra-cap"
            or decision["objective"] != objective
            or decision.get("arbitration", document["arbitration"]) != document["arbitration"]):
        raise ValueError(f"unmatched shadow decision for {name}")
    recommended = decision["recommended"]
    record = {"batch": shadow["batch"], "repetition": shadow["repetition"],
              "target": target, "recommended": recommended, "reason": decision["reason"],
              "elapsed_ms": decision["elapsed_ms"]}
    control = decision["candidates"].get(decision["selected"], {})
    if name in control.get("finishes", {}) and "at" in decision:
        predicted = control["finishes"][name]
        observed = workflow["completion_epoch"] - decision["at"]
        record["control_finish_error_s"] = predicted - observed
    if not candidates or recommended not in candidates:
        record["unscored"] = "recommendation has no matched holdout"
        return record
    paths = critical_paths(document["calibration"], batch) if objective == "fairness" else {}
    measured = {}
    for candidate in candidates:
        trial = block[f"holdout-{candidate}"]
        stable = holdout_assignments(batch, target, candidate)
        expected = {w["name"]: stable[w["shape"]] for w in trial["workflows"]}
        if (trial["scheduler"]["policy"] != "workflow-rr"
                or trial["scheduler"]["workflow_policies"] != expected):
            raise ValueError(f"unmatched workflow assignments: {trial['trial_id']}")
        measured[candidate] = actual_score(trial, batch, objective, target, paths)
    best = min(measured.values())
    regret = measured[recommended] - best
    record.update(measured=measured, best=[c for c in measured if measured[c] == best],
                  regret=regret, relative_regret=regret / best if best > 0 else None)
    return record


def analyze(document):
    if not document.get("completed_at") or document.get("error"):
        raise ValueError("analysis requires one completed run")
    policies = document["policies"]
    schedule = trial_schedule(document["batches"], policies, document["repetitions"], document["seed"])
    trials = document["trials"]
    if len(trials) != len(schedule) or [list(row) for row in schedule] != document["schedule"]:
        raise ValueError("incomplete or changed trial schedule")
    candidates = [p.removeprefix("holdout-") for p in policies if p.startswith("holdout-")]
    blocks = defaultdict(dict)
    metrics = defaultdict(list)
    for index, (trial, key) in enumerate(zip(trials, schedule), 1):
        repetition, batch, policy = key
        if (trial["trial_id"] != f"t{index:03d}"
                or (trial["repetition"], trial["batch"], trial["policy"]) != key):
            raise ValueError("unexpected trial identity")
        check_trial(trial, document["batch_definitions"][batch])
        blocks[batch, repetition][policy] = trial
        metrics[batch, policy].append(trial)
    rows = []
    if "fwps-shadow" in policies:
        for (batch, _), block in sorted(blocks.items()):
            rows.append(evaluate_shadow(document, document["batch_definitions"][batch],
                                        block, candidates))
    regrets = [r["regret"] for r in rows if "regret" in r]
    return {
        "phase": document["phase"], "run_id": document["run_id"],
        "profile": document["profile"], "objective": document["objective"],
        "arbitration": document["arbitration"], "holdout_candidates": candidates,
        "summaries": [{"batch": batch, "policy": policy, "n": len(group),
                       "median_makespan_s": statistics.median(t["makespan_seconds"] for t in group),
                       "median_mean_response_s": statistics.median(
                           t["mean_response_seconds"] for t in group)}
                      for (batch, policy), group in sorted(metrics.items())],
        "shadow": rows, "scored": len(regrets), "unscored": len(rows) - len(regrets),
        "mean_regret": statistics.fmean(regrets) if regrets else None,
        "oracle_hits": regrets.count(0),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = analyze(json.loads(args.run.read_text(encoding="utf-8")))
    if args.output:
        if args.output.resolve() == args.run.resolve():
            parser.error("analysis must not overwrite raw evidence")
        write_results(args.output, result)
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
