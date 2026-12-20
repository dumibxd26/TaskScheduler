from datetime import datetime, timedelta, timezone
from threading import RLock
from types import SimpleNamespace

from controlplane.controller.main import WorkflowController, _WorkflowState
from controlplane.scheduler.main import TsScheduler
from models.cluster import ClusterScenario, Node
from models.enums import (
    NodeType,
    PriorityClass,
    TaskState,
    WorkflowClass,
)
from models.profile_store import ProfileStore
from models.workload import TaskInstance, WorkflowInstance
from services.data_placement import DataPlacement
from services.observer import ExecutionObserver
from services.queue_manager import QueueManager
from services.transfer_prediction import TransferPredictor


def test_live_workflow_priority_reorders_queued_and_future_tasks_without_eviction(monkeypatch):
    import controlplane.scheduler.main as live

    bindings = []
    core = SimpleNamespace(create_namespaced_pod_binding=lambda **kw: bindings.append(kw["name"]))
    monkeypatch.setattr(live.config, "load_incluster_config", lambda: None)
    monkeypatch.setattr(live.client, "CoreV1Api", lambda: core)
    monkeypatch.setattr(live.client, "CustomObjectsApi", object)
    monkeypatch.setenv("TS_POLICY", "workflow-rr")
    monkeypatch.setenv("TS_WORKFLOW_POLICIES", '{"a":"heft","b":"eft"}')
    monkeypatch.setenv("TS_TRANSFER_PREDICTOR", "off")
    scheduler = TsScheduler()
    worker = Node("worker", NodeType.GENERAL, 2, 1024, 2, 1024)
    scheduler._cluster = ClusterScenario("test", "", "", nodes=[worker])
    controller = WorkflowController.__new__(WorkflowController)
    template = {"taskClass": "CPU_BOUND", "cpuRequest": "1",
                "memoryRequest": "128Mi", "image": "example:v1"}

    def resource(name, priority="BATCH", generation=1):
        return {
            "metadata": {"uid": f"uid-{name}", "name": name,
                         "namespace": "default", "generation": generation},
            "spec": {"priority": priority, "tasks": [
                {"name": f"task-{i}", "template": "t"} for i in range(3)]},
        }

    def pods(name):
        workflow = _WorkflowState(resource(name))
        return [controller._build_pod(workflow, task, template, {})
                for task in workflow.tasks.values()]

    a, b = pods("a"), pods("b")
    scheduler._on_pending_pod(a[0])  # Pod arrives before its Workflow watch event.
    scheduler._sync_owner(resource("a"))
    scheduler._sync_owner(resource("b"))
    scheduler._on_pending_pod(b[0])
    scheduler.engine.run_tick(scheduler._cluster)
    assert bindings == [a[0].metadata.name, b[0].metadata.name]
    scheduler._on_pending_pod(a[1])
    scheduler._on_pending_pod(b[1])
    scheduler._sync_owner(resource("b", "CRITICAL", 2))
    scheduler._on_pending_pod(b[2])  # Old BATCH annotation must not undo the edit.
    assert not scheduler.engine.run_tick(scheduler._cluster).preempt
    assert set(worker.active_tasks) == set(bindings)
    worker.unregister_task(a[0].metadata.name)
    placed, = scheduler.engine.run_tick(scheduler._cluster).place
    assert placed.task_instance_id == b[1].metadata.name
    assert placed.prediction["workflow_policy"] == "eft"
    assert placed.prediction["effective_priority"] == "CRITICAL"
    scheduler._sync_owner(resource("b", "BEST_EFFORT", 3))
    worker.unregister_task(b[1].metadata.name)
    scheduler.engine.run_tick(scheduler._cluster)
    assert bindings[-1] == a[1].metadata.name
    remaining, = scheduler.queue.task_entries
    assert remaining.effective_priority == PriorityClass.BEST_EFFORT
    assert b[0].metadata.name in worker.active_tasks
    scheduler._remove_owner("uid-b")
    assert not scheduler.queue.task_entries


