"""Fail-closed checks for a dedicated, homogeneous-slot Kubernetes comparison."""

from __future__ import annotations

import math
from contextlib import contextmanager

from models.enums import NodeType
from services.k8s_cluster import SYSTEM_NAMESPACES
from services.quantities import parse_quantity


NATIVE_POLICY = "kube-native"
CONTROLLER = "ts-controller"
SCHEDULER_ENV = "TS_POD_SCHEDULER_NAME"


def resources(requests):
    return (math.ceil(1000 * parse_quantity(requests.get("cpu", 0))),
            math.ceil(parse_quantity(requests.get("memory", 0))))


def slot_requirements(templates):
    """The same whole-millicore, whole-byte requests must bind both schedulers."""
    slots = set()
    allowed = set(NodeType.__members__)
    for template in templates:
        spec = template["spec"]
        if spec.get("gangGroupId") or spec.get("checkpointable"):
            raise ValueError("kube-native requires independent Pods without gang or checkpoint volumes")
        allowed.intersection_update(spec["compatibleNodeTypes"])
        physical = spec.get("physicalResources") or {}
        slot = []
        for resource, multiplier in (("cpu", 1000), ("memory", 1)):
            key = f"{resource}Request"
            demand = parse_quantity(spec[key])
            request = parse_quantity(physical.get(key, spec[key]))
            limit = parse_quantity(physical.get(f"{resource}Limit", request))
            amount = demand * multiplier
            if demand <= 0 or amount != int(amount) or not demand == request == limit:
                raise ValueError(f"kube-native requires identical logical/physical requests "
                                 f"and limits for {template['metadata']['name']} ({resource})")
            slot.append(int(amount))
        slots.add(tuple(slot))
    if len(slots) != 1 or not allowed:
        raise ValueError("kube-native requires one common slot size and compatible worker types")
    cpu, memory = slots.pop()
    return {"cpu_milli": cpu, "memory_bytes": memory, "allowed_types": sorted(allowed)}


def reserved_resources(pod):
    spec = pod.spec
    if getattr(spec, "resources", None) or any(
            getattr(c, "restart_policy", None) for c in spec.init_containers or []):
        raise ValueError("unsupported pod-level resources or restartable init container")

    def demand(container):
        requests = container.resources.requests if container.resources else None
        return resources(requests or {})

    regular = [demand(c) for c in spec.containers]
    initial = [demand(c) for c in spec.init_containers or []]
    overhead = resources(spec.overhead or {})
    return tuple(max([sum(c[i] for c in regular)] + [c[i] for c in initial]) + overhead[i]
                 for i in range(2))


def worker_slots(nodes, pods, slot):
    """Compare feasible placements, not just raw node budgets.

    TS caps capacity at labels and excludes system namespaces. Kubernetes
    instead charges system requests and has a pod-count constraint.
    """
    inventory = {}
    for node in nodes:
        labels = node.metadata.labels or {}
        name = node.metadata.name
        blocked = node.spec.unschedulable or any(
            taint.effect in ("NoSchedule", "NoExecute") for taint in node.spec.taints or [])
        if "node-type" not in labels:
            if not blocked:
                raise ValueError(f"kube-native could schedule on unlabelled node {name}")
            continue
        if (blocked or node.spec.taints or labels["node-type"] not in slot["allowed_types"]
                or not any(c.type == "Ready" and c.status == "True"
                           for c in node.status.conditions or [])):
            raise ValueError(f"worker eligibility mismatch on {name}")
        budget = node.status.allocatable
        if not {"ts.capacity/cpu", "ts.capacity/memory"} <= labels.keys():
            raise ValueError(f"missing task capacity labels on {name}")
        if not budget or not {"cpu", "memory", "pods"} <= budget.keys():
            raise ValueError(f"missing allocatable resources on {name}")
        cpu, memory = resources(budget)
        system = []
        for pod in pods:
            if pod.spec.node_name != name or pod.status.phase in ("Succeeded", "Failed"):
                continue
            if pod.metadata.namespace not in SYSTEM_NAMESPACES or pod.metadata.deletion_timestamp:
                raise ValueError(f"worker {name} is not isolated: {pod.metadata.name}")
            system.append(reserved_resources(pod))
        native = min((cpu - sum(r[0] for r in system)) // slot["cpu_milli"],
                     (memory - sum(r[1] for r in system)) // slot["memory_bytes"],
                     int(budget["pods"]) - len(system))
        capacity = float(labels["ts.capacity/cpu"]), float(labels["ts.capacity/memory"])
        if not all(math.isfinite(v) and v > 0 for v in capacity):
            raise ValueError(f"invalid capacity labels on {name}")
        custom = min(min(cpu, capacity[0] * 1000) // slot["cpu_milli"],
                     min(memory, capacity[1] * 2**20) // slot["memory_bytes"])
        if native <= 0 or native != custom:
            raise ValueError(f"slot capacity mismatch on {name}: native={native}, custom={custom}")
        inventory[name] = {"slots": native, "node_type": labels["node-type"]}
    if not inventory:
        raise ValueError("no eligible workers for kube-native")
    return inventory


def verify_pod(pod, comparison, scheduler):
    spec = pod.spec
    slot = comparison["slot"]
    expected = slot["cpu_milli"], slot["memory_bytes"]
    if (spec.scheduler_name != scheduler or spec.node_name not in comparison["workers"]
            or len(spec.containers) != 1 or spec.init_containers or spec.overhead
            or spec.node_selector or spec.affinity or spec.topology_spread_constraints
            or reserved_resources(pod) != expected
            or resources(spec.containers[0].resources.limits or {}) != expected):
        raise ValueError(f"scheduler or resource mismatch for {pod.metadata.name}")
    annotations = pod.metadata.annotations
    logical = resources({r: annotations[f"ts.scheduler/logical_{r}_request"]
                         for r in ("cpu", "memory")})
    types = annotations["ts.scheduler/compatible_node_types"].split(",")
    if logical != expected or any(w["node_type"] not in types
                                  for w in comparison["workers"].values()):
        raise ValueError(f"logical demand or compatibility mismatch for {pod.metadata.name}")


def controller_setting(experiment, namespace):
    deployment = experiment.apps.read_namespaced_deployment(CONTROLLER, namespace)
    controller, = [c for c in deployment.spec.template.spec.containers if c.name == "controller"]
    env = {item.name: item for item in controller.env or []}
    setting = env.get(SCHEDULER_ENV)
    if (deployment.spec.replicas != 1 or controller.env_from
            or experiment.namespace in SYSTEM_NAMESPACES
            or (setting and setting.value != "ts-scheduler")
            or (env["TS_NAMESPACE"].value if "TS_NAMESPACE" in env else "default")
            != experiment.namespace):
        raise ValueError("kube-native requires one dedicated ts-controller using ts-scheduler")
    return setting.value if setting else None


@contextmanager
def native_controller(experiment, namespace):
    previous = controller_setting(experiment, namespace)

    def switch(value):
        entry = {"name": SCHEDULER_ENV}
        entry.update({"$patch": "delete"} if value is None else {"value": value})
        patch = {"spec": {"template": {"spec": {"containers": [
            {"name": "controller", "env": [entry]}]}}}}
        experiment.apps.patch_namespaced_deployment(CONTROLLER, namespace, patch)
        experiment.wait_for_rollout(CONTROLLER)

    try:
        switch("default-scheduler")
        yield
    finally:
        # A restarted controller can readmit existing Workflow CRs.
        try:
            experiment.clean_experiment_objects()
        finally:
            switch(previous)
