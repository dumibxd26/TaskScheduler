"""Run repeated live Kubernetes workflow trials for one cluster profile.

Protocol (per profile):

1. Install TaskTemplates, wait until every worker has measured bandwidth
   annotations, and clean previous experiment objects.
2. Calibration: run the ``calibrate`` policy on independent tasks until each
   (template, node) pair has three successful runs. The resulting learned
   profile is the shared warm start of every trial, and the measured task
   work, startup, and orchestration latency calibrate the simulator twin.
3. Trials: for each repetition, run every (batch, policy) pair once in a
   seeded random order. Each trial restarts ts-scheduler with the policy and
   a fresh copy of the warm profile, submits one batch from
   ``experiments/k8s/batches.yaml``, and records every workflow, task, Pod,
   binding, preemption, and transfer.

All timings come from the cluster clock (controller, scheduler, and task
containers share the Docker VM kernel clock): workflow response is the latest
task finish minus the controller's sub-second admission time.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import statistics
import time
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import yaml
from kubernetes import client, config
from kubernetes.client.rest import ApiException
from kubernetes.stream import stream

from experiments.k8s.native import (
    NATIVE_POLICY, controller_setting, native_controller, slot_requirements, verify_pod,
    worker_slots,
)
from models.enums import PriorityClass
from services.fwps import CANDIDATES, OBJECTIVES
from services.policy import LIVE_POLICIES
from services.scheduler import legacy_weights_for_policy
from services.transfer_prediction import MODES as TRANSFER_MODES
from services.workflow_policy import WorkflowRoundRobinPolicy


GROUP = "ts.io"
VERSION = "v1"
WORKFLOWS = "workflows"
TASKTEMPLATES = "tasktemplates"
EXPERIMENT_PREFIX = "ts-exp-"
EXPERIMENT_NAME = "kind-validation"
SCHEDULER_DEPLOYMENT = "ts-scheduler"
SCHEDULER_NAMESPACE = "ts-system"
SUPPORTED_POLICIES = (
    "kube-default", "legacy-v1", "legacy-tuned", "eft", "heft", "heft-ra",
    "heft-ra-cap", "adaptive-no-preempt", "adaptive",
)
OPT_IN_POLICIES = (NATIVE_POLICY, *(p for p in LIVE_POLICIES
                                   if p not in (*SUPPORTED_POLICIES, "legacy", "calibrate")))
ARBITRATIONS = ("round-robin", "weighted-fair", "shortest-path")
# Scheduler log lines that signal a problem anywhere in the scheduler, not
# tied to one Pod; they carry no trial prefix and must not be filtered out.
SCHEDULER_ERROR_MARKERS = (
    "tick error", "Traceback", "watch error", "refresh failed",
    "event failed", "failed to parse pod", "invalid workflow DAG",
)
CALIBRATION_SAMPLES = 3
_AT = re.compile(r"at=([0-9.]+)")
_POD = re.compile(r"'([^']+)'")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_timestamp(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def epoch(value) -> float | None:
    parsed = parse_timestamp(value)
    return parsed.timestamp() if parsed is not None else None


def elapsed_seconds(start, finish):
    start_dt = parse_timestamp(start)
    finish_dt = parse_timestamp(finish)
    if start_dt is None or finish_dt is None:
        return None
    return max(0.0, (finish_dt - start_dt).total_seconds())


def percentile(values, fraction):
    """Nearest-rank percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def bandwidth_ready(nodes):
    names = {node.metadata.name for node in nodes}
    for node in nodes:
        annotations = node.metadata.annotations or {}
        for peer in names - {node.metadata.name}:
            try:
                rate = float(annotations.get(f"ts.io/bw-from-{peer}", 0))
            except (TypeError, ValueError):
                return False
            if not math.isfinite(rate) or rate <= 0:
                return False
    return bool(names)


def trial_schedule(batches, policies, repetitions, seed):
    """Seeded random order of every (batch, policy) pair per repetition."""
    rng = random.Random(seed)
    schedule = []
    for repetition in range(1, repetitions + 1):
        pairs = [(batch, policy) for batch in batches for policy in policies]
        rng.shuffle(pairs)
        schedule.extend((repetition, batch, policy) for batch, policy in pairs)
    return schedule


def load_batches(path):
    document = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError("unsupported batch schema_version")
    delay = float(document.get("priority_delay_s", 0))
    if not math.isfinite(delay) or delay < 0:
        raise ValueError("priority_delay_s must be non-negative")
    for batch in document["batches"].values():
        arrivals = {w["name"]: w.get("arrival", "start") for w in batch["workflows"]}
        if len(arrivals) != len(batch["workflows"]) or not arrivals:
            raise ValueError("batch must have unique workflow names")
        if not set(arrivals.values()) <= {"start", "delayed"}:
            raise ValueError("unknown arrival")
        for change in batch.get("priority_changes", []):
            target = change["workflow"]
            offset = float(change["at_s"])
            if (target not in arrivals or change["priority"] not in PriorityClass.__members__
                    or not math.isfinite(offset)
                    or offset < (delay if arrivals[target] == "delayed" else 0)):
                raise ValueError(f"invalid priority change: {change}")
    return document


def workflow_body(name, workflow, run_id, trial_id, batch, policy):
    return {
        "apiVersion": f"{GROUP}/{VERSION}",
        "kind": "Workflow",
        "metadata": {
            "name": name,
            "labels": {
                "ts.io/experiment": EXPERIMENT_NAME,
                "ts.io/experiment-run": run_id,
                "ts.io/experiment-trial": trial_id,
                "ts.io/experiment-batch": batch,
                "ts.io/experiment-policy": policy,
                "ts.io/experiment-shape": workflow["name"],
            },
        },
        "spec": {
            "priority": workflow["priority"],
            **{key: workflow[key] for key in ("weight", "deadlineSeconds") if key in workflow},
            "preemptable": bool(workflow.get("preemptable", True)),
            "workflowClass": workflow.get("workflow_class", "BATCH"),
            "tasks": [
                {key: value for key, value in task.items()} for task in workflow["tasks"]
            ],
        },
    }


