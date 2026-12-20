# Workflow console

An authenticated Flask REST gateway for the `ts.io/v1` CRDs, a same-origin browser dashboard (native JS modules/SVG, no build step or CDN), and a Python CLI. Kubernetes is the system of record. The server is fixed to one workload namespace; clients never supply a kubeconfig, pod name, image, arbitrary patch, or cluster endpoint.

## Run from the repository root

Use Python 3.12, the current CRDs, controller, scheduler, and **administrator-installed** `TaskTemplate` resources (the sample pipeline uses `task-io`, `task-mem`, `task-cpu` from `examples\tasktemplates.yaml`). Use a dedicated, least-privilege kubeconfig locally. In a Kubernetes pod the server uses the mounted service account, not a local fallback.

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\clientapp\requirements.txt
$env:TS_NAMESPACE = 'default'
$env:TS_API_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:TS_API_TOKEN | Set-Clipboard
.\.venv\Scripts\python.exe -m clientapp.server
```

Open <http://127.0.0.1:8080>, paste the **dashboard** token, then clear the clipboard. This local development server only listens on loopback. The browser retains the token in memory until reload/disconnect. Don't use Kubernetes credentials as dashboard tokens. Use the container or `waitress-serve --listen=127.0.0.1:8080 --max-request-body-size=262144 --call clientapp.server:create_app` for a non-development server.

**Composer:** choose installed templates, add tasks, select the downstream node, and connect a parent. `DATA` accepts comma-separated output field names; `EXECUTION` only enforces order. Click an edge entry in the inspector to remove it. Alternatively upload/paste YAML or JSON, then **Validate & load → graph**. **Graph → YAML** validates and serializes the graph. Submit always revalidates and creates a new Workflow (no overwrite). Copy an existing run to edit and resubmit under another name.

**Workflows:** status, task progress, graph and placement refresh every five seconds while visible. Pause stops new work, not already running pods. Priority changes affect pending work after reconciliation, not existing bindings. Weight and deadline interpretation depends on scheduler policy. Inspect decisions, task logs and results on demand. Cancel requests deletion of the Workflow, its retained history and owned pods, **not** external files. Network and history also refresh every five seconds.

## Deployment contract

```powershell
docker build -f .\clientapp\Dockerfile -t ts-client:latest .
```

The non-root image serves UI and API on port `8080` via Waitress. `GET /healthz` is a process check only. For the repository Helm chart, load/publish the image as appropriate, provision the Secret `ts-client-auth` in the release namespace via your secret manager (keys below), and set `client.enabled=true` and `client.existingSecret=ts-client-auth`. Override `client.image` as needed. Keep `ts-client` private; for example:

```powershell
kubectl -n ts-system port-forward svc/ts-client 8080:8080
```

| Server setting | Meaning |
| --- | --- |
| `TS_API_TOKEN` | Required operator token; reads and controls **all** workflows in this namespace. |
| `TS_VIEWER_TOKEN` | Optional, distinct read-only token; allows validation but not mutations, task logs, results or file downloads. |
| `TS_NAMESPACE` | Workload namespace, default `default`. |
| `TS_SCHEDULER_NAMESPACE` | Scheduler pod namespace, default `ts-system`. |
| `TS_SCHEDULER_SELECTOR` | Scheduler labels, default `app.kubernetes.io/name=ts-scheduler`; container `scheduler`. |
| `TS_ARTIFACT_ROOT` | Optional trusted, read-only Linux output mirror, **disabled by default**; see below. |

Tokens must be unique, at least 24 printable non-space ASCII characters, and randomly generated. Rotate by changing the secret and restarting the deployment. Never put them in URLs, manifests, images or shell arguments. Use TLS for non-loopback access; don't expose the service publicly. These are shared roles, not per-user identity or tenant isolation. Only allow templates and logs appropriate for everyone holding the corresponding tenant token.

Required Kubernetes RBAC:

* Workload Role: `ts.io/workflows` get, list, create, patch, delete; `ts.io/tasktemplates` list; core `pods` get and `pods/log` get.
* Scheduler Role: core `pods` list and `pods/log` get.
* ClusterRole: core `nodes` list for network monitoring. Without this grant, that endpoint returns a permission error.

No Kubernetes Secrets, pod exec, ConfigMaps, task-template writes, node writes, or Workflow status permissions are needed. TaskTemplate creation is intentionally admin-only: templates determine the code and environment executed by worker pods.

## CLI

Set `TS_API_TOKEN` in the client shell to the desired dashboard credential (operator or viewer). `TS_API_URL` defaults to `http://127.0.0.1:8080`; HTTP is allowed only on loopback, otherwise use HTTPS. The CLI needs only `requests` and `PyYAML`; it never loads Kubernetes credentials.

```powershell
function ts { .\.venv\Scripts\python.exe -m clientapp.cli @args }
ts templates
ts validate .\examples\linear-3task.yaml
ts list
ts network
ts history
```

The following commands **create, change or delete live resources** when connected to a cluster:

