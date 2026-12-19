from types import SimpleNamespace
from threading import RLock

import pytest

import controlplane.scheduler.main as scheduler_main
from controlplane.scheduler.main import TsScheduler
from models.cluster import ClusterScenario, Node
from models.enums import NodeType, PriorityClass, WorkflowClass
from models.workload import TaskInstance, WorkflowInstance
from services.bandwidth import TransferModel
from services.k8s_cluster import missing_bandwidth_pairs
from services.queue_manager import QueueManager
from services.transfer_prediction import TransferPredictor

MIB = 1024 * 1024


def node(node_id):
    return Node(node_id=node_id, node_type=NodeType.GENERAL, total_cpu=1,
                total_memory=1024, free_cpu=1, free_memory=1024)


def cluster(matrix=None):
    return ClusterScenario(scenario_id="t", name="t", description="",
                           nodes=[node("a"), node("b")],
                           bandwidth_matrix=dict(matrix or {}))


def test_missing_link_uses_slowest_measured_link_not_optimistic_default():
    scenario = cluster({("a", "b"): 90 * MIB, ("b", "c"): 5 * MIB})

    assert scenario.get_bandwidth("b", "a") == 5 * MIB
    assert cluster().get_bandwidth("a", "b") == cluster().default_bandwidth_bytes_per_s
    assert missing_bandwidth_pairs(scenario) == [("b", "a")]
    plan = TransferPredictor("on").begin(scenario, 0)
    assert plan.estimate("pod", "a", {"b": 50 * MIB}, 0) == 10


def test_single_worker_needs_no_probe_and_has_no_inflight_copy():
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler._lock = RLock()
    scheduler._cluster = ClusterScenario("local", "", "", nodes=[node("a")])
    scheduler._bandwidth_gate_open = False
    scheduler._bandwidth_checked_at = float("inf")
    assert scheduler._bandwidth_ready()
    predictor = TransferPredictor("on")
    predictor.begin(scheduler._cluster, 0)
    predictor.bind("consumer", "a", {"a": 96 * MIB}, 1)
    assert not predictor.tracked
    assert predictor.plan.durations() == {}


def test_transfer_model_normalizes_sharing_and_trusts_observations_gradually():
    model = TransferModel(prior_weight=3.0)
    model.set_probe({("a", "b"): 96 * MIB})

    assert model.observe("a", "b", 96 * MIB, 3.0, sharing=3) == 96 * MIB
    assert model.estimate("a", "b") == pytest.approx(96 * MIB)

    for _ in range(3):
        model.observe("a", "b", 96 * MIB, 37.0)
    slow = 96 * MIB / 37.0
    estimate = model.estimate("a", "b")
    # Median of [96, slow, slow, slow] is slow; four samples get weight 4/7.
    assert estimate == pytest.approx(1 / ((3 / 7) / (96 * MIB) + (4 / 7) / slow))
    assert slow < estimate < 96 * MIB


def test_transfer_model_apply_rebuilds_from_probe_snapshot():
    model = TransferModel(prior_weight=1.0)
    scenario = cluster({("a", "b"): 100.0})
    model.set_probe(scenario.bandwidth_matrix)
    model.observe("a", "b", 100.0, 4.0)

    model.apply(scenario)
    model.apply(scenario)

    assert scenario.bandwidth_matrix[("a", "b")] == pytest.approx(1 / (0.5 / 100 + 0.5 / 25))


def scheduler_with_task(inputs):
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler._lock = RLock()
    scheduler.queue = QueueManager()
    scheduler.transfers = TransferModel(prior_weight=1.0)
    scheduler._active_pulls = {}
    scheduler._cluster = cluster({("a", "b"): 100.0})
    scheduler.transfers.set_probe(scheduler._cluster.bandwidth_matrix)
    workflow = WorkflowInstance(
        workflow_instance_id="wf", workflow_template_id="wf",
        workflow_class=WorkflowClass.BATCH, priority=PriorityClass.BATCH,
        preemptable=True, task_instances={})
    for name in ("pod-1", "pod-2"):
        workflow.task_instances[name] = TaskInstance(
            task_instance_id=name, workflow_instance_id="wf",
            task_template_id="t", input_bytes_by_node=dict(inputs))
    scheduler.queue.admitted_workflows["wf"] = workflow
    return scheduler


def test_scheduler_learns_from_single_remote_input_with_sharing(monkeypatch, capsys):
    monkeypatch.setattr(scheduler_main, "TRANSFER_LEARNING", True)
    scheduler = scheduler_with_task({"a": 100})

    assert scheduler._register_pulls("pod-1", "b") == {"a": {"bytes": 100, "sharing": 1}}
    pulls = scheduler._register_pulls("pod-2", "b")
    assert pulls == {"a": {"bytes": 100, "sharing": 2}}

    scheduler._learn_transfer("pod-2", "b", pulls, 8.0)

    assert "pod-2" not in scheduler._active_pulls
    assert scheduler.transfers.observations("a", "b") == 1
    assert scheduler._cluster.bandwidth_matrix[("a", "b")] == pytest.approx(
        1 / (0.5 / 100 + 0.5 / 25))
    assert "[XFER] 'pod-2'" in capsys.readouterr().out


def test_scheduler_does_not_learn_when_disabled_or_inputs_are_ambiguous(monkeypatch):
    scheduler = scheduler_with_task({"a": 100, "c": 50})
    pulls = scheduler._register_pulls("pod-1", "b")
    monkeypatch.setattr(scheduler_main, "TRANSFER_LEARNING", True)
    scheduler._learn_transfer("pod-1", "b", pulls, 8.0)
    assert scheduler.transfers.observations("a", "b") == 0

    single = scheduler_with_task({"a": 100})
    monkeypatch.setattr(scheduler_main, "TRANSFER_LEARNING", False)
    single._learn_transfer("pod-1", "b", single._register_pulls("pod-1", "b"), 8.0)
    assert single.transfers.observations("a", "b") == 0
    assert single._cluster.bandwidth_matrix[("a", "b")] == 100.0


def test_bandwidth_gate_waits_for_all_pairs_then_opens(monkeypatch, capsys):
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler._lock = RLock()
    scheduler._cluster = cluster({("a", "b"): 100.0})
    scheduler._bandwidth_gate_open = False
    scheduler._bandwidth_wait_logged = False
    scheduler._bandwidth_checked_at = float("inf")
    scheduler._bandwidth_deadline = float("inf")

    assert scheduler._bandwidth_ready() is False
    scheduler._cluster.bandwidth_matrix[("b", "a")] = 50.0
    assert scheduler._bandwidth_ready() is True
    assert scheduler._bandwidth_ready() is True
    output = capsys.readouterr().out
    assert "waiting for bandwidth probes: 1/2" in output
    assert "bandwidth ready: 2 worker pairs probed" in output


def test_bandwidth_gate_opens_after_deadline_with_fallback(capsys):
    scheduler = TsScheduler.__new__(TsScheduler)
    scheduler._lock = RLock()
    scheduler._cluster = cluster({("a", "b"): 100.0})
    scheduler._bandwidth_gate_open = False
    scheduler._bandwidth_wait_logged = False
    scheduler._bandwidth_checked_at = float("inf")
    scheduler._bandwidth_deadline = 0.0

    assert scheduler._bandwidth_ready() is True
    assert "1/2 pairs unprobed" in capsys.readouterr().out
