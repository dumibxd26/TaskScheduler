import pytest

from analyze_transfer_predictions import replay, summarize
from models.cluster import ClusterScenario
from services.transfer_prediction import TransferPlan, TransferPredictor


def test_short_download_releases_bandwidth_and_delayed_start_joins_mid_copy():
    plan = TransferPlan({}, 10)
    plan.add("long", "b", {"a": 100})
    plan.add("short", "b", {"a": 20}, delay=2)
    plan.add("reverse", "a", {"b": 50})

    assert plan.durations() == {"long": 12, "short": 4, "reverse": 5}
    plan.advance(4)
    assert plan.durations() == {"long": 8, "short": 2, "reverse": 1}


def test_serial_inputs_share_ingress_and_egress_but_local_reads_do_not_compete():
    plan = TransferPlan({}, 10)
    plan.add("one", "b", {"b": 500, "a": 50, "c": 30})
    assert plan.estimate("two", "d", {"a": 50}, 0) == 10
    assert plan.estimate("two", "b", {"d": 50}, 0) == 10
    assert plan.estimate("two", "b", {"b": 500}, 0) == 0
    assert plan.durations() == {"one": 8}


def test_directed_learning_merges_overlaps_and_does_not_reblend_on_refresh():
    model = TransferPredictor("on")
    cluster = ClusterScenario("t", "", "", bandwidth_matrix={("a", "b"): 10, ("b", "a"): 30})
    for start in (1, 3):
        model.observe({"a": 120}, "b", {
            "started_at_epoch": start, "transfer_seconds": 10, "io_bytes_read": 120})
    # 240 bytes over one 12-second busy period; the probe has weight 3.
    for bad in (0, float("nan"), -1):
        model.observe({"a": 120}, "b", {
            "started_at_epoch": 20, "transfer_seconds": bad, "io_bytes_read": 120})
    model.observe({"a": 120, "c": 100}, "b", {
        "started_at_epoch": 30, "transfer_seconds": 1, "io_bytes_read": 120})
    for now in (100, 110):
        plan = model.begin(cluster, now)
        assert plan.bandwidth("a", "b") == 12.5
        assert plan.bandwidth("b", "a") == 30
    assert cluster.get_bandwidth("a", "b") == 10


def test_progress_uses_recent_deltas_and_rejects_stale_samples():
    cluster = ClusterScenario("t", "", "", bandwidth_matrix={("a", "b"): 20})
    model = TransferPredictor("shadow")
    model.begin(cluster, 0)
    model.bind("pod", "b", {"a": 200}, 0)
    model.update("pod", {"a": 10}, 1, now=1)
    assert model.begin(cluster, 1).durations()["pod"] == 19
    model.update("pod", {"a": 15}, 2, now=2)
    model.update("pod", {"a": 10}, 1, now=3)
    assert model.begin(cluster, 3).durations()["pod"] == 35
    assert model.begin(cluster, 6).bandwidth("a", "b") == 20
    with pytest.raises(ValueError):
        model.update("pod", {"a": 201}, 7, now=7)
    model.update("pod", {"a": 200}, 8, now=8)
    assert not model.begin(cluster, 8).pulls


def test_replay_does_not_see_later_arrivals_or_actual_durations():
    trial = {
        "scheduler_events": {"predictions": [
            {"pod": pod, "node": "b", "decided_at": now, "startup_s": 0,
             "inputs": [{"producer": "a", "bytes": 100, "bandwidth_bytes_s": 10}],
             "transfer_s": 10} for pod, now in [("first", 1), ("second", 3)]]},
        "workflows": [{"tasks": [
            {"pod_name": pod, "node_name": "b", "transfer_mode": "remote",
             "metrics": {"transfer_seconds": measured}}
            for pod, measured in [("first", 1), ("second", 300)]]}],
    }
    trial["scheduler_events"]["transfer_updates"] = [
        {"pod": "second", "received": {"a": 50}, "elapsed_s": 100, "remaining_s": 170},
        {"pod": "second", "received": {"a": 80}, "elapsed_s": 200, "remaining_s": 100},
    ]
    rows = list(replay(trial))
    assert [r["batch_replay"] for r in rows] == [10, 18]
    assert summarize(rows)["revised"]["count"] == 1
    assert summarize(rows)["revised"]["median_abs_pct"] == 10
