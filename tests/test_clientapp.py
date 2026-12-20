"""Gateway tests never use the local kubeconfig or a live cluster."""

from copy import deepcopy
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

from kubernetes.client.exceptions import ApiException
import pytest
import yaml

from clientapp import cli, server


API = "/api/v1"
OPERATOR = {"Authorization": "Bearer " + "o" * 32}
VIEWER = {"Authorization": "Bearer " + "v" * 32}


@pytest.fixture
def gateway(monkeypatch, project_root):
    monkeypatch.setenv("TS_NAMESPACE", "jobs")
    monkeypatch.setenv("TS_SCHEDULER_NAMESPACE", "system")
    monkeypatch.setenv("TS_API_TOKEN", "o" * 32)
    monkeypatch.setenv("TS_VIEWER_TOKEN", "v" * 32)
    monkeypatch.delenv("TS_ARTIFACT_ROOT", raising=False)
    custom, core = Mock(), Mock()
    workflow = yaml.safe_load((project_root / "examples" / "linear-3task.yaml").read_text(encoding="utf8"))
    workflow["metadata"].update(name="demo", namespace="jobs", uid="uid-1",
                                creationTimestamp="2026-10-01T10:00:00Z", annotations={"token": "private"})
    workflow["spec"]["deadlineSeconds"] = 30
    workflow["status"] = {"state": "RUNNING", "tasks": [
        {"name": "ingest", "podName": "demo-ingest-abc", "nodeName": "a", "state": "FINISHED", "attempts": 2}
    ]}
    templates = [{"metadata": {"name": "task-" + kind}, "spec": {
        "cpuRequest": "100m", "env": {"KEY": "private"}, "args": ["private"]}}
        for kind in ["io", "cpu", "mem"]]
    custom.list_namespaced_custom_object.side_effect = lambda plural, **_: {
        "items": templates if plural == "tasktemplates" else [workflow]}
    custom.get_namespaced_custom_object.return_value = workflow
    custom.create_namespaced_custom_object.return_value = workflow
    custom.patch_namespaced_custom_object.return_value = workflow
    owner = NS(api_version="ts.io/v1", uid="uid-1", name="demo", kind="Workflow", controller=True)
    core.read_namespaced_pod.return_value = NS(metadata=NS(owner_references=[owner], labels={
        "ts.io/managed-by": "ts-controller", "ts.io/workflow": "demo", "ts.io/task-name": "ingest"}))
    app = server.create_app(custom=custom, core=core)
    app.testing = True
    return NS(client=app.test_client(), custom=custom, core=core, workflow=workflow, owner=owner)


def test_auth_and_catalog_projection(gateway):
    http = gateway.client
    assert http.get("/healthz").status_code == 200
    assert http.get(API + "/workflows").status_code == 401
    assert http.get(API + "/session", headers=VIEWER).json["role"] == "viewer"
    for url in ("/workflows", "/templates"):
        assert b"private" not in http.get(API + url, headers=VIEWER).data
    for method, path in (("POST", "/workflows"), ("PATCH", "/workflows/demo"),
                         ("DELETE", "/workflows/demo"), ("GET", "/workflows/demo/tasks/ingest/logs")):
        assert http.open(API + path, method=method, headers=VIEWER).status_code == 403
    gateway.core.read_namespaced_pod_log.assert_not_called()


def test_input_is_bound_to_uid_and_cannot_be_replaced(gateway, monkeypatch, tmp_path):
    monkeypatch.setenv("TS_INPUT_ROOT", str(tmp_path))
    http = server.create_app(custom=gateway.custom, core=gateway.core).test_client()
    url = API + "/workflows/demo/input"
    args = dict(data=b"sample", content_type="application/octet-stream")
    assert http.put(url, headers=VIEWER, **args).status_code == 403
    assert http.put(url, headers=OPERATOR, **args).status_code == 409
    gateway.workflow["spec"]["paused"] = True
    gateway.workflow["status"] = {"state": "ADMITTED"}
    assert http.put(url, headers=OPERATOR, **args).status_code == 201
    assert http.put(url, headers=OPERATOR, **args).status_code == 409
    assert (tmp_path / "uid-1" / "input.bin").read_bytes() == b"sample"


def test_validate_submit_same_rules(gateway, project_root):
    raw = (project_root / "examples" / "linear-3task.yaml").read_bytes()
    http = gateway.client
    response = http.post(API + "/validate", headers=VIEWER, data=raw, content_type="application/yaml")
    assert response.status_code == 200
    gateway.custom.create_namespaced_custom_object.assert_not_called()
    doc = response.json["workflow"]
    doc["spec"].update(weight=17, paused=True, retryLimit=2, deadlineSeconds=75)
    assert http.post(API + "/workflows", headers=OPERATOR, json=doc).status_code == 201
    call = gateway.custom.create_namespaced_custom_object.call_args.kwargs
    assert call["namespace"] == "jobs" and call["body"] == doc and call["plural"] == "workflows"
    mutations = [
        {"metadata": {"name": "demo", "namespace": "elsewhere"}},
        {"metadata": {"name": "demo", "finalizers": ["arbitrary"]}},
        {"status": {"state": "FINISHED"}},
        {"spec": dict(doc["spec"], weight=True)},
        {"spec": dict(doc["spec"], retryLimit=11)},
        {"spec": dict(doc["spec"], tasks=[{"name": "a", "template": "unknown"}])},
    ]
    for mutation in mutations:
        assert http.post(API + "/workflows", headers=OPERATOR, json=doc | mutation).status_code == 422
    bad = deepcopy(doc)
    bad["spec"]["tasks"][0]["dependsOn"] = [{"parent": "crunch"}]
    assert "cycle" in http.post(API + "/workflows", headers=OPERATOR, json=bad).json["error"]
    for text in ("spec: {}\nspec: {}", "a: &a [*a]", "---\n{}\n---\n{}", "[["):
        assert http.post(API + "/workflows", data=text, content_type="application/yaml",
                         headers=OPERATOR).status_code == 422
    gateway.custom.create_namespaced_custom_object.assert_called_once()