def batch_bodies(document, batch, run_id, trial_id, policy):
    """Return (arrival, body) pairs for one trial."""
    bodies = []
    for workflow in document["batches"][batch]["workflows"]:
        name = f"{EXPERIMENT_PREFIX}{trial_id}-{workflow['name']}"
        bodies.append((workflow.get("arrival", "start"),
                       workflow_body(name, workflow, run_id, trial_id, batch, policy)))
    return bodies


def trial_assignments(bodies, assignments):
    """Translate stable batch workflow names into this trial's generated CRD names."""
    result = {}
    if "*" in assignments:
        result["*"] = assignments["*"]
    for _, body in bodies:
        metadata = body["metadata"]
        shape = metadata["labels"]["ts.io/experiment-shape"]
        if shape in assignments:
            result[metadata["name"]] = assignments[shape]
    return result


def holdout_assignments(batch, target, candidate):
    """Keep other workflows on the shadow control arm; vary just one assignment."""
    shapes = [w["name"] for w in batch["workflows"]]
    target = target or shapes[0]
    if target not in shapes:
        raise ValueError(f"unknown shadow target: {target}")
    return {name: candidate if name == target else "heft-ra-cap" for name in shapes}


def calibration_bodies(templates, workers, run_id, samples=CALIBRATION_SAMPLES):
    bodies = []
    for template in templates:
        workflow = {
            "name": f"cal-{template.removeprefix('experiment-')}",
            "priority": "BATCH",
            "workflow_class": "BATCH",
            "tasks": [
                {"name": f"sample-{index:02d}", "template": template}
                for index in range(1, samples * workers + 1)
            ],
        }
        name = f"{EXPERIMENT_PREFIX}{workflow['name']}"
        bodies.append(workflow_body(
            name, workflow, run_id, "calibration", "calibration", "calibrate"))
    return bodies


def task_metrics(log_text):
    result = {}
    for line in reversed(log_text.splitlines()):
        if line.startswith("__TS_METRICS__="):
            try:
                payload = json.loads(line[len("__TS_METRICS__="):])
                if isinstance(payload, dict):
                    result = payload
            except json.JSONDecodeError:
                pass
            break
    transfer_mode = None
    transfer_source = None
    for line in log_text.splitlines():
        if line.startswith("[LOCAL]"):
            transfer_mode = transfer_mode or "local"
            transfer_source = line
        elif line.startswith("[FETCH]"):
            transfer_mode = "remote"
            transfer_source = line
    return result, transfer_mode, transfer_source


def parse_scheduler_events(log_text, prefix):
    """Bind, prediction, hold, and preemption events (cluster-clock epochs) for a trial."""
    binds, preemptions, errors, scheduler_errors, completions = [], [], [], [], []
    predictions, updates, holds, transfers = [], [], {}, []
    fwps = []
    for line in log_text.splitlines():
        if any(marker in line for marker in SCHEDULER_ERROR_MARKERS):
            scheduler_errors.append(line)
        if line.startswith("[FWPS] "):
            try:
                record = json.loads(line.removeprefix("[FWPS] "))
                if not isinstance(record, dict) or not isinstance(record.get("workflow"), str):
                    raise ValueError
                if record["workflow"].startswith(prefix):
                    fwps.append(record)
            except ValueError:
                errors.append(line)
            continue
        if prefix not in line:
            continue
        if line.startswith(("[PREDICT] {", "[TRANSFER_ETA] ")):
            marker, payload = line.split(" ", 1)
            try:
                record = json.loads(payload)
            except json.JSONDecodeError:
                errors.append(line)
                continue
            if record["pod"].startswith(prefix):
                target = predictions if marker == "[PREDICT]" else updates
                target.append(record)
            continue
        at = _AT.search(line)
        pod = _POD.search(line)
        if line.startswith(("[PREDICT]", "[XFER]")) and pod:
            payload = line[pod.end():].rsplit(" at=", 1)[0].strip()
            try:
                record = json.loads(payload)
            except json.JSONDecodeError:
                errors.append(line)
                continue
            target = predictions if line.startswith("[PREDICT]") else transfers
            target.append({"pod": pod.group(1),
                           "at": float(at.group(1)) if at else None, **record})
            continue
        if line.startswith("[DISPATCH] HOLD") and pod:
            reason = line[pod.end():].split(" - ", 1)[-1].rsplit(" at=", 1)[0].strip()
            stamp = float(at.group(1)) if at else None
            hold = holds.setdefault(pod.group(1), {
                "pod": pod.group(1), "reasons": {}, "first_at": stamp, "last_at": stamp})
            hold["reasons"][reason] = hold["reasons"].get(reason, 0) + 1
            hold["last_at"] = stamp
            continue
        if line.startswith("[BIND]") and pod:
            node = line.split("->")[-1].split("'")[1] if "->" in line else None
            binds.append({"pod": pod.group(1), "node": node,
                          "at": float(at.group(1)) if at else None})
        elif line.startswith("[DONE]") and pod:
            completions.append({"pod": pod.group(1),
                                "at": float(at.group(1)) if at else None})
        elif line.startswith("[PREEMPT]") and pod:
            preemptions.append({"pod": pod.group(1),
                                "at": float(at.group(1)) if at else None,
                                "line": line})
        if "ERROR" in line or "tick error" in line or "failed" in line.lower():
            errors.append(line)
    return {"binds": binds, "preemptions": preemptions, "error_lines": errors,
            "scheduler_errors": scheduler_errors, "completions": completions,
            "predictions": predictions, "holds": list(holds.values()),
            "transfers": transfers, "transfer_updates": updates, "fwps": fwps}


