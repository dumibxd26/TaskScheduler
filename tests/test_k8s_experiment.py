from collections import Counter
import json

import pytest
from kubernetes.client.rest import ApiException

from run_k8s_experiment import (
    KubernetesExperiment,
    SUPPORTED_POLICIES,
    batch_bodies,
    calibration_bodies,
    load_batches,
    load_resume_document,
    parse_scheduler_events,
    task_metrics,
    trial_schedule,
    trial_summary,
)


def resume_document(path, schedule):
    repetition, batch, policy = schedule[0]
    path.write_text(json.dumps({
        "schema_version": 2,
        "experiment": "kind-validation",
        "profile": "balanced",
        "seed": 2026,
        "repetitions": 3,
        "policies": list(SUPPORTED_POLICIES),
        "batches": ["priority", "dag"],
        "schedule": [list(row) for row in schedule],
        "calibration": {"profiles_json": '{"profiles": {}}'},
        "trials": [{
            "trial_id": "t001", "repetition": repetition, "batch": batch, "policy": policy,
            "finished_at": "2026-12-06T00:00:00Z",
            "scheduler": {"warm_profile_loaded": True},
            "workflows": [{"state": "FINISHED"}],
        }],
        "completed_at": None,
    }))
    return path


def test_resume_document_preserves_exact_completed_prefix(tmp_path):
    schedule = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 2026)
    path = resume_document(tmp_path / "balanced.json", schedule)
    document, saved_schedule, completed = load_resume_document(
        str(path), profile="balanced", seed=2026, repetitions=3,
        policies=list(SUPPORTED_POLICIES), batches=["priority", "dag"])
    assert completed == 1
    assert document["trials"][0]["trial_id"] == "t001"
    assert saved_schedule == schedule


def test_resume_document_rejects_protocol_drift(tmp_path):
    schedule = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 2026)
    path = resume_document(tmp_path / "balanced.json", schedule)
    document = json.loads(path.read_text())
    document["schedule"][0][2] = "fcfs"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="schedule differs"):
        load_resume_document(str(path), profile="balanced", seed=2026, repetitions=3,
                             policies=list(SUPPORTED_POLICIES), batches=["priority", "dag"])


def test_resume_rejects_switching_to_new_predictor(tmp_path):
    schedule = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 2026)
    path = resume_document(tmp_path / "balanced.json", schedule)
    with pytest.raises(ValueError, match="transfer-predictor"):
        load_resume_document(str(path), profile="balanced", seed=2026, repetitions=3,
                             policies=list(SUPPORTED_POLICIES), batches=["priority", "dag"],
                             transfer_predictor="shadow")


def test_experiment_rejects_stacking_transfer_models_before_rollout():
    experiment = KubernetesExperiment.__new__(KubernetesExperiment)
    experiment.transfer_predictor = "shadow"
    with pytest.raises(ValueError, match="either legacy"):
        experiment.configure_scheduler("heft", 1, "profiles", "/data/p", transfer_learning=True)


def test_trial_schedule_runs_each_pair_once_per_repetition_reproducibly():
    first = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 2026)
    again = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 2026)
    other = trial_schedule(["priority", "dag"], list(SUPPORTED_POLICIES), 3, 7)

    assert first == again and first != other
    counts = Counter((batch, policy) for _, batch, policy in first)
    assert set(counts.values()) == {3}
    for repetition in (1, 2, 3):
        pairs = [(b, p) for r, b, p in first if r == repetition]
        assert len(pairs) == len(set(pairs)) == 2 * len(SUPPORTED_POLICIES)


