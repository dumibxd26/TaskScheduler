# Node2 Mac mini M2 — execution record

Branch: **Node2Experimenting**. Date: **2026-11-08** (timestamps below are UTC).

Source commit before this work: 4be0c79fb56abac341b33550b6f3e3e25331f11b. Baselines were not overwritten.

## Computer and runtime specifications

| Property | Original i5 computer (retained docs) | Node2 (measured) |
|---|---|---|
| CPU | Intel Core i5-8300H, x86-64 | Apple M2, native arm64 |
| Cores / execution threads | 4 cores / 8 threads | 8 cores / 8 threads (4 performance + 4 efficiency) |
| Clock | 2.3 GHz base / up to 4.0 GHz turbo | Not measured; system_profiler does not expose a comparable clock |
| RAM | 12 GiB DDR4, 2133 MT/s | 8 GB unified memory; shared with GPU and OS |
| Storage | Samsung 970 EVO Plus 500 GB + 1 TB HDD | APPLE SSD AP0256Z, 251 GB reported / 228 GiB filesystem |
| OS | Windows 11 Pro + WSL2 | macOS 26.4.1, build 25E253 |
| Local Python | Documented tested 3.12; actual run version not retained | 3.12.16 |
| Kind / kubectl | Exact original versions not retained | Kind 0.31.0 / kubectl 1.36.1, darwin/arm64 |
| Docker | 29.x; original global memory/CPU allocation not retained | 29.9.2, 8 vCPUs, native aarch64 |
| Docker VM memory | Unknown (do not assume 12 GiB) | 7144 MiB configured; 6.743 GiB Linux-visible |
| Linux / cgroups | Exact WSL2 kernel not retained | 7.0.14-linuxkit / cgroup v2 / overlayfs |
| Power | Not retained | AC-powered desktop, low-power mode off |

## Completed scope

- All 13 retained local suites completed: **165,600 matrix records**, plus five supplementary study reports.
- All 162 live Kubernetes trials completed: 3 profiles × 2 batches × 9 policies × 3 repetitions; 54 trials per profile.
- Fresh three-sample-per-template/per-worker calibration and the calibrated digital-twin predictions completed for every profile.
- All three individual integrity checks and the combined integrity gate passed. No failed live trials were replaced or selected by speed.
- Baseline test suite: 213 passed. Final suite after added regression tests: 218 passed. Counts come from retained test logs, not estimated coverage.
- Everything ran sequentially. No local benchmark overlapped a live trial. Images were built natively for ARM64.

## Local suite ledger

Total measured local command duration: **1086.80 s (18.11 min)**.

| Suite | M2 seconds | Exit | Records |
|---|---|---|---|
| closed-exploratory-s0-19 | 58.65 | 0 | 18300 |
| workload-exploratory-s0-19 | 66.15 | 0 | 4800 |
| closed-confirmatory-s200-249 | 120.50 | 0 | 37500 |
| workload-confirmatory-s200-249 | 154.83 | 0 | 10000 |
| closed-holdout-s400-449 | 119.23 | 0 | 37500 |
| workload-holdout-s400-449 | 153.30 | 0 | 10000 |
| closed-holdout2-s600-649 | 120.08 | 0 | 37500 |
| workload-holdout2-s600-649 | 153.34 | 0 | 10000 |
| mechanism-studies | 66.95 | 0 | study JSON |
| legacy-weight-search | 25.16 | 0 | study JSON |
| legacy-factor-ablation | 12.01 | 0 | study JSON |
| legacy-factor-stress | 0.05 | 0 | study JSON |
| contextual-policy-search | 36.55 | 0 | study JSON |

The eight matrices use the original five clusters, 15 DAG workflows/four arrival workloads, policies and scenario YAML. Exploratory seeds 0–19 use uncertainty floor 0; confirmatory 200–249, holdout 400–449, and holdout2 600–649 use floor 0.1. The supplementary searches preserve 256 weight candidates/25 finalists, 64 contextual candidates, and a 60 s contextual thermal step.