class KubernetesExperiment:
    comparison = None
    pod_scheduler = SCHEDULER_DEPLOYMENT

    def __init__(self, namespace, timeout_seconds, transfer_predictor="off"):
        config.load_kube_config()
        self.namespace = namespace
        self.transfer_predictor = transfer_predictor
        self.timeout_seconds = timeout_seconds
        self.core = client.CoreV1Api()
        self.apps = client.AppsV1Api()
        self.custom = client.CustomObjectsApi()

    @staticmethod
    def delete_ignoring_not_found(delete_call, *args, **kwargs):
        try:
            return delete_call(*args, **kwargs)
        except ApiException as exc:
            if exc.status != 404:
                raise
            return None

    def apply_tasktemplates(self, path):
        names = []
        for body in yaml.safe_load_all(Path(path).read_text(encoding="utf-8")):
            if not body:
                continue
            body.setdefault("metadata", {})["namespace"] = self.namespace
            name = body["metadata"]["name"]
            names.append(name)
            try:
                current = self.custom.get_namespaced_custom_object(
                    GROUP, VERSION, self.namespace, TASKTEMPLATES, name)
                body["metadata"]["resourceVersion"] = current["metadata"][
                    "resourceVersion"]
                self.custom.replace_namespaced_custom_object(
                    GROUP, VERSION, self.namespace, TASKTEMPLATES, name, body)
            except ApiException as exc:
                if exc.status != 404:
                    raise
                self.custom.create_namespaced_custom_object(
                    GROUP, VERSION, self.namespace, TASKTEMPLATES, body)
        return names

    def clean_experiment_objects(self):
        listing = self.custom.list_namespaced_custom_object(
            GROUP, VERSION, self.namespace, WORKFLOWS)
        for workflow in listing.get("items", []):
            name = workflow["metadata"]["name"]
            if name.startswith(EXPERIMENT_PREFIX):
                self.delete_ignoring_not_found(
                    self.custom.delete_namespaced_custom_object,
                    GROUP, VERSION, self.namespace, WORKFLOWS, name,
                    body={"propagationPolicy": "Background"},
                )
        for pod in self.core.list_namespaced_pod(self.namespace).items:
            workflow_name = (pod.metadata.labels or {}).get("ts.io/workflow", "")
            if workflow_name.startswith(EXPERIMENT_PREFIX):
                self.delete_ignoring_not_found(
                    self.core.delete_namespaced_pod,
                    pod.metadata.name, self.namespace,
                    grace_period_seconds=0,
                    body=client.V1DeleteOptions(grace_period_seconds=0),
                )
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            workflows = self.custom.list_namespaced_custom_object(
                GROUP, VERSION, self.namespace, WORKFLOWS).get("items", [])
            remaining = [
                item for item in workflows
                if item["metadata"]["name"].startswith(EXPERIMENT_PREFIX)]
            pods = [
                pod for pod in self.core.list_namespaced_pod(self.namespace).items
                if (pod.metadata.labels or {}).get(
                    "ts.io/workflow", "").startswith(EXPERIMENT_PREFIX)]
            if not remaining and not pods:
                self.clean_experiment_data()
                return
            time.sleep(1)
        raise TimeoutError("experiment objects did not terminate")

    def clean_experiment_data(self):
        fileservers = self.core.list_namespaced_pod(
            SCHEDULER_NAMESPACE,
            label_selector="app.kubernetes.io/name=ts-fileserver",
        ).items
        command = [
            "sh", "-c",
            "for path in /srv/data/ts-exp-*; do "
            "[ ! -e \"$path\" ] || rm -rf \"$path\"; done",
        ]
        for pod in fileservers:
            stream(
                self.core.connect_get_namespaced_pod_exec,
                pod.metadata.name, SCHEDULER_NAMESPACE,
                container="nginx", command=command,
                stderr=True, stdin=False, stdout=True, tty=False,
            )

    def worker_nodes(self):
        return [
            node for node in self.core.list_node().items
            if "node-type" in (node.metadata.labels or {})
        ]

    def check_comparison(self, slot, *, native=False):
        if not native:
            controller_setting(self, SCHEDULER_NAMESPACE)
        other = self.custom.list_namespaced_custom_object(
            GROUP, VERSION, self.namespace, WORKFLOWS)["items"]
        if other:
            raise ValueError("kube-native requires a dedicated namespace without other workflows")
        workers = worker_slots(self.core.list_node().items,
                               self.core.list_pod_for_all_namespaces().items, slot)
        comparison = {"slot": slot, "workers": workers}
        if self.comparison and self.comparison != comparison:
            raise ValueError("native comparison capacity or worker eligibility changed")
        self.comparison = comparison
        return comparison

    def refresh_bandwidth(self, interval_s=86400, timeout_seconds=900):
        """Run one fresh probe round, then keep the probe idle during trials.

        The DaemonSet is restarted with a long interval; each probe measures
        every peer once at start-up. Waiting for new timestamps on every
        worker guarantees the scheduler and the twin see the shaped links.
        """
        stamp = "ts.io/bw-last-probed-at"
        before = {
            node.metadata.name: (node.metadata.annotations or {}).get(stamp)
            for node in self.worker_nodes()}
        patch = {"spec": {"template": {
            "metadata": {"annotations": {"ts.io/probe-restarted-at": utc_now()}},
            "spec": {"containers": [{
                "name": "probe",
                "env": [{"name": "TS_PROBE_INTERVAL_S", "value": str(interval_s)}],
            }]},
        }}}
        self.apps.patch_namespaced_daemon_set("ts-bw-probe", SCHEDULER_NAMESPACE, patch)
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            nodes = self.worker_nodes()
            if all(
                (node.metadata.annotations or {}).get(stamp)
                not in (None, before.get(node.metadata.name))
                for node in nodes
            ):
                self.wait_for_bandwidth(timeout_seconds=60)
                return
            time.sleep(5)
        raise TimeoutError("bandwidth probe did not complete a fresh round")

    def wait_for_bandwidth(self, timeout_seconds=600):
        """Wait until every worker reports a measured rate from every peer."""
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if bandwidth_ready(self.worker_nodes()):
                return
            time.sleep(5)
        raise TimeoutError("bandwidth annotations did not appear for all workers")

    def write_profile_configmap(self, name, raw_profiles):
        body = client.V1ConfigMap(
            metadata=client.V1ObjectMeta(name=name),
            data={"profiles": raw_profiles} if raw_profiles else {},
        )
        try:
            self.core.replace_namespaced_config_map(name, self.namespace, body)
        except ApiException as exc:
            if exc.status != 404:
                raise
            self.core.create_namespaced_config_map(self.namespace, body)

    def read_profile_configmap(self, name):
        try:
            return (self.core.read_namespaced_config_map(
                name, self.namespace).data or {}).get("profiles", "")
        except ApiException as exc:
            if exc.status == 404:
                return ""
            raise

    def configure_scheduler(self, policy, seed, configmap, profile_path,
                            transfer_learning=False, workflow_policies=None,
                            objective="global", arbitration="round-robin"):
        if transfer_learning and self.transfer_predictor != "off":
            raise ValueError("Select either legacy transfer learning or the transfer predictor")
        patch = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {
                            "ts.io/experiment-restarted-at": utc_now(),
                        },
                    },
                    "spec": {
                        "containers": [{
                            "name": "scheduler",
                            "env": [
                                {"name": "TS_POLICY", "value": policy},
                                {"name": "TS_OBJECTIVE", "value": objective},
                                {"name": "TS_ARBITRATION", "value": arbitration},
                                {"name": "TS_WORKFLOW_POLICIES",
                                 "value": json.dumps(workflow_policies or {}, sort_keys=True)},
                                {"name": "TS_TRANSFER_PREDICTOR", "value": self.transfer_predictor},
                                {"name": "TS_RANDOM_SEED", "value": str(seed)},
                                {"name": "TS_PROFILE_PATH", "value": profile_path},
                                {"name": "TS_PROFILE_CONFIGMAP", "value": configmap},
                                {"name": "TS_PERSIST_INTERVAL_S", "value": "5"},
                                {"name": "TS_TRANSFER_LEARNING",
                                 "value": "1" if transfer_learning else "0"},
                            ],
                        }],
                    },
                },
            },
        }
        self.apps.patch_namespaced_deployment(
            SCHEDULER_DEPLOYMENT, SCHEDULER_NAMESPACE, patch)
        pod = self.wait_for_scheduler()
        # The policy banner precedes _load_profiles(). For a warm trial, do
        # not admit work until the exact saved ConfigMap has been loaded.
        # Calibration intentionally starts with an empty ConfigMap.
        warm_expected = bool(self.read_profile_configmap(configmap))
        deadline = time.monotonic() + 90
        log_text = ""
        while time.monotonic() < deadline:
            log_text = self.core.read_namespaced_pod_log(
                pod.metadata.name, SCHEDULER_NAMESPACE)
            loaded = any("Loaded" in line and f"from ConfigMap {configmap}" in line
                         for line in log_text.splitlines())
            predictor_ready = (self.transfer_predictor == "off" or
                               f"Transfer predictor: {self.transfer_predictor}" in log_text)
            if ("Policy: " in log_text and f"({policy})" in log_text and predictor_ready
                    and (loaded or not warm_expected)):
                break
            time.sleep(1)
        else:
            raise RuntimeError(
                f"scheduler did not start requested policy {policy} with "
                f"warm_expected={warm_expected}: {log_text}")
        configuration = {
            "pod": pod.metadata.name,
            "policy": policy,
            "objective": objective,
            "arbitration": arbitration,
            "transfer_predictor": self.transfer_predictor,
            "profile_configmap": configmap,
            "profile_path": profile_path,
            "warm_profile_loaded": loaded,
            "transfer_learning": transfer_learning,
        }
        if policy.startswith("legacy"):
            configuration["legacy_weights"] = asdict(
                legacy_weights_for_policy(policy))
        if policy == "workflow-rr":
            configuration["workflow_policies"] = workflow_policies or {}
        return configuration

    def wait_for_scheduler(self):
        return self.wait_for_rollout(SCHEDULER_DEPLOYMENT)

    def wait_for_rollout(self, name):
        deadline = time.monotonic() + self.timeout_seconds
        while time.monotonic() < deadline:
            deployment = self.apps.read_namespaced_deployment(
                name, SCHEDULER_NAMESPACE)
            desired = deployment.spec.replicas or 1
            status = deployment.status
            if (status.observed_generation == deployment.metadata.generation
                    and (status.updated_replicas or 0) == desired
                    and (status.available_replicas or 0) == desired
                    and (status.replicas or 0) == desired):
                pods = self.core.list_namespaced_pod(
                    SCHEDULER_NAMESPACE,
                    label_selector=f"app.kubernetes.io/name={name}",
                ).items
                ready = [
                    pod for pod in pods
                    if pod.status.phase == "Running"
                    and pod.metadata.deletion_timestamp is None
                    and any(
                        condition.type == "Ready" and condition.status == "True"
                        for condition in (pod.status.conditions or [])
                    )
                ]
                if len(ready) == 1:
                    return ready[0]
            time.sleep(1)
        raise TimeoutError(f"{name} rollout did not become ready")

    def create_workflow(self, body):
        return self.custom.create_namespaced_custom_object(
            GROUP, VERSION, self.namespace, WORKFLOWS, body)

    def change_priority(self, name, priority):
        workflow = self.custom.patch_namespaced_custom_object(
            GROUP, VERSION, self.namespace, WORKFLOWS, name,
            {"spec": {"priority": priority}})
        state = workflow.get("status", {}).get("state")
        if state in ("FINISHED", "FAILED") or workflow["spec"]["priority"] != priority:
            raise ValueError(f"missed priority change for {name}: {state}")
        return state

    def wait_for_workflows(self, names):
        deadline = time.monotonic() + self.timeout_seconds
        states = {}
        while time.monotonic() < deadline:
            for name in names:
                if states.get(name) in ("FINISHED", "FAILED"):
                    continue
                workflow = self.custom.get_namespaced_custom_object(
                    GROUP, VERSION, self.namespace, WORKFLOWS, name)
                states[name] = workflow.get("status", {}).get("state", "QUEUED")
            if all(states.get(name) in ("FINISHED", "FAILED") for name in names):
                return states
            time.sleep(1)
        raise TimeoutError(f"workflows did not finish: {states}")

    def collect_workflow(self, name):
        workflow = self.custom.get_namespaced_custom_object(
            GROUP, VERSION, self.namespace, WORKFLOWS, name)
        status = workflow.get("status", {})
        metadata = workflow["metadata"]
        labels = metadata.get("labels", {})
        tasks = []
        for task_status in status.get("tasks", []):
            pod_name = task_status.get("podName")
            record = {
                "name": task_status.get("name"),
                "state": task_status.get("state"),
                "pod_name": pod_name,
                "node_name": task_status.get("nodeName"),
                "attempts": task_status.get("attempts"),
                "ready_at": task_status.get("readyAt"),
                "pod_created_at": task_status.get("podCreatedAt"),
                "started_at": task_status.get("startedAt"),
                "finished_at": task_status.get("finishedAt"),
                "template": None,
                "pod_phase": None,
                "restart_count": None,
                "metrics": {},
                "transfer_mode": None,
                "transfer_source": None,
            }
            if pod_name:
                try:
                    pod = self.core.read_namespaced_pod(pod_name, self.namespace)
                    if self.comparison:
                        verify_pod(pod, self.comparison, self.pod_scheduler)
                        resources = pod.spec.containers[0].resources
                        record["resources"] = {"requests": resources.requests,
                                               "limits": resources.limits}
                    record["scheduler_name"] = pod.spec.scheduler_name
                    record["template"] = (pod.metadata.annotations or {}).get(
                        "ts.scheduler/task_template_id")
                    record["pod_phase"] = pod.status.phase
                    statuses = pod.status.container_statuses or []
                    if statuses:
                        record["restart_count"] = statuses[0].restart_count
                    logs = self.core.read_namespaced_pod_log(
                        pod_name, self.namespace)
                    (record["metrics"], record["transfer_mode"],
                     record["transfer_source"]) = task_metrics(logs)
                except ApiException as exc:
                    record["collection_error"] = exc.reason
            tasks.append(record)
        finished = [epoch(task["finished_at"]) for task in tasks if task["finished_at"]]
        admitted = epoch(status.get("admittedAt"))
        completion = max(finished) if finished else None
        return {
            "name": name,
            "shape": labels.get("ts.io/experiment-shape"),
            "priority": workflow["spec"].get("priority"),
            "state": status.get("state"),
            "creation_timestamp": metadata.get("creationTimestamp"),
            "admitted_at": status.get("admittedAt"),
            "started_at": status.get("startedAt"),
            "finished_at": status.get("finishedAt"),
            "completion_epoch": completion,
            "admitted_epoch": admitted,
            "response_seconds": (
                completion - admitted
                if completion is not None and admitted is not None else None),
            "tasks_finished": status.get("tasksFinished", 0),
            "tasks_failed": status.get("tasksFailed", 0),
            "message": status.get("message", ""),
            "tasks": tasks,
        }

    def scheduler_events(self, prefix):
        pod = self.wait_for_scheduler()
        logs = self.core.read_namespaced_pod_log(
            pod.metadata.name, SCHEDULER_NAMESPACE)
        events = parse_scheduler_events(logs, prefix)
        if self.transfer_predictor != "off":
            def placements(key):
                return Counter((e["pod"], e["node"]) for e in events[key])
            if placements("predictions") != placements("binds"):
                raise RuntimeError(f"Incomplete transfer predictions for {prefix}")
        return events

    def cluster_metadata(self, profile=""):
        nodes = []
        for node in self.worker_nodes():
            labels = node.metadata.labels or {}
            annotations = node.metadata.annotations or {}
            nodes.append({
                "name": node.metadata.name,
                "node_type": labels.get("node-type"),
                "capacity_cpu": labels.get("ts.capacity/cpu"),
                "capacity_memory_mib": labels.get("ts.capacity/memory"),
                "kind_profile": labels.get("ts.io/kind-profile"),
                "cpu_temperature_c": annotations.get("ts.io/cpu-temp-c"),
                "bandwidth_mib_s_by_peer": {
                    key.removeprefix("ts.io/bw-from-"): value
                    for key, value in annotations.items()
                    if key.startswith("ts.io/bw-from-")
                },
                "netem_delay_ms": annotations.get("ts.io/netem-delay-ms"),
                "netem_rate_mbit": annotations.get("ts.io/netem-rate-mbit"),
                "emulated_speed": annotations.get("ts.io/emulated-speed"),
            })
        return {
            "nodes": nodes,
            "evidence_scope": (
                "physical K3s; see host mapping" if profile.startswith("physical") else
                "single-host Kind worker containers with Docker cgroup caps, "
                "emulated speeds, and tc-netem links; not independent machines"),
        }