def test_live_controls_and_uid_preconditions(gateway):
    http = gateway.client
    path = API + "/workflows/demo"
    for changes in ({"tasks": []}, {"priority": "URGENT"}, {"deadlineSeconds": 0}, {"paused": 1}):
        assert http.patch(path, headers=OPERATOR, json=changes).status_code == 422
    changes = {"priority": "CRITICAL", "weight": 80, "paused": True}
    assert http.patch(path, headers=OPERATOR, json=changes).status_code == 200
    assert gateway.custom.patch_namespaced_custom_object.call_args.kwargs["body"] == {
        "metadata": {"uid": "uid-1"}, "spec": changes}
    assert http.delete(path, headers=OPERATOR | {"X-Workflow-UID": "old"}).status_code == 412
    gateway.custom.delete_namespaced_custom_object.assert_not_called()
    assert http.delete(path, headers=OPERATOR).status_code == 202
    assert gateway.custom.delete_namespaced_custom_object.call_args.kwargs["body"]["preconditions"] == {"uid": "uid-1"}


def test_outputs_verify_owner_and_suppress_api_errors(gateway):
    path = API + "/workflows/demo/tasks/ingest/"
    gateway.core.read_namespaced_pod_log.return_value = (
        'progress\npassword=private\n__TS_OUTPUT__={"answer":42,"token":"private"}\n'
        '__TS_METRICS__={"runtime":2}\n__TS_TRANSFER__={"received":{"a":5}}')
    assert gateway.client.get(path + "results", headers=OPERATOR).json == {
        "output": {"answer": 42}, "metrics": {"runtime": 2}, "transfer": {"received": {"a": 5}}}
    response = gateway.client.get(path + "logs", headers=OPERATOR)
    assert "progress" in response.json["logs"] and b"private" not in response.data
    assert gateway.client.get(path + "artifacts/other.dat", headers=OPERATOR).status_code == 404
    gateway.owner.uid = "replaced"
    gateway.core.read_namespaced_pod_log.reset_mock()
    assert gateway.client.get(path + "logs", headers=OPERATOR).status_code == 404
    gateway.core.read_namespaced_pod_log.assert_not_called()
    gateway.custom.get_namespaced_custom_object.side_effect = ApiException(status=403, reason="private")
    response = gateway.client.get(path + "logs", headers=OPERATOR)
    assert response.status_code == 403 and b"private" not in response.data


def test_decisions_and_history(gateway):
    gateway.core.list_namespaced_pod.return_value = NS(items=[
        NS(status=NS(phase="Running"), metadata=NS(name="scheduler-1"))])
    gateway.core.read_namespaced_pod_log.return_value = "\n".join([
        "unrelated private",
        '[FWPS] {"workflow":"demo","uid":"old","reason":"private"}',
        '[FWPS] {"workflow":"demo","selected":"eft","recommended":"adaptive","shadow":true}',
        """[PREDICT] 'wrong' {"node":"private"} at=1.2""",
        """[PREDICT] 'demo-ingest-abc' {"node":"a","startup_s":1,"transfer_s":2,"runtime_s":3} at=1.2""",
    ])
    response = gateway.client.get(API + "/workflows/demo/decisions", headers=VIEWER)
    assert b"private" not in response.data
    fwps, prediction = response.json["items"]
    assert "adaptive" in fwps["explanation"] and "6.00s" in prediction["explanation"]
    assert gateway.core.read_namespaced_pod_log.call_args.kwargs["namespace"] == "system"
    gateway.workflow["status"].update(state="FINISHED", finishedAt="2026-10-01T10:00:28Z")
    summary = gateway.client.get(API + "/history", headers=VIEWER).json
    assert summary["deadlinesMet"] == 1 and summary["medianSeconds"] == 28 and summary["retries"] == 1


def test_directed_receiver_probe_precedence(gateway):
    def worker(name, annotations):
        return NS(metadata=NS(name=name, labels={"node-type": "GENERAL"}, annotations=annotations))

    gateway.core.list_node.return_value = NS(items=[
        worker("a", {"ts.io/bw-to-b": "1", "ts.io/bw-from-b": "NaN", "ts.io/bw-to-c": "42"}),
        worker("b", {"ts.io/bw-from-a": "32.5", "unrelated": "private"})])
    assert gateway.client.get(API + "/network", headers=VIEWER).json == {
        "nodes": ["a", "b"], "missing": 1, "links": [{"source": "a", "target": "b", "mibPerSecond": 32.5}]}


def test_cli_round_trip(gateway, monkeypatch, capsys):
    monkeypatch.setenv("TS_API_URL", "http://127.0.0.1:8080")

    def transport(method, url, headers, allow_redirects, timeout, **kwargs):
        assert not allow_redirects
        response = gateway.client.open(url, method=method, headers=headers, **kwargs)
        return NS(status_code=response.status_code, json=response.get_json)

    monkeypatch.setattr(cli.requests, "request", transport)
    assert cli.main(["update", "demo", "--priority", "CRITICAL"]) == 0
    assert json.loads(capsys.readouterr().out)["metadata"]["name"] == "demo"
    assert gateway.custom.patch_namespaced_custom_object.call_args.kwargs["body"]["spec"] == {"priority": "CRITICAL"}
