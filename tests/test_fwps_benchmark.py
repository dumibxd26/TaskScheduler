import gzip
import json
import shutil

import pytest

import run_k8s_experiment as runner
from analyze_fwps import analyze
from tasks.emulation import StagedInputs
from tasks.task_analytics import task_analytics


def test_transaction_pipeline_consumes_real_fixed_size_input(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TS_INPUTS_DIR", str(tmp_path))
    monkeypatch.setenv("TS_OUTPUTS_DIR", str(tmp_path))
    monkeypatch.setenv("TS_ROWS", "100")
    monkeypatch.setenv("TS_STAGE", "ingest")
    monkeypatch.setenv("TS_NODE_NAME", "worker")
    monkeypatch.setenv("TS_NODE_SPEEDS", '{"worker":{"io":0.25,"cpu":3}}')
    task_analytics.main()
    raw = (tmp_path / "transactions.bin").read_bytes()
    assert len(raw) == 1200
    monkeypatch.setenv("generated_file_path", "transactions.bin")

    def stage(inputs):
        shutil.copy(tmp_path / "transactions.bin", tmp_path / "ts_parent_generate-transactions.bin")
        return StagedInputs(input_bytes=len(raw))

    monkeypatch.setattr(task_analytics, "stage_parent_inputs", stage)
    for name in ("aggregate", "archive"):
        monkeypatch.setenv("TS_STAGE", name)
        task_analytics.main()
    assert gzip.decompress((tmp_path / "transactions.bin.gz").read_bytes()) == raw
    total = sum(int(row.split(",")[2]) for row in (tmp_path / "balances.csv").read_text().splitlines())
    assert total == sum(amount for _, _, amount in task_analytics.ROW.iter_unpack(raw))
    metrics, _, _ = runner.task_metrics(capsys.readouterr().out)
    assert metrics["io_bytes_read"] == 1200
    assert metrics["emulation"]["standalone_fixture"] is False


class FakeExperiment:
    comparison = None

    def __init__(self, *args):
        self.bodies = {}

    def apply_tasktemplates(self, path):
        return ["analytics-ingest", "analytics-archive", "analytics-aggregate"]

    def clean_experiment_objects(self):
        self.bodies.clear()

    def refresh_bandwidth(self):
        pass

    def cluster_metadata(self, profile):
        return {}

    def worker_nodes(self):
        return ["worker"]

    def write_profile_configmap(self, configmap, profiles):
        assert profiles == "warm"

    def configure_scheduler(self, policy, *args, **kwargs):
        return {"warm_profile_loaded": True, "policy": policy, **kwargs}

    def create_workflow(self, body):
        self.bodies[body["metadata"]["name"]] = body

    def wait_for_workflows(self, names):
        assert set(names) == set(self.bodies)

    def collect_workflow(self, name):
        body = self.bodies[name]
        labels = body["metadata"]["labels"]
        shape = labels["ts.io/experiment-shape"]
        policy = labels["ts.io/experiment-policy"]
        # An apparent individual improvement harms the other workflow.
        responses = {"holdout-eft": [3, 17], "holdout-heft": [7, 5], "fwps-shadow": [2, 2]}
        response = responses[policy][shape == "audit"]
        return {"name": name, "shape": shape, "state": "FINISHED",
                "response_seconds": response, "admitted_epoch": 100,
                "completion_epoch": 100 + response,
                "tasks": [{"state": "FINISHED", "name": t["name"]} for t in body["spec"]["tasks"]]}

    def scheduler_events(self, prefix):
        name = f"{prefix}reporting"
        return {"preemptions": [], "fwps": [{
            "workflow": name, "selected": "heft-ra-cap", "recommended": "eft",
            "objective": "global", "shadow": True, "elapsed_ms": 1, "reason": "forecast",
            "at": 101, "candidates": {"heft-ra-cap": {"finishes": {name: 2}},
                                       "eft": {"score": 1}, "heft": {"score": 50}},
        }]}


def test_repeated_shadow_protocol_only_scores_measured_matched_outcomes(
        tmp_path, project_root, monkeypatch):
    monkeypatch.setattr(runner, "KubernetesExperiment", FakeExperiment)
    monkeypatch.setattr(runner, "calibrate", lambda *args: {"profiles_json": "warm"})
    path = tmp_path / "trials.json"
    examples = project_root / "experiments" / "k8s"
    runner.main(["--profile", "physical-k3s", "--policies", "fwps-shadow",
                 "--phase", "final", "--repetitions", "3",
                 "--arbitration", "weighted-fair", "--objective", "global",
                 "--templates", str(examples / "fixed-templates.yaml"),
                 "--batch-file", str(examples / "fixed-batches.yaml"), "--batches", "analytics",
                 "--shadow-candidates", "eft", "heft", "--output", str(path)])
    document = json.loads(path.read_text())
    result = analyze(document)
    assert result["scored"] == 3
    assert result["mean_regret"] == 8
    assert result["shadow"][0]["measured"] == {"eft": 20, "heft": 12}
    assert result["shadow"][0]["control_finish_error_s"] == 1
    holdout = next(t for t in document["trials"] if t["policy"] == "holdout-eft")
    holdout["scheduler"]["workflow_policies"][holdout["workflows"][1]["name"]] = "eft"
    with pytest.raises(ValueError, match="unmatched workflow assignments"):
        analyze(document)
    document["trials"].pop()
    with pytest.raises(ValueError, match="schedule"):
        analyze(document)