def run_workflows(experiment, timed_bodies, delay_seconds, priority_changes=(), change_log=None):
    started = utc_now()
    names = []
    by_shape = {body["metadata"]["labels"]["ts.io/experiment-shape"]: body["metadata"]["name"]
                for _, body in timed_bodies}
    actions = [(0 if arrival == "start" else delay_seconds, body)
               for arrival, body in timed_bodies]
    actions.extend((float(change["at_s"]), change) for change in priority_changes)
    clock = time.monotonic()
    delayed = False
    for offset, body in sorted(actions, key=lambda action: action[0]):
        if not priority_changes and offset and not delayed:
            # Historical batches delay from the last initial submission.
            clock, delayed = time.monotonic(), True
        remaining = offset - (time.monotonic() - clock)
        if remaining > 0:
            time.sleep(remaining)
        if "workflow" in body:
            name = by_shape[body["workflow"]]
            state = experiment.change_priority(name, body["priority"])
            if change_log is not None:
                change_log.append({**body, "name": name, "state": state,
                                   "patched_at": utc_now(), "elapsed_s": time.monotonic() - clock})
        else:
            experiment.create_workflow(body)
            names.append(body["metadata"]["name"])
    experiment.wait_for_workflows(names)
    return started, [experiment.collect_workflow(name) for name in names]


