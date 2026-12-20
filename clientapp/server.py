"""Single-namespace TaskScheduler REST gateway. Run locally with python -m clientapp.server."""

from contextlib import contextmanager
import hmac
import os
import re
import stat
from pathlib import Path
import tempfile

from flask import Flask, abort, g, jsonify, request, send_file
from kubernetes import client, config
from kubernetes.client.exceptions import ApiException
from urllib3.exceptions import HTTPError
from werkzeug.exceptions import HTTPException
import yaml

from . import observations, validation
from .observations import pick


TIMEOUT = (3, 12)
MAX_ARTIFACT = 64 * 1024 * 1024
FILENAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")


def _artifact(root, workflow, pod, filename):
    """Walk a trusted read-only mirror with descriptor-relative, no-follow opens."""
    if not root or os.open not in os.supports_dir_fd:
        abort(404, "Artifact storage not configured on this server.")
    if not all(FILENAME.fullmatch(part) for part in (workflow, pod, filename)):
        abort(404)
    flags = os.O_RDONLY | os.O_NOFOLLOW
    try:
        with _open_directory(root, flags) as directory:
            with _open_directory(workflow, flags, directory) as wf:
                with _open_directory(pod, flags, wf) as task:
                    fd = os.open(filename, flags | os.O_NONBLOCK, dir_fd=task)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_ARTIFACT:
            os.close(fd)
            abort(404)
        return send_file(os.fdopen(fd, "rb"), download_name=filename, as_attachment=True,
                         mimetype="application/octet-stream", conditional=False)
    except OSError:
        abort(404)


@contextmanager
def _open_directory(name, flags, parent=None):
    fd = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _public(workflow):
    result = pick(workflow, "apiVersion kind spec status")
    result["metadata"] = pick(workflow["metadata"], "name namespace uid creationTimestamp deletionTimestamp")
    return result