def test_completion_releases_capacity_and_updates_original_task():
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler.store = ProfileStore()
    scheduler.observer = ExecutionObserver(scheduler.store)
    scheduler.data_placement = DataPlacement()
    scheduler.core = SimpleNamespace(
        read_namespaced_pod_log=lambda **kwargs: (
            '__TS_METRICS__={"io_bytes_read": 1024, '
            '"io_bytes_written": 2048, "output_bytes_by_field": '
            '{"result": 4096}, "transfer_seconds": 1.25}')
    )
    scheduler.queue = QueueManager()
    scheduler._lock = RLock()
    scheduler._workflow_last_seen = {}
    scheduler._released_pods = {}
    scheduler.templates = {}
    scheduler._placement_context = {
        "pod-1": {
            "cpu_usage_ratio": 0.5,
            "memory_usage_ratio": 0.25,
            "cpu_temperature": 60.0,
        }
    }
    scheduler._dirty = False

    node = Node(
        node_id="node-a",
        node_type=NodeType.CPU_OPT,
        total_cpu=4,
        total_memory=4096,
        free_cpu=4,
        free_memory=4096,
        cpu_temperature=66.0,
    )
    node.register_task(
        "template-1", "pod-1", cpu_request=1, memory_request=512)
    scheduler._cluster = ClusterScenario(
        scenario_id="test",
        name="test",
        description="",
        nodes=[node],
    )

    task = TaskInstance(
        task_instance_id="pod-1",
        workflow_instance_id="workflow-1",
        task_template_id="template-1",
        state=TaskState.RUNNING,
        assigned_node_id="node-a",
    )
    workflow = WorkflowInstance(
        workflow_instance_id="workflow-1",
        workflow_template_id="workflow-1",
        workflow_class=WorkflowClass.BATCH,
        priority=PriorityClass.BATCH,
        preemptable=True,
        task_instances={"pod-1": task},
    )
    scheduler.queue.admitted_workflows["workflow-1"] = workflow

    started = datetime.now(timezone.utc)
    terminated = SimpleNamespace(
        started_at=started,
        finished_at=started + timedelta(seconds=3),
    )
    pod = SimpleNamespace(
        metadata=SimpleNamespace(
            name="pod-1",
            annotations={
                "ts.scheduler/task_template_id": "template-1",
                "ts.scheduler/workflow_instance_id": "workflow-1",
                "ts.scheduler/task_name": "task-1",
            },
            labels={},
        ),
        spec=SimpleNamespace(node_name="node-a"),
        status=SimpleNamespace(
            phase="Succeeded",
            start_time=started - timedelta(seconds=1),
            container_statuses=[SimpleNamespace(
                state=SimpleNamespace(terminated=terminated))],
        ),
    )

    scheduler._record_completion(pod)

    assert task.state == TaskState.FINISHED
    assert node.active_tasks == {}
    assert node.free_cpu == 4
    assert node.free_memory == 4096
    assert "pod-1" in scheduler._released_pods
    observation = scheduler.store.get_profile(
        "template-1").metrics_by_node["node-a"].observations[0]
    assert observation.runtime == 3
    assert observation.startup == 1
    assert observation.temperature_at_start == 60
    assert observation.temperature_at_end == 66
    assert observation.io_bytes_read == 1024
    assert observation.io_bytes_written == 2048
    assert observation.output_bytes_by_field == {"result": 4096}
    assert observation.transfer_seconds == 1.25
    assert scheduler.data_placement.get_output_size(
        "workflow-1", "task-1", "result") == 4096


