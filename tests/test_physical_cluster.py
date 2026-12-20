import json
import shutil
import subprocess

import pytest
import yaml

from scripts import physical_cluster as lab


def test_offline_and_wrong_vm_never_stop(monkeypatch):
    calls = []

    def fake(*cmd, **kwargs):
        calls.append(cmd)
        return "unrelated-vm"

    monkeypatch.setattr(lab, "run", fake)
    args = ["stop", "--host", "intel", "--confirm-idle", "ts-intel"]
    lab.main(args)
    assert not calls
    with pytest.raises(SystemExit):
        lab.main([*args, "--apply"])
    assert len(calls) == 1 and calls[0][:2] == ("multipass", "exec")


def test_bidirectional_probe_gate():
    nodes = {name: {"metadata": {"annotations": {
        "ts.io/bw-last-probed-at": "2000", f"ts.io/bw-from-{peer}": "15.1",
    }}} for name, peer in (("ts-mac", "ts-intel"), ("ts-intel", "ts-mac"))}
    lab.probes(nodes, 2005)
    with pytest.raises(ValueError, match="stale"):
        lab.probes(nodes, 3000)
    nodes["ts-intel"]["metadata"]["annotations"]["ts.io/bw-from-ts-mac"] = "0.00"
    with pytest.raises(ValueError, match="ts-mac to ts-intel"):
        lab.probes(nodes, 2005)


@pytest.mark.skipif(not shutil.which("helm"), reason="Helm unavailable")
def test_chart_embeds_current_crds_and_opt_in_modes():
    chart = lab.ROOT / "charts" / "ts-scheduler"
    raw = subprocess.check_output([
        "helm", "template", "ts", str(chart), "-n", "ts-system", "--include-crds",
        "--set", "scheduler.policy=workflow-rr,scheduler.transferPredictor=shadow",
        "--set", "client.enabled=true,registry=registry.example.org/lab,taskTemplates.enabled=true",
        "--set-json", 'scheduler.workflowPolicies={"*":"heft","pipeline":"eft"}',
    ])
    resources = {(d["kind"], d["metadata"]["name"]): d for d in yaml.safe_load_all(raw) if d}
    for path in (lab.ROOT / "crds").glob("*.yaml"):
        original = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert resources[original["kind"], original["metadata"]["name"]] == original
    scheduler = resources["Deployment", "ts-scheduler"]["spec"]["template"]["spec"]["containers"][0]
    env = {var["name"]: var["value"] for var in scheduler["env"]}
    assert json.loads(env["TS_WORKFLOW_POLICIES"]) == {"*": "heft", "pipeline": "eft"}
    assert resources["TaskTemplate", "task-cpu"]["spec"]["image"] == "registry.example.org/lab/ts-task-cpu:v1"
    assert resources["Service", "ts-client"]["spec"]["type"] == "ClusterIP"
