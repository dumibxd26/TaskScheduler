# Architecture — Adaptive Workflow Scheduler

> **Status:** As-built, May 2026
> **Companion docs:** [ProblemSpecification.md](ProblemSpecification.md) (what & why), [ImplementationArchitecture.md](ImplementationArchitecture.md) (detailed component spec), [thesis/thesis.tex](thesis/thesis.tex) (defense write-up).
> **Audience:** Implementer, thesis reviewers, future maintainers.
> **Scope:** This document describes the **system as it exists today** — the components actually deployed, the wires actually carrying traffic, and the algorithms actually executing. Aspirational items that did not survive into the shipped system have been removed; for the design history see `ImplementationArchitecture.md`.

---

## Table of Contents

1. [Bird's-Eye Topology](#1-birds-eye-topology)
2. [Execution Modes](#2-execution-modes)
3. [Custom Resources](#3-custom-resources)
4. [Control Plane: Controller + Scheduler](#4-control-plane-controller--scheduler)
5. [Data Plane: Producer-Local Storage](#5-data-plane-producer-local-storage)
6. [Telemetry DaemonSets](#6-telemetry-daemonsets)
7. [Two-Tier Scheduling Algorithm](#7-two-tier-scheduling-algorithm)
8. [Profile Store and Learning](#8-profile-store-and-learning)
9. [Preemption and Defragmentation](#9-preemption-and-defragmentation)
10. [Persistence](#10-persistence)
11. [Multi-Arch Deployment](#11-multi-arch-deployment)
12. [Source Tree Map](#12-source-tree-map)

---

## 1. Bird's-Eye Topology

```
            ┌────────────────────────────────────────────────┐
            │  CLIENT  (kubectl apply -f workflow.yaml  |    │
            │           submit_workflows.py)                 │
            └─────────────────────┬──────────────────────────┘
                                  │ k8s API
                                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         KUBERNETES API SERVER                       │
│   CRDs: Workflow, TaskTemplate                                      │
└──────────┬─────────────────────────────────────────┬────────────────┘
           │                                         │
           │ watches Workflow CRs                    │ watches Pods with
           │ creates Pods (schedulerName=            │ schedulerName=
           │   ts-scheduler)                         │   ts-scheduler
           ▼                                         ▼
┌────────────────────────┐                 ┌────────────────────────┐
│  TS-CONTROLLER         │                 │  TS-SCHEDULER          │
│  Deployment, 1 replica │                 │  Deployment, 1 replica │
│  - DAG expansion       │                 │  - QueueManager        │
│  - readiness gating    │                 │  - ReadinessResolver   │
│  - env-var injection   │                 │  - DAGMetrics (rank_u) │
│    (Channel A)         │                 │  - Policy (adaptive |  │
│  - workflow lifecycle  │                 │     legacy)            │
│                        │                 │  - ProfileStore        │
│                        │                 │  - DataPlacement       │
│                        │                 │  - Preemption + Defrag │
│                        │                 │  - Thermal + Bandwidth │
│                        │                 │    collectors          │
└────────────────────────┘                 │  - K8sBinder           │
                                           │    (pods/binding)      │
                                           └────────────────────────┘
                                                     │
                                                     ▼
            ┌─────────────────────────────────────────────────────────┐
            │              KUBERNETES NODES (workers)                 │
            │                                                         │
            │  Per-node DaemonSets:                                   │
            │    • ts-fileserver  (HTTP /var/lib/ts-data on :8081)    │
            │    • ts-bw-probe    (cross-node download timings)       │
            │    • ts-thermal     (cpu temp → Node annotations)       │
            │                                                         │
            │  Task pods:                                             │
            │    • hostPath /var/lib/ts-data/<wfid>/<task>/  (write)  │
            │    • initContainer wgets parent outputs from peer       │
            │      fileservers (Channel B) when not co-located        │
            │    • emits __TS_OUTPUT__=<json> on stdout (Channel A)   │
            └─────────────────────────────────────────────────────────┘
```

---

## 2. Execution Modes

The codebase supports two parallel runtimes that share the same `models/` and `services/` core. Only the I/O layer differs (function calls vs. k8s API).

| Mode | Driver | Cluster | Purpose |
|---|---|---|---|
| **Simulation** | [run_simulation.py](run_simulation.py), [test_simulation.py](test_simulation.py), [main.py](main.py) | In-process `ClusterScenario` with synthetic nodes. Tasks are `time.sleep` + scripted observations. | Fast iteration, ablation studies, deterministic seeded experiments. |
| **Real K8s** | [cmds/scheduler/main.py](cmds/scheduler/main.py), [cmds/controller/main.py](cmds/controller/main.py), [submit_workflows.py](submit_workflows.py) | `kind` (single-host, 4 labelled workers) or two-host `k3s` (Mac mini M2 arm64 master + Ryzen laptop amd64 workers). | Wall-clock validation; defense demo. |

Cluster topologies for sim mode live under [clusters/](clusters/) (`small_cluster.yaml`, `big_cluster.yaml`).

---

## 3. Custom Resources

Two CRDs defined under [crds/](crds/):

### 3.1 `TaskTemplate` ([crds/tasktemplate-crd.yaml](crds/tasktemplate-crd.yaml))

Cluster-wide registry of *what* a task is: image, resource requests, expected runtime, expected output bytes per declared field, gang group, checkpointability. A `TaskTemplate` is **shared across all Workflows** that reference it; the scheduler keys its `ProfileStore` on `(task_template_id, node_id)`, so learning accumulates across workflow instances.

Concrete examples ship in [examples/tasktemplates.yaml](examples/tasktemplates.yaml).

### 3.2 `Workflow` ([crds/workflow-crd.yaml](crds/workflow-crd.yaml))

A DAG instance: a list of `tasks` (each referencing a `TaskTemplate` plus instance-level parameters) and a list of `edges` (`EXECUTION` or `DATA`; `DATA` edges carry a `dataFieldNames` list).

Examples: [examples/linear-3task.yaml](examples/linear-3task.yaml), [examples/fanout-1to8.yaml](examples/fanout-1to8.yaml).

The `status` subresource holds per-task state and the final `__TS_OUTPUT__` payload of each task (so children can be admitted with the right env vars).

---

## 4. Control Plane: Controller + Scheduler

Split into two Deployments so each can be restarted, profiled, and scaled independently.

### 4.1 `ts-controller` ([cmds/controller/main.py](cmds/controller/main.py), image [images/control-plane/](images/control-plane/))

Watches the `Workflow` CRD. For each Workflow:

1. **DAG expansion** — once admitted, builds the in-memory `WorkflowInstance` from the spec.
2. **Readiness gating** — at each tick, asks `ReadinessResolver` ([services/workflow_manager.py](services/workflow_manager.py)) which tasks have all parents `FINISHED` (gang groups are admitted atomically).
3. **Pod materialisation** — creates the Pod with `spec.schedulerName: ts-scheduler` so the default kube-scheduler does *not* bind it. Mounts the per-node hostPath (Channel C) and writes the parent-output env vars (Channel A) gathered from the parent Pods' `__TS_OUTPUT__` lines.
4. **Output collection** — when a Pod completes, parses `__TS_OUTPUT__=<json>` from its logs and persists it to `Workflow.status` so children can be wired up.
5. **Lifecycle** — moves Workflows through `PENDING → RUNNING → FINISHED/FAILED` and emits k8s Events for each transition.

### 4.2 `ts-scheduler` ([cmds/scheduler/main.py](cmds/scheduler/main.py), image built by [Dockerfile.scheduler](Dockerfile.scheduler))

A bespoke scheduler that handles **only** Pods with `schedulerName: ts-scheduler`. On each tick it:

1. Polls cluster state via [services/k8s_cluster.py](services/k8s_cluster.py): node allocatable, current running pods, plus Node annotations `ts.io/bw-to-<peer>` (MB/s) and `ts.io/cpu-temp-c`.
2. Pulls pending pods into `QueueManager` ([services/queue_manager.py](services/queue_manager.py)).
3. Asks `Policy.decide(state)` ([services/policy.py](services/policy.py)) for an `ActionSet` of `place`, `preempt`, `hold`.
4. Executes each `place` via the k8s `pods/binding` subresource (the binder lives inline in `k8s_scheduler.py`).
5. Updates the `ProfileStore` from completions observed by `ExecutionObserver` ([services/observer.py](services/observer.py)).

Policy is pluggable via env var `TS_POLICY ∈ {adaptive, legacy}`; default in the deployed scheduler is `adaptive`. The legacy policy preserves the original eight-factor scorer for ablation comparisons.

---

## 5. Data Plane: Producer-Local Storage

The data plane uses **three channels** with distinct cost models. The scheduler accounts for all three in its expected-completion-time (ECT) calculation.

| Channel | Payload | Transport | Cost in ECT |
|---|---|---|---|
| **A** | KB-scale JSON metadata | Pod stdout → controller parses `__TS_OUTPUT__=…` → injected as env vars (`TS_PARENT_<NAME>_<FIELD>`) | 0 |
| **B** | MB-to-GB output files | Producer's local `/var/lib/ts-data` → `ts-fileserver` HTTP `:8081` → consumer's `initContainer` `wget` → consumer-local volume | `bytes / bw_matrix[(n_p, n_c)]` |
| **C** | Any size | Same-node `hostPath` read-only mount; no network | 0 |

### 5.1 Channel A (control)

Each task ends with `print("__TS_OUTPUT__=" + json.dumps(out))`. The controller reads the Pod log, stores the dict in `Workflow.status`, and when materialising a child Pod writes one env var per declared field: `TS_PARENT_<PARENT_NAME>_<FIELD_NAME>`. Plus `TS_PARENT_<PARENT_NAME>_FILESERVER_URL` so the child knows which peer fileserver to fetch from.

### 5.2 Channel B (bulk)

When the scheduler binds a child task to node `n_c` and a `DATA` edge originates from a parent that ran on `n_p ≠ n_c`, the controller appends an `initContainer` to the child Pod that does `wget http://<n_p ip>:8081/<wfid>/<parent_task>/<field>.bin -O /data/inputs/<field>.bin`. The main container then reads `/data/inputs/<field>.bin` from its own pod-local volume.

The `ts-fileserver` DaemonSet ([k8s/fileserver-daemonset.yaml](k8s/fileserver-daemonset.yaml), image [images/fileserver/](images/fileserver/)) exposes `/var/lib/ts-data` over HTTP via nginx on host port `8081` on every node.

### 5.3 Channel C (co-location)

When `n_p == n_c`, no `initContainer` is emitted. The same `/var/lib/ts-data/<wfid>/<parent_task>/` directory is mounted read-only at `/data/inputs/`. This emerges naturally from the scoring function because Channel B's transfer term is zero only on co-location.

---

## 6. Telemetry DaemonSets

All three telemetry sources publish into **Node annotations** rather than a metrics endpoint. The scheduler reads node annotations on every poll, so there is no extra dependency on Prometheus / metrics-server in the critical path.

### 6.1 `ts-bw-probe` ([k8s/bw-probe-daemonset.yaml](k8s/bw-probe-daemonset.yaml), image [images/bw-probe/](images/bw-probe/))

Every 10 minutes, each probe pod downloads a fixed-size blob from every peer's `ts-fileserver` and computes throughput. Writes one annotation per peer on the local Node: `ts.io/bw-to-<peer_node>=<MB/s>`. The scheduler's bandwidth matrix is the union of those annotations.

Real-traffic refinement: every `initContainer` transfer also reports its observed bytes/seconds back to the scheduler via `ExecutionObserver`, so the matrix is continuously corrected by production traffic.

### 6.2 `ts-thermal` ([k8s/thermal-daemonset.yaml](k8s/thermal-daemonset.yaml), image [images/thermal/](images/thermal/))

Every 30 seconds, each probe reads the host's CPU package temperature (Linux: `/sys/class/thermal`; macOS workers: `powermetrics`) and writes annotation `ts.io/cpu-temp-c=<°C>` on the local Node. The scheduler converts the value into a *thermal headroom* term against `Node.thermal_throttle_temp_c` (set per cooling class).

**Note on a historical bug:** the annotation key used by `ts-thermal` and the key read by the scheduler were briefly out of sync (`ts.io/cpu-temp-c` vs. `ts.io/cpu_temp_c`). The mismatch is fixed; the canonical key everywhere is `ts.io/cpu-temp-c`.

### 6.3 `ts-fileserver`

Doubles as the data plane (Channel B above) and as the bandwidth probe's target. See §5.2.

---

## 7. Two-Tier Scheduling Algorithm

The adaptive policy ([services/policy.py](services/policy.py), `AdaptivePolicy`) decides **(a) which task to consider next** and **(b) which node to place it on**, in two independent tiers.

### 7.1 Outer tier — workflow order

Workflows in the admission queue are ordered by the lexicographic tuple

$$ (-\text{effective\_priority}, \; v_{\text{runtime}}, \; \text{arrival\_time}) $$

— priority desc (so a `CRITICAL` workflow always beats a `BEST_EFFORT` one), then **CFS-style vruntime** asc (so workflows that have already consumed CPU yield to those that haven't), then arrival asc as a tie-breaker. `vruntime` is updated by `QueueManager.update_vruntime` ([services/queue_manager.py](services/queue_manager.py)) as

$$ v_{\text{runtime}} \mathrel{+}= \Delta t \cdot \frac{\text{cpu\_used}}{\text{cluster\_total\_cpu}} . $$

### 7.2 Inner tier — task order within a workflow

Within the chosen workflow, ready tasks are ordered by **upward rank descending** (HEFT-style). Upward rank is computed by [services/dag_metrics.py](services/dag_metrics.py) from each `TaskTemplate`'s expected runtime and expected output bytes plus the current bandwidth matrix.

### 7.3 Placement scoring (per candidate task × node)

For each feasible `(task, node)` pair the policy computes

$$ \text{score}(t, n) = -\text{ECT}(t, n) \; - \; \lambda_\text{fail} \cdot \text{failure\_penalty}(t, n) \; - \; \lambda_\text{therm} \cdot \text{thermal\_penalty}(n) \; + \; \lambda_\text{ucb} \cdot \text{UCB1}(t, n) $$

where

- $\text{ECT}(t, n) = \text{ready}_t + \text{startup}_n + \text{transfer}(t, n) + \widehat{\text{runtime}}(t, n)$, computed by [services/ect.py](services/ect.py).
- `transfer(t, n)` sums `parent_output_bytes / bw_matrix[(n_p, n)]` over each `DATA` parent ran on `n_p`.
- $\widehat{\text{runtime}}$ is the `ProfileStore`'s median runtime for `(task_template_id, n)`.
- `UCB1` adds an exploration bonus for `(template, node)` pairs with few observations.
- `failure_penalty` decays exponentially with a 14h half-life.
- `thermal_penalty` is bucket-wise non-zero only when the node's current temp eats into its headroom against `thermal_throttle_temp_c`.

The legacy eight-factor policy ([services/scheduler.py](services/scheduler.py)) is preserved alongside for ablation runs.

### 7.4 Gang scheduling

`TaskTemplate.gang_group_id` ties N tasks into an all-or-nothing admission unit. `ReadinessResolver` only marks a gang member ready when (a) all its DAG parents are finished, **and** (b) the policy can find feasible nodes for every member of the group in the same tick. Otherwise the whole group stays held.

---

## 8. Profile Store and Learning

[models/profile_store.py](models/profile_store.py), [models/profile.py](models/profile.py).

- **Key:** `(task_template_id, node_id)`. Profiles accumulate **across workflow instances** because `TaskTemplate` is cluster-wide.
- **Window:** rolling 20 observations per key.
- **Statistics:** median runtime (the point estimate used by ECT), exponential moving average, standard deviation, and a UCB-1 bonus driven by per-key visit count.
- **Drift flag:** raised when recent observations diverge from the EMA by > σ.
- **Failure counter:** per-key, decays with a 14h half-life so a one-off OOM does not blacklist a node forever.
- **Persistence:** written to a ConfigMap (`ts-profiles`) every 60s and on graceful shutdown; loaded at startup. Fallback artifact for sim mode is [profiles_learned.json](profiles_learned.json).

---

## 9. Preemption and Defragmentation

Both run as **planners** consulted by the policy at decide-time; neither directly mutates pods.

- **PreemptionPlanner** ([services/preemption.py](services/preemption.py)) — when a high-priority task cannot be placed, asks which currently-running lower-priority tasks would yield enough capacity. Returns `PreemptAction`s tagged with `kill_restart` or, when the victim's `TaskTemplate.checkpointable=true`, `checkpoint`.
- **DefragPlanner** ([services/defrag.py](services/defrag.py)) — periodically scans for fragmented states (e.g., 4 idle cores spread across 4 nodes when a 4-core task is queued) and proposes migration candidates among preempt-safe tasks.

Both are no-ops under `TS_POLICY=legacy`.

---

## 10. Persistence

| What | Where | How |
|---|---|---|
| Workflow state | `Workflow.status` subresource | Updated by `ts-controller`; survives controller restart. |
| Task outputs (Channel A) | `Workflow.status.tasks[*].output` | Same. |
| Learned profiles | ConfigMap `ts-profiles` | Periodic snapshot from `ts-scheduler`. See [/memories/repo/k8s_scheduler_persistence.md](k8s_scheduler_persistence.md). |
| Bulk outputs (Channel B/C) | `/var/lib/ts-data/<wfid>/` on each Node | Reaped by `ts-controller` when the Workflow leaves `RUNNING`. |
| Topology overrides | [clusters/*.yaml](clusters/) (sim mode only) | Loaded by `run_simulation.py`. |

---

## 11. Multi-Arch Deployment

All scheduler-side and DaemonSet images are built `linux/amd64,linux/arm64` (via buildx) and pushed to a LAN registry. Validation environments:

- **`kind` single-host:** 4 workers labelled `cooling-class=passive|standard|high|extreme` for thermal-policy tests. Cluster spun up by [scripts/k3s-server.sh](scripts/k3s-server.sh) is not used here; kind uses its own config.
- **Two-host `k3s`:** Mac mini M2 (arm64) as server, Ryzen laptop (amd64) as agent. Bootstrap scripts in [scripts/](scripts/) (`k3s-server.sh`, `k3s-agent.sh`, `verify-cluster.sh`, `fix-agents.sh`). Environment in [cluster.env](cluster.env).

Manifest entry points:

- [manifests/install.yaml](manifests/install.yaml) — single-file install (CRDs + RBAC + Deployments + DaemonSets).
- [manifests/kustomization.yaml](manifests/kustomization.yaml) — modular install via `kubectl apply -k`.
- [charts/ts-scheduler/](charts/ts-scheduler/) — Helm chart (work in progress; currently only namespace + values).

---

## 12. Source Tree Map

```
crds/                       Workflow + TaskTemplate CRDs
cmds/controller/main.py     ts-controller entrypoint
cmds/scheduler/main.py      ts-scheduler entrypoint
images/control-plane/       controller image
images/fileserver/          nginx-based per-node HTTP server (Channel B target)
images/bw-probe/            cross-node bandwidth tester DaemonSet image
images/thermal/             per-node CPU-temp annotator
k8s/                        DaemonSets + RBAC + scheduler/controller Deployments
manifests/                  install.yaml, kustomization.yaml
charts/ts-scheduler/        Helm chart (WIP)
clusters/                   sim-mode topology presets
examples/                   sample Workflow + TaskTemplate CRs

models/
  enums.py                  NodeType, TaskClass, PriorityClass, CoolingClass, …
  cluster.py                Node, RunningTask, ClusterScenario, bandwidth_matrix
  workload.py               TaskTemplate, TaskInstance, WorkflowInstance, edges
  profile.py                Observation, NodeMetrics, TaskProfile
  profile_store.py          ProfileStore (rolling window, EMA, UCB, decay, persist)

services/
  queue_manager.py          admission heap, aging, vruntime accounting
  workflow_manager.py       ReadinessResolver (DAG → READY, gang readiness)
  dag_metrics.py            upward-rank / critical path
  ect.py                    Expected-completion-time per (task, node)
  policy.py                 Policy ABC + AdaptivePolicy + Legacy + Fcfs/Heft
  scheduler.py              LegacyEightFactorPolicy (pre-refactor scorer kept)
  data_placement.py         (wfid, task, field) → producing node + replicas
  data_manager.py           DataExchangeManager (sim) + ProducerLocal (k8s)
  bandwidth.py              BandwidthCollector (reads ts.io/bw-to-* annotations)
  thermal.py                ThermalCollector (reads ts.io/cpu-temp-c annotation)
  k8s_cluster.py            poll_cluster_state (allocatable + annotations)
  observer.py               ExecutionObserver (records completions → profiles)
  preemption.py             PreemptionPlanner
  defrag.py                 DefragPlanner

engine.py                   SchedulerEngine.run_tick (sim + shared loop)
k8s_scheduler.py            real-cluster scheduler loop, binder, watcher
k8s_main.py                 standalone manual driver (one workflow, pinned)
main.py / run_simulation.py simulation entry points
test_simulation.py          pytest suite
submit_workflows.py         client CLI: POST N Workflow CRs
server.py                   optional HTTP submission API

tasks/                      sample task images (cpu / mem / io)
workflows/                  example workflow JSON (sim mode)
thesis/                     LaTeX source + presentation
results/                    captured run logs
```

---

## Appendix — What changed since the original draft

For readers comparing this document to the May 2026 draft of `ImplementationArchitecture.md`:

- The aspirational `★`/`✗` items in that document are now implemented under [services/](services/), [crds/](crds/), [images/](images/), and [k8s/](k8s/).
- The `kind`-shared-NAS data-plane model was removed; Channel B with per-node `hostPath` + `ts-fileserver` is the only path.
- The `ts-controller` was split out of the scheduler into its own Deployment ([cmds/controller/main.py](cmds/controller/main.py)).
- Telemetry moved from a metrics endpoint to **Node annotations**, removing the Prometheus dependency from the scheduler's hot path.
- Two CRDs (`Workflow`, `TaskTemplate`) replaced the original single-CRD prototype, so learned profiles accumulate across workflow instances of the same template.
- The thermal annotation key mismatch between `ts-thermal` and the scheduler was fixed; canonical key is `ts.io/cpu-temp-c`.
- Multi-arch images and two-host `k3s` validation (arm64 master + amd64 worker) were added.
