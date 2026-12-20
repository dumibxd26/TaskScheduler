"""Reduce cluster observations to the fields the dashboard displays."""

from collections import Counter
from datetime import datetime
import json
import math
import re
import statistics


def pick(source, fields):
    return {key: source[key] for key in fields.split() if key in source}


def history(workflows):
    states, placements, priorities = Counter(), Counter(), Counter()
    durations = []
    deadlines = met = retries = 0
    for wf in workflows:
        spec, status = wf["spec"], wf.get("status", {})
        states[status.get("state", "QUEUED")] += 1
        priorities[spec.get("priority", "BATCH")] += 1
        for task in status.get("tasks", []):
            if task.get("nodeName"):
                placements[task["nodeName"]] += 1
            retries += max(task.get("attempts", 0) - 1, 0)
        if status.get("state") not in ("FINISHED", "FAILED"):
            continue
        try:
            submitted = datetime.fromisoformat(wf["metadata"]["creationTimestamp"])
            ended = datetime.fromisoformat(status["finishedAt"])
            duration = (ended - submitted).total_seconds()
        except (KeyError, TypeError, ValueError):
            continue
        if duration < 0:
            continue
        durations.append(duration)
        if spec.get("deadlineSeconds"):
            deadlines += 1
            met += int(status["state"] == "FINISHED" and duration <= spec["deadlineSeconds"])
    durations.sort()
    return {
        "total": len(workflows), "states": states, "priorities": priorities,
        "placements": placements, "retries": retries, "timedRuns": len(durations),
        "medianSeconds": statistics.median(durations) if durations else None,
        "p95Seconds": durations[math.ceil(len(durations) * .95) - 1] if durations else None,
        "deadlines": deadlines, "deadlinesMet": met,
    }


def network(nodes):
    workers = {n.metadata.name: n.metadata for n in nodes if "node-type" in (n.metadata.labels or {})}
    rates = {}
    # As in services.k8s_cluster, prefer a receiver's download probe over a sender hint.
    for prefix in ("ts.io/bw-to-", "ts.io/bw-from-"):
        for name, meta in workers.items():
            for key, raw in (meta.annotations or {}).items():
                if not key.startswith(prefix):
                    continue
                peer = key[len(prefix):]
                if peer == name or peer not in workers:
                    continue
                try:
                    rate = float(raw)
                except (ValueError, TypeError):
                    continue
                if math.isfinite(rate) and rate > 0:
                    pair = (name, peer) if prefix == "ts.io/bw-to-" else (peer, name)
                    rates[pair] = rate
    return {
        "nodes": sorted(workers),
        "links": [{"source": a, "target": b, "mibPerSecond": v}
                  for (a, b), v in sorted(rates.items())],
        "missing": len(workers) * (len(workers) - 1) - len(rates),
    }


_PREDICT = re.compile(r"^\[PREDICT\] '([^']+)' (\{.*\}) at=[0-9.]+$")
_SENSITIVE = re.compile(
    r"(?i)password|passwd|secret|token|bearer\s|authorization|credential|private[-_ ]?key|api[-_ ]?key"
)


def _scrub(value):
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if not _SENSITIVE.search(k)}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, str) and _SENSITIVE.search(value):
        return "[redacted]"
    return value


def _record(text):
    try:
        record = json.loads(text)
        if isinstance(record, dict):
            return _scrub(record)
    except (ValueError, RecursionError):
        pass
    return None


def results(text):
    report = {}
    for line in text.splitlines():
        key, _, payload = line.partition("=")
        if key in ("__TS_OUTPUT__", "__TS_METRICS__", "__TS_TRANSFER__"):
            record = _record(payload)
            if record is not None:
                report[key[5:-2].lower()] = record
    return report


def task_log(text):
    return "\n".join("[redacted]" if _SENSITIVE.search(line) else line for line in text.splitlines())


def decisions(text, workflow):
    """Never relay raw scheduler lines or decisions for unrelated workflows."""
    name = workflow["metadata"]["name"]
    tasks = {t["podName"]: t["name"] for t in workflow.get("status", {}).get("tasks", [])
             if t.get("podName")}
    records = []
    for line in text.splitlines():
        match = _PREDICT.fullmatch(line)
        if match and match[1] in tasks:
            data = _record(match[2])
            if not data or data.get("workflow", name) != name:
                continue
            node = data.get("node", "unknown")
            policy = data.get("workflow_policy", "scheduler")
            reason = f"{policy} placed {tasks[match[1]]} on {node}."
            if "effective_priority" in data:
                reason += f" Effective priority: {data['effective_priority']}."
            numeric = (int, float)
            costs = [data.get("startup_s"), data.get("shared_transfer_s", data.get("transfer_s")),
                     data.get("runtime_s")]
            if all(type(v) in numeric for v in costs):
                reason += (f" Estimated {sum(costs):.2f}s: {costs[0]:.2f}s startup, "
                           f"{costs[1]:.2f}s transfer, {costs[2]:.2f}s compute.")
            records.append({"kind": "PREDICT", "task": tasks[match[1]], "pod": match[1],
                            "explanation": reason, "detail": data})
        elif line.startswith("[FWPS] "):
            data = _record(line[7:])
            if (not data or data.get("workflow") != name or
                    data.get("uid") and data["uid"] != workflow["metadata"]["uid"]):
                continue
            reason = f"{data.get('objective', 'Forecast')}: selected {data.get('selected', 'unknown')}."
            if data.get("shadow"):
                reason += f" Shadow recommendation: {data.get('recommended')}."
            if data.get("reason"):
                reason += f" {data['reason']}."
            records.append({"kind": "FWPS", "explanation": reason, "detail": data})
    return records[-100:]