def trial_summary(workflows):
    responses = [w["response_seconds"] for w in workflows
                 if w.get("response_seconds") is not None]
    finished = [w["completion_epoch"] for w in workflows if w.get("completion_epoch")]
    admitted = [w["admitted_epoch"] for w in workflows if w.get("admitted_epoch")]
    return {
        "makespan_seconds": (max(finished) - min(admitted)
                             if finished and admitted else None),
        "mean_response_seconds": statistics.fmean(responses) if responses else None,
        "median_response_seconds": statistics.median(responses) if responses else None,
        "p95_response_seconds": percentile(responses, 0.95),
    }


def write_results(path, document):
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")


def calibrate(experiment, templates, run_id, seed, workers):
    """Run the warm-up phase and return its raw evidence and learned profile."""
    configmap = f"ts-profiles-{run_id}-calibration"
    experiment.write_profile_configmap(configmap, "")
    scheduler = experiment.configure_scheduler(
        "calibrate", seed, configmap, f"/data/profiles-{run_id}-calibration.json")
    bodies = calibration_bodies(templates, workers, run_id)
    started = utc_now()
    for body in bodies:
        experiment.create_workflow(body)
    names = [body["metadata"]["name"] for body in bodies]
    experiment.wait_for_workflows(names)
    workflows = [experiment.collect_workflow(name) for name in names]
    events = experiment.scheduler_events(f"{EXPERIMENT_PREFIX}cal-")
    deadline = time.monotonic() + 60
    profiles = ""
    while time.monotonic() < deadline:
        time.sleep(6)
        profiles = experiment.read_profile_configmap(configmap)
        if profiles and all(template in profiles for template in templates):
            break
    if not profiles or not all(template in profiles for template in templates):
        raise RuntimeError("calibration profile was not persisted")
    return {
        "started_at": started,
        "finished_at": utc_now(),
        "scheduler": scheduler,
        "workflows": workflows,
        "scheduler_events": events,
        "profiles_json": profiles,
    }


