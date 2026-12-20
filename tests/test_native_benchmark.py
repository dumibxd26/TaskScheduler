import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
import yaml
from kubernetes import client

import run_k8s_experiment as runner
from experiments.k8s.native import (
    SCHEDULER_ENV, native_controller, slot_requirements, verify_pod, worker_slots,
)


@pytest.fixture
def slot(project_root):
    path = project_root / "experiments" / "k8s" / "fixed-templates.yaml"
    return slot_requirements(yaml.safe_load_all(path.read_text()))


def test_native_rejects_accelerated_templates(project_root):
    path = project_root / "experiments" / "k8s" / "tasktemplates.yaml"
    with pytest.raises(ValueError, match="requests and limits"):
        slot_requirements(yaml.safe_load_all(path.read_text()))


def test_equivalent_slots_count_system_reservations_and_worker_eligibility(slot):
    worker = NS(metadata=NS(name="worker", labels={"node-type": "GENERAL",
                "ts.capacity/cpu": "1", "ts.capacity/memory": "1536"}),
                spec=NS(unschedulable=False, taints=[]),
                status=NS(conditions=[NS(type="Ready", status="True")],
                          allocatable={"cpu": "1500m", "memory": "2Gi", "pods": "20"}))
    system = client.V1Pod(
        metadata=client.V1ObjectMeta(namespace="kube-system", name="daemon"),
        status=client.V1PodStatus(phase="Running"),
        spec=client.V1PodSpec(node_name="worker", containers=[client.V1Container(
            name="agent", resources=client.V1ResourceRequirements(requests={"cpu": "200m"}))]))
    assert worker_slots([worker], [system], slot)["worker"]["slots"] == 2
    with pytest.raises(ValueError, match="capacity mismatch"):
        worker_slots([worker], [], slot)
    worker.spec.taints = [NS(effect="NoSchedule")]
    with pytest.raises(ValueError, match="eligibility"):
        worker_slots([worker], [system], slot)
    worker.spec.taints = []
    worker.metadata.labels.clear()
    with pytest.raises(ValueError, match="unlabelled"):
        worker_slots([worker], [system], slot)


def test_verify_effective_pod_requests_and_scheduler(slot):
    comparison = {"slot": slot, "workers": {"worker": {"node_type": "GENERAL"}}}
    req = {"cpu": "500m", "memory": "256Mi"}
    pod = client.V1Pod(
        metadata=client.V1ObjectMeta(name="task", annotations={
            "ts.scheduler/logical_cpu_request": "0.5",
            "ts.scheduler/logical_memory_request": "256Mi",
            "ts.scheduler/compatible_node_types": "GENERAL"}),
        spec=client.V1PodSpec(scheduler_name="default-scheduler", node_name="worker", containers=[
            client.V1Container(name="worker", resources=client.V1ResourceRequirements(
                requests=req, limits=req.copy()))]))
    verify_pod(pod, comparison, "default-scheduler")
    with pytest.raises(ValueError, match="scheduler"):
        verify_pod(pod, comparison, "ts-scheduler")
    pod.spec.containers[0].resources.limits["cpu"] = "600m"
    with pytest.raises(ValueError, match="resource"):
        verify_pod(pod, comparison, "default-scheduler")


@pytest.mark.parametrize("previous", [None, "ts-scheduler"])
def test_native_controller_restores_exact_env_on_exception(previous):
    experiment = Mock(namespace="default")
    env = [NS(name=SCHEDULER_ENV, value=previous)] if previous else []
    container = NS(name="controller", env=env, env_from=None)
    experiment.apps.read_namespaced_deployment.return_value = NS(
        spec=NS(replicas=1, template=NS(spec=NS(containers=[container]))))
    with pytest.raises(RuntimeError, match="failed trial"):
        with native_controller(experiment, "ts-system"):
            raise RuntimeError("failed trial")
    calls = experiment.apps.patch_namespaced_deployment.call_args_list
    entries = [c.args[2]["spec"]["template"]["spec"]["containers"][0]["env"][0]
               for c in calls]
    assert entries == [{"name": SCHEDULER_ENV, "value": "default-scheduler"},
                       ({"name": SCHEDULER_ENV, "value": previous} if previous else
                        {"name": SCHEDULER_ENV, "$patch": "delete"})]
    assert experiment.wait_for_rollout.call_count == 2
    experiment.clean_experiment_objects.assert_called_once()


def test_native_arm_bypasses_ts_policy_but_requires_real_scheduler_evidence(
        tmp_path, project_root, slot, monkeypatch):
    experiment = Mock(namespace="default")
    experiment.comparison = {"slot": slot, "workers": {"worker": {"slots": 1, "node_type": "GENERAL"}}}
    experiment.cluster_metadata.return_value = {}
    experiment.worker_nodes.return_value = ["worker"]
    experiment.apply_tasktemplates.return_value = [
        "analytics-ingest", "analytics-aggregate", "analytics-archive"]
    controller = NS(name="controller", env=[], env_from=None)
    experiment.apps.read_namespaced_deployment.return_value = NS(
        spec=NS(replicas=1, template=NS(spec=NS(containers=[controller]))))
    monkeypatch.setattr(runner, "KubernetesExperiment", lambda *args: experiment)
    monkeypatch.setattr(runner, "calibrate", lambda *args: {"profiles_json": "warm"})

    def collect(name):
        assert experiment.pod_scheduler == "default-scheduler"
        return {"name": name, "state": "FINISHED", "response_seconds": 3,
                "completion_epoch": 8, "admitted_epoch": 5, "tasks": [
                    {"name": task, "pod_phase": "Succeeded", "node_name": "worker",
                     "pod_name": f"{name}-{task}", "scheduler_name": experiment.pod_scheduler}
                    for task in ("generate", "daily-balances", "archive")]}

    experiment.collect_workflow.side_effect = collect
    output = tmp_path / "trial.json"
    examples = project_root / "experiments" / "k8s"
    runner.main(["--profile", "physical-k3s", "--templates", str(examples / "fixed-templates.yaml"),
                 "--batch-file", str(examples / "fixed-batches.yaml"), "--batches", "analytics",
                 "--policies", "kube-native", "--repetitions", "1", "--output", str(output)])
    trial, = json.loads(output.read_text())["trials"]
    assert trial["scheduler"]["scheduler_name"] == "default-scheduler"
    assert len(trial["scheduler_events"]["binds"]) == 6
    assert trial["preemptions"] is None
    experiment.configure_scheduler.assert_not_called()
    experiment.scheduler_events.assert_not_called()