## Kubernetes execution ledger

| Profile | Command start UTC | Command finish UTC | perf_counter seconds | UTC elapsed seconds | Trials | Integrity |
|---|---|---|---|---|---|---|
| balanced | 2026-11-08T13:08:01.743005+00:00 | 2026-11-08T15:48:35.395007+00:00 | 5219.90 | 9633.65 | 54 | passed |
| homogeneous | 2026-11-08T15:49:59.561092+00:00 | 2026-11-08T17:00:24.985233+00:00 | 4225.49 | 4225.42 | 54 | passed |
| edge | 2026-11-08T17:02:11.752711+00:00 | 2026-11-08T18:26:26.925735+00:00 | 5055.15 | 5055.17 | 54 | passed |

Sum of measured live-harness durations: **4.03 h**. These include calibration, bandwidth setup, scheduler restarts and cleanup; they are not the sum of workload makespans.

### Clock / sleep caveat

The ledger field wall_seconds is measured with Python perf_counter, not by subtracting UTC timestamps. They differ for image building, balanced cluster creation and the beginning of the balanced harness. macOS power logs confirm idle sleep/dark-wake before full wake at 14:26:09 UTC. The balanced result document starts at 14:27:00 UTC; its warm-up starts 14:27:32 UTC, after that full wake. The retained power log shows no further sleep during the three measured calibration/trial matrices. Therefore report both clocks; do not interpret the whole session's calendar span as CPU execution time or use it as an i5 speedup.

## Reproduction and artifact map

Use the portable runner with the Node2 interpreter and a new isolated output directory. The stages are inventory, tests, local, kubernetes, analysis and finalize; the comparison generator takes --baseline and --current. Actual executable/argument vectors, UTC times, perf_counter durations, exits and logs are retained in [commands.json](commands.json).

- [hardware.json](hardware.json): sanitized host/software/dependency inventory and source SHA-256 hashes.
- [environment-kubernetes.json](environment-kubernetes.json): exact source/environment at live execution, including the harness fix.
- [images.json](images.json): loaded container image IDs and architectures.
- [node2-source-sha256.json](node2-source-sha256.json): the new runner, comparator and harness regression source checksums.
- [sim](sim): raw JSONL/CSV records and summaries for every phase.
- [kind-validation/summary.md](kind-validation/summary.md): integrity-gated live/twin results; individual JSON files retain every task and trial.
- [final-evidence-synthesis.md](final-evidence-synthesis.md): regenerated cross-phase local evidence, including contrasts and holdout generalization.
- [final-observation.json](final-observation.json): sanitized sleep/wake chronology, SSD model, final nodes and observed Docker caps.
- [artifact-sha256.json](artifact-sha256.json): final raw-result/report/log checksums (excludes itself and the post-finalize inventory).
- [COMPARISON.md](COMPARISON.md): primary i5 comparison and explicitly secondary Ryzen timing comparison.
- [RESPONSE_COMPARISON.md](RESPONSE_COMPARISON.md): all matched mean, P95 and critical response-time medians/ranges.
- [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md): Docker-memory change and fairness limitations, separate from outcome tables.

## Harness-only correction

A regression test reproduced configure_scheduler returning after the policy banner but before the saved warm ConfigMap was loaded. The scheduler prints its policy before _load_profiles. The harness now waits for the exact ConfigMap load message when warm data exist; empty calibration ConfigMaps remain allowed. No scheduler, policy, task implementation, scenario, quota, or work budget was changed. The regression failed before the fix and passed after it. Earlier Ryzen evidence required six integrity-based trial repairs for this race; Node2 required none. This admission-readiness correction is disclosed, not treated as a new scheduling algorithm.

## Cleanup

The run-created ts-cluster was deleted after saving the final observation to release this 8 GB host's memory. No cluster existed at initial inspection. All evidence is retained; Docker's user-selected 7 GB setting was not changed.