def load_resume_document(path: str, *, profile: str, seed: int, repetitions: int,
                         policies: list[str], batches: list[str],
                         transfer_predictor: str = "off",
                         transfer_learning: bool = False,
                         workflow_policies: dict[str, str] | None = None,
                         objective="global", arbitration="round-robin", phase="development",
                         shadow_target=None, namespace="default"
                         ) -> tuple[dict, list[tuple], int]:
    output = Path(path)
    if not output.exists():
        raise ValueError(f"resume output does not exist: {output}")
    document = json.loads(output.read_text(encoding="utf-8"))
    expected = {
        "schema_version": 2, "experiment": EXPERIMENT_NAME, "profile": profile,
        "seed": seed, "repetitions": repetitions,
        "policies": policies, "batches": batches,
    }
    for key, value in expected.items():
        if document.get(key) != value:
            raise ValueError(f"resume {key} is {document.get(key)!r}, expected {value!r}")
    if document.get("transfer_predictor", "off") != transfer_predictor:
        raise ValueError("resume transfer-predictor setting differs from the saved protocol")
    if document.get("transfer_learning", False) != transfer_learning:
        raise ValueError("resume transfer-learning setting differs from the saved protocol")
    if document.get("workflow_policies", {}) != (workflow_policies or {}):
        raise ValueError("resume workflow policies differ from the saved protocol")
    for key, value, default in (
            ("objective", objective, "global"), ("arbitration", arbitration, "round-robin"),
            ("phase", phase, "development"), ("shadow_target", shadow_target, None),
            ("namespace", namespace, "default")):
        if document.get(key, default) != value:
            raise ValueError(f"resume {key} differs from the saved protocol")
    if document.get("completed_at") and not document.get("error"):
        raise ValueError("resume output is already complete")
    if not (document.get("calibration") or {}).get("profiles_json"):
        raise ValueError("resume output has no saved warm calibration")
    schedule = [tuple(row) for row in document.get("schedule", [])]
    expected_schedule = trial_schedule(batches, policies, repetitions, seed)
    if schedule != expected_schedule:
        raise ValueError("resume schedule differs from the seeded protocol")
    trials = document.get("trials", [])
    if len(trials) > len(schedule):
        raise ValueError("resume output has more trials than the saved schedule")
    for index, trial in enumerate(trials, start=1):
        repetition, batch, policy = schedule[index - 1]
        if trial.get("trial_id") != f"t{index:03d}" or (
                trial.get("repetition"), trial.get("batch"), trial.get("policy")) != (
                    repetition, batch, policy):
            raise ValueError(f"resume trial {index} does not match the saved schedule")
        scheduler = trial.get("scheduler", {})
        if scheduler.get("objective", "global") != objective and policy != NATIVE_POLICY:
            raise ValueError(f"resume trial {index} has a different objective")
        if scheduler.get("arbitration", "round-robin") != arbitration and policy != NATIVE_POLICY:
            raise ValueError(f"resume trial {index} has a different arbitration")
        if policy == NATIVE_POLICY:
            if (scheduler.get("scheduler_name") != "default-scheduler"
                    or not document.get("native_comparison")):
                raise ValueError(f"resume trial {index} lacks native scheduler evidence")
        elif not scheduler.get("warm_profile_loaded"):
            raise ValueError(f"resume trial {index} is incomplete or lacks a confirmed warm profile")
        if (not trial.get("finished_at") or not trial.get("workflows")
                or any(workflow.get("state") != "FINISHED" for workflow in trial["workflows"])):
            raise ValueError(f"resume trial {index} contains an unfinished workflow")
    return document, schedule, len(trials)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True,
                        help="Kind profile name or physical-k3s")
    parser.add_argument("--policies", nargs="+", default=list(SUPPORTED_POLICIES),
                        choices=(*SUPPORTED_POLICIES, *OPT_IN_POLICIES),
                        help="kube-native uses default-scheduler; kube-default is the TS proxy")
    parser.add_argument("--objective", choices=OBJECTIVES, default="global")
    parser.add_argument("--arbitration", choices=ARBITRATIONS, default="round-robin")
    parser.add_argument("--phase", choices=("development", "final"), default="development")
    parser.add_argument("--shadow-candidates", nargs="+", default=[], choices=CANDIDATES,
                        help="Add separate fixed-assignment workflow-rr holdouts per candidate")
    parser.add_argument("--shadow-target", help="Workflow shape to vary (default: first in batch)")
    parser.add_argument("--workflow-policies", type=json.loads, default={},
                        help="JSON mapping of batch workflow names to policies for workflow-rr")
    parser.add_argument("--batches", nargs="+", default=["priority", "dag"])
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--transfer-predictor", choices=TRANSFER_MODES, default="off",
                        help="Record transfer forecasts in shadow mode or use them in placement")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--namespace", default="default")
    parser.add_argument("--timeout-seconds", type=float, default=900)
    parser.add_argument("--templates", default="experiments/k8s/tasktemplates.yaml")
    parser.add_argument("--batch-file", default="experiments/k8s/batches.yaml")
    parser.add_argument("--output", required=True)
    parser.add_argument("--resume", action="store_true",
                        help="continue a partial output from its saved calibration and trials")
    parser.add_argument("--transfer-learning", choices=("on", "off"), default="off",
                        help="use the legacy transfer learner instead of the transfer predictor")
    args = parser.parse_args(argv)
    transfer_learning = args.transfer_learning == "on"
    if transfer_learning and args.transfer_predictor != "off":
        parser.error("--transfer-learning on requires --transfer-predictor off")
    if args.repetitions < 1:
        parser.error("--repetitions must be at least 1")
    if args.phase == "final":
        if args.repetitions < 3:
            parser.error("final runs require at least 3 repetitions")
        if not args.resume and Path(args.output).exists():
            parser.error("refusing to overwrite a final run output")
    if (len(set(args.policies)) != len(args.policies)
            or len(set(args.batches)) != len(args.batches)):
        parser.error("duplicate policies or batches")
    if args.shadow_target and not args.shadow_candidates:
        parser.error("--shadow-target requires --shadow-candidates")

    batches = load_batches(args.batch_file)
    for batch in args.batches:
        if batch not in batches["batches"]:
            parser.error(f"unknown batch {batch!r}")
    if args.shadow_candidates:
        if ("fwps-shadow" not in args.policies or len(args.shadow_candidates) < 2
                or len(set(args.shadow_candidates)) != len(args.shadow_candidates)):
            parser.error("--shadow-candidates requires fwps-shadow and >=2 distinct candidates")
        try:
            for candidate in args.shadow_candidates:
                for batch in args.batches:
                    WorkflowRoundRobinPolicy(holdout_assignments(
                        batches["batches"][batch], args.shadow_target, candidate))
                args.policies.append(f"holdout-{candidate}")
        except ValueError as exc:
            parser.error(str(exc))
    if not isinstance(args.workflow_policies, dict):
        parser.error("--workflow-policies must be a JSON object")
    if args.workflow_policies:
        if "workflow-rr" not in args.policies:
            parser.error("--workflow-policies requires --policies workflow-rr")
        known = {w["name"] for b in args.batches for w in batches["batches"][b]["workflows"]}
        unknown = set(args.workflow_policies) - known - {"*"}
        if unknown:
            parser.error(f"unknown batch workflow names: {sorted(unknown)}")
        try:
            WorkflowRoundRobinPolicy(args.workflow_policies)
        except ValueError as exc:
            parser.error(str(exc))
    template_docs = [doc for doc in yaml.safe_load_all(
        Path(args.templates).read_text(encoding="utf-8")) if doc]
    definitions = {name: batches["batches"][name] for name in args.batches}
    template_names = [doc["metadata"]["name"] for doc in template_docs]
    if any(task["template"] not in template_names for b in definitions.values()
           for w in b["workflows"] for task in w["tasks"]):
        parser.error("all batch tasks must reference templates in --templates")
    slot = slot_requirements(template_docs) if NATIVE_POLICY in args.policies else None
    run_id = datetime.now(timezone.utc).strftime("%m%d%H%M%S")
    if args.resume:
        document, schedule, start_index = load_resume_document(
            args.output, profile=args.profile, seed=args.seed,
            repetitions=args.repetitions, policies=args.policies, batches=args.batches,
            transfer_predictor=args.transfer_predictor, transfer_learning=transfer_learning,
            workflow_policies=args.workflow_policies, objective=args.objective,
            arbitration=args.arbitration, phase=args.phase, shadow_target=args.shadow_target,
            namespace=args.namespace)
        if (template_names != document["templates"]
                or template_docs != document.get("template_definitions", template_docs)):
            raise ValueError("resume task templates differ from the saved protocol")
        if definitions != document.get("batch_definitions"):
            raise ValueError("resume batch definitions differ from the saved protocol")
        if float(batches.get("priority_delay_s", 0)) != float(
                document.get("priority_delay_seconds", 0)):
            raise ValueError("resume priority delay differs from the saved protocol")
        run_id = document["run_id"]
    experiment = KubernetesExperiment(args.namespace, args.timeout_seconds, args.transfer_predictor)
    experiment.clean_experiment_objects()
    if slot:
        comparison = experiment.check_comparison(slot)
        if args.resume and comparison != document.get("native_comparison"):
            raise ValueError("resume native comparison differs from the saved protocol")
    templates = experiment.apply_tasktemplates(args.templates)
    experiment.refresh_bandwidth()
    if args.resume:
        history = document.setdefault("resume_history", [])
        history.append({
            "resumed_at": utc_now(), "completed_trials_before_resume": start_index,
            "reason": "operator requested resume",
        })
        document["error"] = None
        document["completed_at"] = None
        write_results(args.output, document)
        print(f"Resuming {args.profile} after {start_index}/{len(schedule)} trials", flush=True)
    else:
        schedule = trial_schedule(args.batches, args.policies, args.repetitions, args.seed)
        start_index = 0
        document = {
            "schema_version": 2,
            "experiment": EXPERIMENT_NAME,
            "profile": args.profile,
            "run_id": run_id,
            "seed": args.seed,
            "repetitions": args.repetitions,
            "policies": args.policies,
            "objective": args.objective,
            "arbitration": args.arbitration,
            "phase": args.phase,
            "shadow_target": args.shadow_target,
            "namespace": args.namespace,
            "native_comparison": experiment.comparison,
            "workflow_policies": args.workflow_policies,
            "batches": args.batches,
            "batch_definitions": definitions,
            "priority_delay_seconds": batches.get("priority_delay_s", 0),
            "transfer_learning": transfer_learning,
            "transfer_predictor": args.transfer_predictor,
            "templates": templates,
            "template_definitions": template_docs,
            "schedule": [list(item) for item in schedule],
            "started_at": utc_now(),
            "completed_at": None,
            "cluster": experiment.cluster_metadata(args.profile),
            "calibration": None,
            "trials": [],
        }
        write_results(args.output, document)

    try:
        if not args.resume:
            workers = len(experiment.worker_nodes())
            document["calibration"] = calibrate(
                experiment, templates, run_id, args.seed, workers)
            write_results(args.output, document)
        warm_profiles = document["calibration"]["profiles_json"]
        experiment.clean_experiment_objects()
        for index, (repetition, batch, policy) in enumerate(
                schedule[start_index:], start=start_index + 1):
            trial_id = f"t{index:03d}"
            configmap = f"ts-profiles-{run_id}-{trial_id}"
            bodies = batch_bodies(batches, batch, run_id, trial_id, policy)
            native = policy == NATIVE_POLICY
            experiment.pod_scheduler = "default-scheduler" if native else SCHEDULER_DEPLOYMENT
            if native:
                scheduler = {"policy": policy, "scheduler_name": experiment.pod_scheduler,
                             "warm_profile_loaded": False}
            else:
                experiment.write_profile_configmap(configmap, warm_profiles)
                actual = policy
                assignments = args.workflow_policies if policy == "workflow-rr" else {}
                if policy.startswith("holdout-"):
                    actual = "workflow-rr"
                    assignments = holdout_assignments(
                        definitions[batch], args.shadow_target, policy.removeprefix("holdout-"))
                scheduler = experiment.configure_scheduler(
                    actual, args.seed, configmap, f"/data/profiles-{run_id}-{trial_id}.json",
                    transfer_learning, workflow_policies=trial_assignments(bodies, assignments),
                    objective=args.objective, arbitration=args.arbitration)
            changes = []
            with native_controller(experiment, SCHEDULER_NAMESPACE) if native else nullcontext():
                if slot:
                    experiment.check_comparison(slot, native=native)
                started, workflows = run_workflows(
                    experiment, bodies, float(batches.get("priority_delay_s", 0)),
                    definitions[batch].get("priority_changes", []), changes)
                expected = {body["metadata"]["name"]: {t["name"] for t in body["spec"]["tasks"]}
                            for _, body in bodies}
                if slot and any(w["state"] != "FINISHED" or not w["tasks"]
                                or {t["name"] for t in w["tasks"]} != expected[w["name"]]
                                or any(t.get("collection_error") or not t.get("scheduler_name")
                                       or t.get("pod_phase") != "Succeeded"
                                       for t in w["tasks"]) for w in workflows):
                    raise ValueError("incomplete matched scheduler evidence")
                if native:
                    events = parse_scheduler_events("", "")
                    events["binds"] = [{"pod": t["pod_name"], "node": t["node_name"], "at": None}
                                       for w in workflows for t in w["tasks"]]
                else:
                    events = experiment.scheduler_events(f"{EXPERIMENT_PREFIX}{trial_id}-")
                finished = utc_now()
            document["trials"].append({
                "trial_id": trial_id,
                "repetition": repetition,
                "batch": batch,
                "policy": policy,
                "started_at": started,
                "finished_at": finished,
                "scheduler": scheduler,
                "scheduler_events": events,
                "priority_changes": changes,
                "preemptions": None if native else len(events["preemptions"]),
                "workflows": workflows,
                **trial_summary(workflows),
            })
            write_results(args.output, document)
            if not native:
                experiment.clean_experiment_objects()
            print(f"[{index}/{len(schedule)}] {batch}/{policy} rep {repetition}: "
                  f"makespan={document['trials'][-1]['makespan_seconds']:.2f}s "
                  f"mean_response={document['trials'][-1]['mean_response_seconds']:.2f}s "
                  f"preemptions={document['trials'][-1]['preemptions']}", flush=True)
        document["completed_at"] = utc_now()
        write_results(args.output, document)
    except Exception as exc:
        document["error"] = f"{type(exc).__name__}: {exc}"
        document["completed_at"] = None if args.resume else utc_now()
        write_results(args.output, document)
        raise
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