```powershell
ts submit .\examples\linear-3task.yaml
ts update linear-pipeline-1 --priority CRITICAL --weight 3 --deadline-seconds 120
ts pause linear-pipeline-1
ts resume linear-pipeline-1
ts watch linear-pipeline-1
ts get linear-pipeline-1
ts decisions linear-pipeline-1
ts results linear-pipeline-1 ingest
ts logs linear-pipeline-1 ingest
ts cancel linear-pipeline-1 --yes
```

## HTTP API

Prefix `/api/v1`; send `Authorization: Bearer <dashboard-token>` on **every** API request. Responses are JSON except file downloads and the empty `202` deletion response. Write bodies are `application/json` or `application/yaml`, single document up to 256 KiB. To avoid operating on a replacement Workflow of the same name, supply `X-Workflow-UID: <metadata.uid>` on individual workflow routes; mismatches return `412`. The UI and CLI use this for lifecycle operations.

| Method and path | Response / behavior |
| --- | --- |
| `GET /session` | Role, namespace, allowed priority and workflow classes. |
| `GET /templates` | `templates` keyed by name with class, requests, compatibility and output hints, not commands, args or environment. |
| `POST /validate` | Read-only catalog and local schema/DAG checks; returns `workflow` and normalized `yaml`. Not an admission dry-run or a schedulability guarantee. |
| `GET /workflows`, `GET /workflows/{name}` | `items` newest first, or one CR with status and selected metadata. |
| `POST /workflows` | Validated `ts.io/v1` Workflow; `201` on creation. |
| `PATCH /workflows/{name}` | Flat object such as `{"priority":"CRITICAL","paused":false,"weight":3,"deadlineSeconds":120}`. Only supplied keys under `spec` are merged. |
| `DELETE /workflows/{name}` | UID-preconditioned background deletion, `202` accepted. |
| `GET /workflows/{name}/decisions` | `items`: matching `[PREDICT] 'pod' {...} at=...` and `[FWPS] {...}` entries with explanations and raw structured detail; up to 100 per scheduler from each recent 2,000-line/1 MiB tail. |
| `GET /workflows/{name}/tasks/{task}/logs` | Operator-only `logs` string, last 500 lines / 256 KiB of the owned `worker` pod. |
| `GET /workflows/{name}/tasks/{task}/results` | Operator-only `output`, `metrics`, `transfer` when corresponding `__TS_*__=` JSON markers exist in that tail. |
| `GET /workflows/{name}/tasks/{task}/artifacts/{file}` | Operator-only optional attachment, restricted as below. |
| `GET /network` | Worker names, directed `links` in MiB/s, missing pair count. Receiver `ts.io/bw-from-*` overrides `ts.io/bw-to-*`. Last published values, not continuous traffic or freshness measurements. |
| `GET /history` | All retained runs: state/priority counts, task placements, retries, median and nearest-rank p95 submission-to-terminal seconds, deadlines met among timed terminal runs with deadlines. |

The accepted Workflow subset uses just `metadata.name` and optional matching `namespace`, 1–256 tasks, lowercase DNS-label names, installed templates, acyclic unique edges, and lowercase output identifiers. No aliases, duplicate keys, extra fields or multiple documents. Supports `workflowClass`, `preemptable`, `priority`, `paused`, `weight` (1–100), `deadlineSeconds` (positive from submission), and `retryLimit` (0–10, at creation). Validation errors return `422` and an `error` message. `401` indicates a missing or invalid token; `403` indicates role or service account denial. Cluster error bodies are not returned.

**Retention and files:** this console reads existing CRs and current pod logs, not a durable audit or object store. Rotation, pod replacement and deletion can remove evidence. Download result JSON before cleanup. Log/marker filtering for common credential labels is best effort; **never log secrets** in trusted tasks. For binary downloads mount a trusted read-only output mirror at `TS_ARTIFACT_ROOT` (`client.artifactClaim`), with layout `<workflow>/<pod>/<filename>`. Only a completed task's `generated_file_path` basename is served from its verified pod directory (regular files up to 64 MiB, no symlinks or hard links). There is no automatic output mirror.

**Optional binary input:** configure `client.inputClaim` and `controller.inputClaim`
as existing claims in their respective namespaces backed by the same trusted
RWX directory. The client writes as UID 10001 (`TS_INPUT_ROOT`); worker Pods
mount only their own Workflow UID subdirectory, read-only. An administrator
must supply a template with `env.TS_REQUIRES_INPUT: "true"` whose program
reads `TS_INPUT_FILE`. The browser submits paused, uploads, then resumes unless
start-paused was selected. Alternatively submit paused and run `ts upload NAME FILE`
then `ts resume NAME`. The operator API accepts a single immutable file via
`PUT /api/v1/workflows/NAME/input` (octet-stream, 1 byte to 64 MiB, before
execution). Configure equivalent server/proxy body limits and provision
storage quotas and cleanup separately. Workflow deletion does not delete files.

## Isolated checks

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest -q .\tests\test_clientapp.py
```

Tests inject fake Kubernetes clients, including for submission and deletion. They require no cluster.