def test_batch_bodies_follow_the_shared_definition(project_root):
    batches = load_batches(project_root / "experiments" / "k8s" / "batches.yaml")

    priority = batch_bodies(batches, "priority", "run", "t007", "adaptive")
    dag = batch_bodies(batches, "dag", "run", "t008", "heft")

    assert [arrival for arrival, _ in priority] == [
        "start", "delayed", "delayed", "delayed", "delayed"]
    assert {arrival for arrival, _ in dag} == {"start"}
    for _, body in priority + dag:
        assert len(body["metadata"]["name"]) <= 63
        assert body["metadata"]["labels"]["ts.io/experiment-trial"] in {"t007", "t008"}
    pressure = priority[0][1]
    assert pressure["spec"]["priority"] == "BEST_EFFORT"
    assert sum(len(body["spec"]["tasks"]) for _, body in priority) == 20
    assert sum(len(body["spec"]["tasks"]) for _, body in dag) == 17


def test_calibration_requests_three_samples_per_worker_and_template():
    bodies = calibration_bodies(["experiment-cpu", "experiment-io"], 4, "run")

    assert [len(body["spec"]["tasks"]) for body in bodies] == [12, 12]
    assert {task["template"] for task in bodies[0]["spec"]["tasks"]} == {"experiment-cpu"}


def test_task_metrics_extracts_remote_transfer_and_metrics():
    metrics, mode, source = task_metrics(
        "[LOCAL] /data/outputs/a -> /data/inputs/a\n"
        "[FETCH] http://node/a -> /data/inputs/b\n"
        '__TS_METRICS__={"runtime_seconds": 1.5}\n')

    assert metrics == {"runtime_seconds": 1.5}
    assert mode == "remote"
    assert source.startswith("[FETCH]")


def test_scheduler_events_keep_cluster_clock_timestamps():
    log = "\n".join([
        "[BIND] 'ts-exp-t001-pipeline-ingest-1' -> 'ts-node-io' at=100.250",
        "[BIND] 'ts-exp-t002-other' -> 'ts-node-io' at=101.000",
        "[PREEMPT] 'ts-exp-t001-pressure-long-1' from ts-node-cpu (kill_restart) at=102.5",
        "[SCHED] tick error: boom ts-exp-t001-x",
    ])

    events = parse_scheduler_events(log, "ts-exp-t001-")

    assert events["binds"] == [{
        "pod": "ts-exp-t001-pipeline-ingest-1", "node": "ts-node-io", "at": 100.25}]
    assert events["preemptions"][0]["at"] == 102.5
    assert len(events["error_lines"]) == 1


def test_engine_predictions_and_holds_reach_trial_events(capsys):
    from engine import SchedulerEngine
    from models.cluster import ClusterScenario, Node
    from models.enums import NodeType, PriorityClass, TaskClass, WorkflowClass
    from models.profile_store import ProfileStore
    from models.workload import (
        TaskInstance, TaskTemplate, WorkflowInstance, WorkflowTemplate)
    from services.policy import EFTPolicy
    from services.queue_manager import QueueManager
    from services.scheduler import PlacementAlgorithm, WorkflowSchedulerRunner
    from services.workflow_manager import ReadinessResolver

    tasks = {
        name: TaskInstance(task_instance_id=name, workflow_instance_id="wf",
                           task_template_id="tmpl")
        for name in ("ts-exp-t001-a", "ts-exp-t001-b")
    }
    tasks["ts-exp-t001-a"].input_bytes_by_node = {"node-b": 1000}
    workflow = WorkflowInstance(
        workflow_instance_id="wf", workflow_template_id="wf-tmpl",
        workflow_class=WorkflowClass.BATCH, priority=PriorityClass.BATCH,
        preemptable=True, task_instances=dict(tasks))
    template = TaskTemplate(
        task_template_id="tmpl", name="task", task_class=TaskClass.CPU_BOUND,
        cpu_request=4, memory_request=128, image_name="task:v1",
        compatible_node_types=[NodeType.GENERAL])
    workflow_template = WorkflowTemplate(
        workflow_template_id="wf-tmpl", name="wf", workflow_class=WorkflowClass.BATCH,
        default_priority=PriorityClass.BATCH, default_preemptable=True,
        tasks={"tmpl": template})
    queue = QueueManager()
    queue.enqueue_ready_tasks(list(tasks.values()), workflow)
    store = ProfileStore()
    cluster = ClusterScenario(
        scenario_id="test", name="test", description="",
        nodes=[Node(node_id="node-a", node_type=NodeType.GENERAL, total_cpu=4,
                    total_memory=4096, free_cpu=4, free_memory=4096)],
        bandwidth_matrix={("node-b", "node-a"): 100.0})
    engine = SchedulerEngine(
        queue, ReadinessResolver(), WorkflowSchedulerRunner(store, PlacementAlgorithm(store)),
        {"wf-tmpl": workflow_template}, policy=EFTPolicy(),
        resolve_dependencies=False, clock=lambda: 50.0)

    engine.run_tick(cluster)
    events = parse_scheduler_events(capsys.readouterr().out, "ts-exp-t001-")

    prediction, = events["predictions"]
    assert prediction["pod"] == "ts-exp-t001-a"
    assert prediction["node"] == "node-a"
    assert prediction["transfer_s"] == 10.0
    assert prediction["finish_at"] == 50.0 + prediction["startup_s"] + 10.0 \
        + prediction["runtime_s"]
    assert prediction["inputs"] == [
        {"producer": "node-b", "bytes": 1000, "bandwidth_bytes_s": 100.0}]
    assert prediction["coverage_exploration"] is True
    assert prediction["decide_ms"] >= 0
    assert events["holds"] == [{
        "pod": "ts-exp-t001-b", "reasons": {"no_feasible_node": 1},
        "first_at": 50.0, "last_at": 50.0}]
    assert events["error_lines"] == []


