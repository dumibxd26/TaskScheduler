# FWPS on two physical hosts: frozen evaluation 1

**20 December 2026, run `1220083449`, revision `74aa7d969538e52c13d3337477808739c5a70dfc`.**
The trial window was 08:37:04 to 12:21:50 UTC, including task calibration.
This is the original evaluation, before any follow-up changes to FWPS.
Keep subsequent development and independent evaluations in separate files.

**Finding:** all 600 workflows finished, but FWPS never switched algorithms.
Native Kubernetes had a lower median makespan and mean-response metric on both
workloads. These results do not demonstrate a benefit from adaptive selection.

## Design

- One Docker-hosted K3s cluster on two computers, not Kind or bare metal.
  Intel Core i5-8300H (server and worker, 4 slots) and Apple M2 Mac mini
  (worker, 2 slots). The historical `ts-ryzen` alias means Intel, not AMD.
  WireGuard over 100 Mbit/s Ethernet; measured Intel to Mac 10.33 MiB/s,
  Mac to Intel 7.08 MiB/s at calibration, not guaranteed throughout the run.
- Each task requested and was limited to 500m CPU and 256 MiB. Idle reservation
  Pods made the feasible slot counts match for these templates. This does not
  make the machines identical or equalize other scheduling behavior.
- [Fixed templates](../../experiments/k8s/fixed-templates.yaml) and
  [batches](../../experiments/k8s/fixed-batches.yaml): analytics runs two
  three-task pipelines, each generating one million records for aggregation
  and archival. Dynamic priority adds four ingestion tasks and requests two
  priority changes after two seconds. These are Workflow changes, not native
  Kubernetes PriorityClass changes or evidence of preemption.
- Ten randomized blocks, each containing both workloads and all 12 arms once
  (seed 9374, final phase, no resume). Global objective: minimize summed
  workflow response times. Round-robin arbitration, transfer predictor on,
  legacy transfer learning off. Custom trials reloaded the same calibration.
  Native used `default-scheduler`, not the `kube-default` proxy.
- The session runner used namespace `matched20`, a separate `m20f-` data prefix
  and retained output files instead of deleting older experiments. Development
  smoke tests, warm-up and dashboard submissions are excluded from trial counts.

## Results

All 240 trials finished. All 1,920 tasks succeeded on the first attempt with
zero container restarts: 1,017 on Intel and 903 on M2. Of 960 input reads,
267 were remote and 693 local. No scheduler errors were recorded.

Seconds, lower is better. Each cell is the median of 10 trial measurements.
**Span** is last workflow completion minus earliest admission in the trial.
**Response** is the trial mean of workflow response times, not a pooled
per-workflow median. Neither includes time to roll out the scheduler.

| Arm | Analytics span | Analytics response | Dynamic span | Dynamic response |
|---|---:|---:|---:|---:|
| Native Kubernetes | 13.33 | 13.32 | 15.22 | 10.88 |
| FWPS | 14.96 | 13.92 | 15.69 | 12.11 |
| FWPS shadow | 14.80 | 14.78 | 15.43 | 11.48 |
| Workflow RR | 15.86 | 15.79 | 16.00 | 12.22 |
| EFT | 16.27 | 14.00 | 18.01 | 12.41 |
| HEFT | 16.06 | 15.98 | 16.51 | 13.63 |
| HEFT-RA-cap | 14.72 | 14.20 | 15.77 | 11.83 |
| Adaptive without preemption | 17.37 | 14.87 | 16.52 | 12.91 |
| Holdout: EFT | 15.42 | 14.57 | 16.33 | 12.39 |
| Holdout: HEFT | 15.41 | 15.10 | 16.68 | 12.61 |
| Holdout: HEFT-RA-cap | 15.58 | 14.73 | 15.81 | 12.04 |
| Holdout: Adaptive without preemption | 15.80 | 15.10 | 15.18 | 11.34 |

### Paired comparison with native Kubernetes

FWPS minus native, paired by workload and repetition. Positive means slower
for FWPS. The mean of paired differences is not the difference of medians.
Intervals are percentile bootstrap estimates for the mean (20,000 resamples,
seed 9374). Two-sided exact sign tests measure win/loss balance, not the mean.
These exploratory tests are unadjusted for multiple comparisons.

| Workload and metric | Mean difference (s) | 95% interval (s) | FWPS wins | Sign p |
|---|---:|---:|---:|---:|
| Analytics span | +1.52 | +0.65 to +2.43 | 1/10 | 0.021 |
| Analytics response | +0.45 | -0.67 to +1.49 | 4/10 | 0.754 |
| Dynamic span | +0.72 | -0.21 to +1.75 | 3/10 | 0.344 |
| Dynamic response | +1.15 | +0.31 to +1.98 | 2/10 | 0.109 |

### What the selector did

In **50 live decisions**, 20 had differing candidate scores, but all 50 kept
HEFT-RA-cap with reason `no material gain`. This is not evidence that all
algorithms performed equally, or that selector overhead caused the gap.

In **20 separate shadow comparisons**, the recommendation matched the lowest
observed cost in 6 cases. Each holdout changed only `reporting` under Workflow
RR; neighbors kept HEFT-RA-cap. Average regret was 3.24 seconds of summed
response time relative to the fastest of four measured holdouts in each block.
That comparator benefits from measurement noise. These were separate executions,
not counterfactuals from identical cluster snapshots.

The shadow admission forecast for `reporting` was early by 7.08 seconds on
average (8.67 analytics, 5.50 dynamic). This is a **workflow completion**
error relative to the decision timestamp, not a file-transfer ETA error or
an estimate of the overhead of running FWPS.

Two related workload shapes, one cluster and ten blocks limit generalization.
The run does not isolate why the forecasts were optimistic or why switching
did not occur. Do not use this evaluation to tune and then claim independent
validation on the same observations.

## Evidence and verification

- [Trial measurements](trials.csv) and [shadow comparisons](shadow.csv) omit
  host identifiers and network addresses. Trial numbers preserve execution order.
- [SHA-256 manifest](SHA256SUMS) identifies the exports and the private archive.
  The raw `matched-final.json` SHA-256 is
  `33215fe2507bf967a761d1c84344bb4ec03194cadece1662d90464d8460f4e56`.
- Local only: `results\archive\physical-fwps-v1-1220083449.zip` contains the
  original final JSON (including calibration and per-task events), progress
  log, both summaries, session scripts, protocol files and internal checksums.
  It contains host metadata. Do not publish it as a public dataset.
- At the recorded revision, with the original files present, reproduce the
  summary without contacting the cluster or overwriting the evidence:

```powershell
.\.venv\Scripts\python.exe analyze_fwps.py results\physical-20261220\matched-final.json
```

The archived `paired20.py` writes `paired-summary.json`; run it only against
a working copy. `matched.py` is provenance for the live runner, **not** an
offline analysis command. See the [protocol](../../experiments/k8s/README.md).