def test_preempt_pod_clears_tracking_and_deletes_immediately():
    deleted = []
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler.core = SimpleNamespace(
        delete_namespaced_pod=lambda **kwargs: deleted.append(kwargs))
    scheduler._lock = RLock()
    scheduler._bound_pods = {"pod-1"}
    scheduler._enqueued_pods = {"pod-1"}
    scheduler._pending_pods = {"pod-1": object()}
    scheduler._placement_context = {"pod-1": {"cpu_temperature": 60.0}}
    scheduler._released_pods = {}

    accepted = scheduler.preempt_pod("pod-1")

    assert accepted is True
    assert deleted[0]["name"] == "pod-1"
    assert deleted[0]["grace_period_seconds"] == 0
    assert "pod-1" not in scheduler._bound_pods
    assert "pod-1" not in scheduler._enqueued_pods
    assert "pod-1" not in scheduler._pending_pods
    assert "pod-1" not in scheduler._placement_context
    # A later refresh must not charge the deleted Pod as untracked.
    assert "pod-1" in scheduler._released_pods


def test_pod_policy_fields_build_matching_workflow_model():
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler.queue = QueueManager()
    scheduler.templates = {}
    pod = SimpleNamespace(
        metadata=SimpleNamespace(
            name="pod-1",
            annotations={
                "ts.scheduler/task_template_id": "template-1",
                "ts.scheduler/task_class": "CPU_BOUND",
                "ts.scheduler/compatible_node_types": "CPU_OPT,MEM_OPT",
                "ts.scheduler/workflow_instance_id": "workflow-1",
                "ts.scheduler/priority": "CRITICAL",
                "ts.scheduler/workflow_class": "BURST",
                "ts.scheduler/preemptable": "false",
                "ts.scheduler/logical_cpu_request": "2",
                "ts.scheduler/logical_memory_request": "2Gi",
                "ts.scheduler/data_dependencies": (
                    '[{"parent":"ingest","node":"node-io",'
                    '"bytes":4096}]'),
            },
            labels={},
        ),
        spec=SimpleNamespace(containers=[SimpleNamespace(
            image="task:v1",
            resources=SimpleNamespace(requests={
                "cpu": "0.5", "memory": "256Mi"}),
        )]),
    )

    task, template, workflow_id, priority, workflow_class, preemptable = (
        scheduler._pod_to_models(pod))
    workflow = scheduler._ensure_workflow(
        workflow_id, priority, workflow_class, preemptable)

    assert workflow.priority == PriorityClass.CRITICAL
    assert workflow.workflow_class == WorkflowClass.BURST
    assert workflow.preemptable is False
    assert task.parent_node_ids == ["node-io"]
    assert task.input_bytes_by_node == {"node-io": 4096}
    assert template.cpu_request == 2
    assert template.memory_request == 2048


def test_progress_poll_handles_malformed_logs_and_completion_during_read(monkeypatch, capsys):
    from run_k8s_experiment import parse_scheduler_events

    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler._lock = RLock()
    scheduler.transfer_predictor = model = TransferPredictor("on")
    scheduler._cluster = cluster = ClusterScenario("t", "", "", bandwidth_matrix={("a", "b"): 10})
    model.begin(cluster, 100)
    for pod in ("invalid", "completed", "active"):
        model.bind(pod, "b", {"a": 100}, 0)

    def read_log(name, **kwargs):
        assert not scheduler._lock._is_owned()
        if name == "invalid":
            return '__TS_TRANSFER__={"received": [100], "elapsed_s": 1}'
        if name == "completed":
            model.discard(name)
        return '__TS_TRANSFER__={"received": {"a": 25}, "elapsed_s": 2}'

    monkeypatch.setattr("controlplane.scheduler.main.time.time", lambda: 102)
    scheduler.core = SimpleNamespace(read_namespaced_pod_log=read_log)
    scheduler._poll_transfers()
    assert model.plan.pulls["active"].remaining == {"a": 75}
    assert "completed" not in model.plan.pulls
    assert set(model.progress) == {"active"}
    events = parse_scheduler_events(capsys.readouterr().out, "active")
    assert events["predictions"] == []
    assert events["transfer_updates"] == [{
        "pod": "active", "at": 102, "received": {"a": 25}, "elapsed_s": 2, "remaining_s": 15}]