def create_app(*, custom=None, core=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    namespace = os.environ.get("TS_NAMESPACE", "default")
    scheduler_ns = os.environ.get("TS_SCHEDULER_NAMESPACE", "ts-system")
    selector = os.environ.get("TS_SCHEDULER_SELECTOR", "app.kubernetes.io/name=ts-scheduler")
    artifacts = os.environ.get("TS_ARTIFACT_ROOT")
    inputs = os.environ.get("TS_INPUT_ROOT")
    operator = os.environ.get("TS_API_TOKEN", "")
    viewer = os.environ.get("TS_VIEWER_TOKEN", "")
    if (not re.fullmatch(r"[!-~]{24,}", operator) or viewer == operator or
            (viewer and not re.fullmatch(r"[!-~]{24,}", viewer))):
        raise RuntimeError("Set a unique TS_API_TOKEN (and optional TS_VIEWER_TOKEN), 24+ printable non-space ASCII characters.")
    if custom is None or core is None:
        if os.environ.get("KUBERNETES_SERVICE_HOST"):
            config.load_incluster_config()
        else:
            config.load_kube_config()
        custom, core = client.CustomObjectsApi(), client.CoreV1Api()
    crd = dict(group="ts.io", version="v1", namespace=namespace, _request_timeout=TIMEOUT)
    workflows = dict(crd, plural="workflows")

    @app.before_request
    def authorize():
        if not request.path.startswith("/api/"):
            return
        authorization = request.headers.get("Authorization", "").encode()
        if hmac.compare_digest(authorization, f"Bearer {operator}".encode()):
            g.role = "operator"
            if request.endpoint == "upload":
                request.max_content_length = MAX_ARTIFACT
        elif viewer and hmac.compare_digest(authorization, f"Bearer {viewer}".encode()):
            g.role = "viewer"
            if request.method not in ("GET", "HEAD") and request.endpoint != "validate":
                abort(403, "Operator access required.")
        else:
            abort(401, "A valid dashboard bearer token is required.")

    @app.after_request
    def protect(response):
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
        })
        if response.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        return response

    @app.errorhandler(HTTPException)
    def request_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(validation.Invalid)
    def invalid(error):
        return jsonify(error=str(error)), 422

    @app.errorhandler(HTTPError)
    @app.errorhandler(ApiException)
    def cluster_error(error):
        messages = {400: "Cluster rejected the request. A pod may not have started yet.",
                    403: "Service account lacks permission for this operation.",
                    404: "Cluster resource not found.",
                    409: "Resource already exists or changed. Refresh before retrying.",
                    422: "Cluster rejected this resource. Check the installed CRD version.",
                    429: "Cluster busy. Try again shortly.", 502: "Cluster API unavailable."}
        code = getattr(error, "status", None)
        code = code if code in messages else 502
        return jsonify(error=messages[code]), code

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/api/v1/session")
    def session():
        return {"role": g.role, "namespace": namespace, "priorities": validation.PRIORITIES,
                "classes": validation.CLASSES}

    def templates():
        items = custom.list_namespaced_custom_object(**crd, plural="tasktemplates")["items"]
        fields = "taskClass cpuRequest memoryRequest compatibleNodeTypes expectedOutputBytes checkpointable gangGroupId"
        return {obj["metadata"]["name"]: pick(obj["spec"], fields) for obj in items}

    @app.get("/api/v1/templates")
    def catalog():
        return {"templates": templates()}

    def document():
        if request.mimetype not in ("application/json", "application/yaml", "application/x-yaml", "text/yaml"):
            abort(415, "Send application/yaml or application/json.")
        return validation.parse(request.get_data())

    @app.post("/api/v1/validate")
    def validate():
        wf = validation.validate(document(), namespace, templates())
        return {"workflow": wf, "yaml": yaml.safe_dump(wf, sort_keys=False)}

    @app.post("/api/v1/workflows")
    def submit():
        wf = validation.validate(document(), namespace, templates())
        return _public(custom.create_namespaced_custom_object(**workflows, body=wf)), 201

    def all_workflows():
        items = custom.list_namespaced_custom_object(**workflows)["items"]
        return sorted(items, key=lambda wf: wf["metadata"].get("creationTimestamp", ""), reverse=True)

    @app.get("/api/v1/workflows")
    def listing():
        return {"items": [_public(wf) for wf in all_workflows()]}

    @app.get("/api/v1/history")
    def history():
        return observations.history(all_workflows())

    @app.get("/api/v1/network")
    def network():
        return observations.network(core.list_node(label_selector="node-type", _request_timeout=TIMEOUT).items)

    def current(name):
        validation.check_name(name)
        wf = custom.get_namespaced_custom_object(**workflows, name=name)
        if request.headers.get("X-Workflow-UID", wf["metadata"]["uid"]) != wf["metadata"]["uid"]:
            abort(412, "Workflow was replaced. Refresh before retrying.")
        return wf

    @app.get("/api/v1/workflows/<name>")
    def detail(name):
        return _public(current(name))

    @app.put("/api/v1/workflows/<name>/input")
    def upload(name):
        if not inputs:
            abort(404, "Input storage not configured.")
        if request.mimetype != "application/octet-stream" or not request.content_length:
            abort(400, "Send a nonempty binary file with a content length.")
        if request.content_length > MAX_ARTIFACT:
            abort(413)
        wf = current(name)
        if not wf["spec"].get("paused") or wf.get("status", {}).get("startedAt"):
            abort(409, "Input requires a paused workflow that has not started.")
        uid = wf["metadata"]["uid"]
        if not FILENAME.fullmatch(uid):
            abort(400)
        folder = Path(inputs) / uid
        folder.mkdir(exist_ok=True)
        if folder.is_symlink():
            abort(409)
        with tempfile.NamedTemporaryFile(dir=folder) as pending:
            while chunk := request.stream.read(1024 * 1024):
                pending.write(chunk)
            pending.flush()
            if pending.tell() != request.content_length:
                abort(400, "Incomplete upload.")
            os.chmod(pending.name, 0o644)
            try:
                os.link(pending.name, folder / "input.bin")
            except FileExistsError:
                abort(409, "Workflow input is immutable.")
        return {"bytes": request.content_length}, 201

    @app.patch("/api/v1/workflows/<name>")
    def update(name):
        changes = validation.validate_patch(document())
        wf = current(name)
        if wf.get("status", {}).get("state") in ("FINISHED", "FAILED"):
            abort(409, "Completed runs cannot be rescheduled. Submit a copy instead.")
        body = {"metadata": {"uid": wf["metadata"]["uid"]}, "spec": changes}
        return _public(custom.patch_namespaced_custom_object(**workflows, name=name, body=body))

    @app.delete("/api/v1/workflows/<name>")
    def cancel(name):
        wf = current(name)
        options = {"propagationPolicy": "Background", "preconditions": {"uid": wf["metadata"]["uid"]}}
        custom.delete_namespaced_custom_object(**workflows, name=name, body=options)
        return "", 202

    @app.get("/api/v1/workflows/<name>/decisions")
    def explain(name):
        wf = current(name)
        schedulers = core.list_namespaced_pod(namespace=scheduler_ns, label_selector=selector,
                                             _request_timeout=TIMEOUT).items
        records = []
        for pod in schedulers[:3]:
            if pod.status.phase == "Running":
                text = core.read_namespaced_pod_log(name=pod.metadata.name, namespace=scheduler_ns,
                                                    container="scheduler", tail_lines=2000,
                                                    limit_bytes=1048576, _request_timeout=TIMEOUT)
                records.extend(observations.decisions(text, wf))
        return {"items": records}

    @app.get("/api/v1/workflows/<name>/tasks/<task>/logs")
    @app.get("/api/v1/workflows/<name>/tasks/<task>/results")
    @app.get("/api/v1/workflows/<name>/tasks/<task>/artifacts/<filename>")
    def outputs(name, task, filename=None):
        if g.role != "operator":
            abort(403, "Operator access required for task outputs.")
        wf = current(name)
        status = next((t for t in wf.get("status", {}).get("tasks", []) if t["name"] == task), None)
        if not status or not status.get("podName"):
            abort(404, "No pod recorded for this task.")
        pod = validation.check_name(status["podName"], "podName")
        meta = core.read_namespaced_pod(name=pod, namespace=namespace, _request_timeout=TIMEOUT).metadata
        labels = meta.labels or {}
        if (labels.get("ts.io/managed-by") != "ts-controller" or labels.get("ts.io/workflow") != name
                or labels.get("ts.io/task-name") != task or not any(
                    ref.api_version == "ts.io/v1" and ref.kind == "Workflow" and ref.controller
                    and ref.uid == wf["metadata"]["uid"] and ref.name == name
                    for ref in meta.owner_references or [])):
            abort(404, "Task pod ownership could not be confirmed.")
        text = core.read_namespaced_pod_log(name=pod, namespace=namespace, container="worker",
                                           tail_lines=500, limit_bytes=262144, _request_timeout=TIMEOUT)
        if request.path.endswith("/logs") and not filename:
            return {"logs": observations.task_log(text)}
        report = observations.results(text)
        file = report.get("output", {}).get("generated_file_path")
        if isinstance(file, str) and FILENAME.fullmatch(file) and status.get("state") == "FINISHED":
            if filename == file:
                return _artifact(artifacts, name, pod, file)
            if artifacts and os.open in os.supports_dir_fd:
                report["artifact"] = file
        if filename:
            abort(404)
        return report

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8080, debug=False)
