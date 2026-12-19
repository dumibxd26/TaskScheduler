from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from run_k8s_experiment import KubernetesExperiment
from run_node2_benchmarks import Ledger, local
from analyze_node2_results import elapsed, numeric_caps


@pytest.mark.parametrize("mode", ["off", "shadow"])
def test_warm_trial_waits_past_policy_banner(monkeypatch, mode):
    experiment = object.__new__(KubernetesExperiment)
    experiment.transfer_predictor = mode
    experiment.apps = Mock()
    experiment.core = Mock()
    experiment.namespace = "default"
    experiment.core.read_namespaced_config_map.return_value = SimpleNamespace(
        data={"profiles": '{"profiles": {"cpu": {}}}'})
    experiment.wait_for_scheduler = Mock(return_value=SimpleNamespace(metadata=SimpleNamespace(name="pod")))
    banner = "[SCHED] Policy: HEFT (heft)\n"
    ready = banner + "[SCHED] Loaded 1 profile(s) from ConfigMap warm-trial\n"
    logs = [banner, ready]
    if mode == "shadow":
        logs.append(ready + "[SCHED] Transfer predictor: shadow\n")
    experiment.core.read_namespaced_pod_log.side_effect = logs
    monkeypatch.setattr("run_k8s_experiment.time.sleep", lambda _: None)
    result = experiment.configure_scheduler("heft", 2026, "warm-trial", "/data/warm.json")
    assert result["warm_profile_loaded"] is True
    assert experiment.core.read_namespaced_pod_log.call_count == len(logs)
    patch = experiment.apps.patch_namespaced_deployment.call_args.args[2]
    env = patch["spec"]["template"]["spec"]["containers"][0]["env"]
    assert {"name": "TS_TRANSFER_PREDICTOR", "value": mode} in env


def test_local_suite_vectors_match_retained_protocol(tmp_path):
    ledger = Mock(output=tmp_path)
    local(ledger)
    calls = ledger.run.call_args_list
    assert len(calls) == 13
    args = calls[0].args[1]
    assert args[args.index("--seeds") + 1] == "0:20"
    assert args[args.index("--oracle-max-tasks") + 1] == "3"
    args = calls[2].args[1]
    assert args[args.index("--seeds") + 1] == "200:250"
    assert args[args.index("--uncertainty-floor") + 1] == "0.1"
    assert "fcfs" not in args[args.index("--policies") + 1]


def test_ledger_preserves_unrecorded_artifact(tmp_path):
    artifact = tmp_path / "result.json"
    artifact.write_text("{}")
    with pytest.raises(RuntimeError, match="Refusing to overwrite"):
        Ledger(tmp_path).run("test", ["never-execute"], artifact)


def test_report_clock_elapsed_uses_utc_not_perf_counter():
    assert elapsed({"started_at": "2026-11-08T12:00:00+00:00",
                    "finished_at": "2026-11-08T12:10:00+00:00",
                    "wall_seconds": 30}) == 600


def test_repeat_analyzer_rejects_same_directory(tmp_path, capsys):
    from analyze_node2_repeat import main
    import sys

    monkeypatch_argv = ["analyze_node2_repeat.py", "--previous", str(tmp_path),
                        "--current", str(tmp_path)]
    original = sys.argv
    try:
        sys.argv = monkeypatch_argv
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 2
        assert "must differ" in capsys.readouterr().err
    finally:
        sys.argv = original


def test_numeric_caps_ignore_container_names_but_not_limits():
    left = {"docker_caps": {"worker": {"container": "old", "cpus": 1.35, "memory_mib": 1024}}}
    right = {"docker_caps": {"worker": {"container": "new", "cpus": 1.35, "memory_mib": 1024}}}
    assert numeric_caps(left) == numeric_caps(right)
    right["docker_caps"]["worker"]["memory_mib"] = 2048
    assert numeric_caps(left) != numeric_caps(right)