def test_transfer_learning_events_are_parsed():
    log = ("[XFER] 'ts-exp-t001-leaf' {\"consumer\": \"edge\", \"learned_bytes_s\": 5.0, "
           "\"producer\": \"core\", \"seconds\": 37.0, \"sharing\": 2} at=12.5")

    events = parse_scheduler_events(log, "ts-exp-t001-")

    assert events["transfers"] == [{
        "pod": "ts-exp-t001-leaf", "at": 12.5, "consumer": "edge",
        "learned_bytes_s": 5.0, "producer": "core", "seconds": 37.0, "sharing": 2}]
    assert events["error_lines"] == []


def test_scheduler_wide_errors_are_kept_without_a_trial_prefix():
    log = "\n".join([
        "[SCHED] tick error: 'NoneType' object is not subscriptable",
        "[SCHED] cluster refresh failed: timed out",
        "[BIND] 'ts-exp-t001-a' -> 'ts-node-io' at=1.0",
        "[DONE] 'ts-exp-t001-a' Succeeded on ts-node-io "
        "(runtime=3.000s, startup=1.00s) at=5.5",
    ])

    events = parse_scheduler_events(log, "ts-exp-t001-")

    assert events["completions"] == [{"pod": "ts-exp-t001-a", "at": 5.5}]
    assert events["error_lines"] == []
    assert len(events["scheduler_errors"]) == 2
    assert events["scheduler_errors"][0].startswith("[SCHED] tick error")


def test_trial_summary_uses_admission_and_latest_task_finish():
    workflows = [
        {"response_seconds": 10.0, "completion_epoch": 110.0, "admitted_epoch": 100.0},
        {"response_seconds": 4.0, "completion_epoch": 111.0, "admitted_epoch": 107.0},
    ]

    summary = trial_summary(workflows)

    assert summary["makespan_seconds"] == 11.0
    assert summary["mean_response_seconds"] == 7.0
    assert summary["p95_response_seconds"] == 10.0


def test_delete_ignoring_not_found_only_ignores_404():
    def missing():
        raise ApiException(status=404, reason="Not Found")

    def forbidden():
        raise ApiException(status=403, reason="Forbidden")

    assert KubernetesExperiment.delete_ignoring_not_found(missing) is None
    with pytest.raises(ApiException):
        KubernetesExperiment.delete_ignoring_not_found(forbidden)
