"""Score logged predictions and replay the same placements with probe rates only."""

import argparse
import json
import math
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from statistics import median

from services.transfer_prediction import TransferPlan


def replay(trial):
    """Only bind-time inputs enter the replay. Task metrics are labels, not features."""
    records = trial["scheduler_events"]["predictions"]
    tasks = {task["pod_name"]: task for wf in trial["workflows"] for task in wf["tasks"]}
    updates = defaultdict(list)
    for update in trial["scheduler_events"].get("transfer_updates", []):
        updates[update["pod"]].append(update)
    if len(records) != len(tasks) or {p["pod"] for p in records} != set(tasks):
        raise ValueError(f"{trial['trial_id']}: need one prediction per task (no retries)")
    plan = TransferPlan({}, 0.0)
    previous = None
    ordered = sorted(records, key=lambda p: p["decided_at"])
    for now, batch in groupby(ordered, key=lambda p: p["decided_at"]):
        if previous is not None:
            plan.advance(now - previous)
        previous = now
        batch = list(batch)
        for p in batch:
            inputs = {}
            for item in p["inputs"]:
                src = item["producer"]
                if src != p["node"] and item["bytes"] > 0:
                    rate = item["bandwidth_bytes_s"]
                    if not math.isfinite(rate) or rate <= 0:
                        raise ValueError(f"{p['pod']}: invalid probe rate")
                    plan.rates[src, p["node"]] = rate
                    inputs[src] = inputs.get(src, 0) + item["bytes"]
            plan.add(p["pod"], p["node"], inputs, p["startup_s"])
        durations = plan.durations()
        for p in batch:
            task = tasks[p["pod"]]
            if task["node_name"] != p["node"]:
                raise ValueError(f"{p['pod']}: prediction and placement differ")
            if task["transfer_mode"] != "remote":
                continue
            actual = task["metrics"]["transfer_seconds"]
            if not math.isfinite(actual) or actual <= 0:
                raise ValueError(f"{p['pod']}: no valid transfer duration")
            row = {
                "actual": actual,
                "isolated": p["transfer_s"],
                "logged": p.get("shared_transfer_s", p["transfer_s"]),
                "batch_replay": durations.get(p["pod"], 0.0),
            }
            # Score one update per copy so long downloads don't dominate the result.
            size = sum(item["bytes"] for item in p["inputs"] if item["producer"] != p["node"])
            midpoint = next((event for event in updates[p["pod"]]
                             if size / 2 <= sum(event["received"].values()) < size), None)
            if midpoint:
                row["revised"] = midpoint["elapsed_s"] + midpoint["remaining_s"]
            yield row


def summarize(rows):
    if not rows:
        raise ValueError("No remote transfers to score")
    result = {"remote_tasks": len(rows)}
    for key in ("isolated", "logged", "batch_replay", "revised"):
        matched = [row for row in rows if key in row]
        if not matched:
            continue
        errors = [abs(row[key] - row["actual"]) for row in matched]
        percentages = sorted(100 * error / row["actual"] for error, row in zip(errors, matched))
        result[key] = {
            "count": len(matched),
            "median_abs_error_s": round(median(errors), 3),
            "median_abs_pct": round(median(percentages), 2),
            "p90_abs_pct": round(percentages[math.ceil(0.9 * len(matched)) - 1], 2),
            "within_20_pct": sum(value <= 20 for value in percentages),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="Kubernetes experiment JSON")
    args = parser.parse_args()
    rows = [row for path in args.files
            for trial in json.loads(path.read_text(encoding="utf-8"))["trials"]
            for row in replay(trial)]
    print(json.dumps(summarize(rows), indent=2))
