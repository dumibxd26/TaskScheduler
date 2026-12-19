# Node2 M2 versus the original i5-8300H

## Answer

The local modeled outcomes are equivalent within 1e-9: **165,477/165,600 records exactly equal**. Summary/study details are below. Live Kubernetes is not deterministic: absolute timings and policy rankings must be assessed separately.

Across the 54 profile × batch × policy makespan cells, the median of cell-specific percentage changes is **-5.68%** (negative means the M2 run was faster). This is a descriptive median of ratios, not a hardware-only speedup or a paired statistical estimate.

**The overall live differences are not uniformly small:** only 11/54 makespan cells differ by ≤5%; 17/54 differ by >15%. A small pooled median conceals substantial improvements and regressions that cancel each other. In balanced DAGs, the i5's near-best set is heft-ra-cap, while M2's is legacy-v1; the makespan rank correlation is -0.07. It is not defensible to say the live results or winners are the same.

## Fairness rules

The primary comparison keeps worker CPU/RAM caps and shares, all six 500m task slots, speed factors, network shaping, task work budgets, batch definitions, seed 2026, trial order and three repetitions identical. Every cap/speed/link and protocol field was checked against retained i5 evidence before generating this report. Each host uses its own warm-up calibration, reset before each trial. Docker's global allocation, OS, architecture, underlying per-core speed, storage, background load and uncapped control-plane are not matched. See [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md).

Practical bins fixed by the earlier comparator: |delta| ≤5% small; >5–15% moderate; >15% large. These are reporting labels, not significance tests. With n=3 and a shared calibration, statistical equivalence is not established.

## Local simulation reproducibility

| Suite | Old / new records | Exact | Equivalent | Max numeric difference |
|---|---|---|---|---|
| closed-exploratory-s0-19 | 18300 / 18300 | 18300 | 18300 | 0.0000000000 |
| workload-exploratory-s0-19 | 4800 / 4800 | 4781 | 4800 | 0.0000000000 |
| closed-confirmatory-s200-249 | 37500 / 37500 | 37479 | 37500 | 0.0000000000 |
| workload-confirmatory-s200-249 | 10000 / 10000 | 9997 | 10000 | 0.0000000000 |
| closed-holdout-s400-449 | 37500 / 37500 | 37467 | 37500 | 0.0000000000 |
| workload-holdout-s400-449 | 10000 / 10000 | 9980 | 10000 | 0.0000000000 |
| closed-holdout2-s600-649 | 37500 / 37500 | 37478 | 37500 | 0.0000000000 |
| workload-holdout2-s600-649 | 10000 / 10000 | 9995 | 10000 | 0.0000000000 |

| Study | Scalar fields | Exact differences | Outside tolerance | Max numeric difference |
|---|---|---|---|---|
| mechanism-studies | 374 | 0 | 0 | 0.0000000000 |
| legacy-weight-search | 6132 | 108 | 0 | 0.0000000000 |
| legacy-factor-ablation | 248 | 0 | 0 | 0.0000000000 |
| legacy-factor-stress | 128 | 0 | 0 | 0.0000000000 |
| contextual-policy-search | 2023 | 0 | 0 | 0.0000000000 |

All eight aggregate summaries were also compared recursively; exact and tolerance counts are retained in [comparison.json](comparison.json). The 123 non-exact records (maximum absolute difference 1.82e-12) and 108 legacy-weight-search scalar differences remain within 1e-9; they are tiny floating-point discrepancies, not missing records or changed policy decisions. Simulated seconds do not measure host CPU speed. The original local command wall times were not retained, so a numerical M2-versus-i5 local execution speedup cannot be recovered from these results.

The regenerated final evidence synthesis is recursively compared too; its scalar/structural/tolerance counts are in the final_evidence_synthesis section of [comparison.json](comparison.json). This checks the cross-phase contrasts and holdout conclusions, not only per-run metrics.

## Live difference size

| Metric | Small ≤5% | Moderate >5–15% | Large >15% |
|---|---|---|---|
| makespan_seconds | 11 | 26 | 17 |
| mean_response_seconds | 11 | 26 | 17 |
| p95_response_seconds | 9 | 22 | 23 |
| critical_response_seconds | 1 | 7 | 19 |

## Live makespan by matched policy cell

Values are medians of three trials, with min–max ranges. Negative changes favor Node2. The full mean/P95/critical response results and repetition-level ratios are in [comparison.json](comparison.json).

### balanced / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 45.87 [43.52–48.66] | 53.39 [38.60–56.32] | +16.40% | large (>15%) |
| legacy-v1 | 42.54 [41.73–45.44] | 37.31 [35.02–40.55] | -12.29% | moderate (5-15%) |
| legacy-tuned | 47.57 [47.11–52.74] | 38.82 [38.64–39.19] | -18.40% | large (>15%) |
| eft | 46.51 [43.88–51.32] | 45.50 [38.75–52.50] | -2.19% | small (<=5%) |
| heft | 45.97 [42.87–57.48] | 39.39 [36.69–49.23] | -14.31% | moderate (5-15%) |
| heft-ra | 40.02 [33.89–43.25] | 40.12 [37.71–52.30] | +0.26% | small (<=5%) |
| heft-ra-cap | 35.88 [34.74–36.31] | 56.44 [50.79–57.91] | +57.31% | large (>15%) |
| adaptive-no-preempt | 39.21 [35.97–48.24] | 38.75 [37.82–41.44] | -1.18% | small (<=5%) |
| adaptive | 43.46 [41.47–46.43] | 42.34 [37.58–44.21] | -2.57% | small (<=5%) |

### balanced / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 59.37 [57.87–61.99] | 56.72 [51.89–59.97] | -4.47% | small (<=5%) |
| legacy-v1 | 61.56 [56.67–65.22] | 51.43 [48.31–51.53] | -16.45% | large (>15%) |
| legacy-tuned | 59.59 [55.32–67.17] | 59.35 [53.62–59.78] | -0.40% | small (<=5%) |
| eft | 55.95 [55.47–63.74] | 51.18 [48.99–58.54] | -8.52% | moderate (5-15%) |
| heft | 57.70 [53.28–72.28] | 53.75 [49.90–57.19] | -6.84% | moderate (5-15%) |
| heft-ra | 59.39 [57.46–60.59] | 51.94 [50.92–59.15] | -12.55% | moderate (5-15%) |
| heft-ra-cap | 62.78 [59.01–63.23] | 51.27 [50.98–52.74] | -18.34% | large (>15%) |
| adaptive-no-preempt | 61.19 [55.39–65.63] | 48.53 [47.01–49.18] | -20.68% | large (>15%) |
| adaptive | 81.63 [81.36–83.44] | 70.21 [66.03–72.70] | -14.00% | moderate (5-15%) |

### homogeneous / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 35.16 [34.66–35.35] | 39.79 [36.86–41.54] | +13.19% | moderate (5-15%) |
| legacy-v1 | 34.35 [33.88–34.70] | 35.43 [31.12–41.53] | +3.14% | small (<=5%) |
| legacy-tuned | 34.61 [33.47–35.17] | 38.30 [36.36–38.56] | +10.66% | moderate (5-15%) |
| eft | 34.19 [33.99–37.28] | 38.39 [35.44–42.79] | +12.27% | moderate (5-15%) |
| heft | 28.86 [28.71–33.16] | 41.68 [25.85–43.89] | +44.41% | large (>15%) |
| heft-ra | 28.32 [27.38–28.38] | 41.43 [25.51–44.24] | +46.29% | large (>15%) |
| heft-ra-cap | 29.73 [28.31–33.22] | 38.24 [38.18–47.66] | +28.66% | large (>15%) |
| adaptive-no-preempt | 36.59 [36.21–38.93] | 39.88 [30.07–43.92] | +9.00% | moderate (5-15%) |
| adaptive | 36.42 [29.53–36.94] | 37.56 [36.02–41.26] | +3.13% | small (<=5%) |

### homogeneous / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 40.24 [39.70–42.32] | 36.36 [34.88–39.00] | -9.63% | moderate (5-15%) |
| legacy-v1 | 40.46 [40.31–40.87] | 35.36 [35.26–36.16] | -12.61% | moderate (5-15%) |
| legacy-tuned | 41.51 [40.80–44.61] | 36.22 [35.60–37.96] | -12.74% | moderate (5-15%) |
| eft | 42.27 [41.20–43.38] | 36.83 [35.75–38.35] | -12.89% | moderate (5-15%) |
| heft | 40.14 [39.90–41.61] | 34.84 [33.73–41.08] | -13.21% | moderate (5-15%) |
| heft-ra | 41.44 [40.60–41.44] | 36.67 [35.06–37.39] | -11.51% | moderate (5-15%) |
| heft-ra-cap | 41.88 [41.60–42.10] | 39.66 [34.68–40.14] | -5.30% | moderate (5-15%) |
| adaptive-no-preempt | 43.26 [42.87–47.67] | 37.27 [36.89–39.78] | -13.86% | moderate (5-15%) |
| adaptive | 40.75 [40.15–41.19] | 36.96 [36.42–41.59] | -9.28% | moderate (5-15%) |

### edge / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 38.99 [38.70–42.39] | 52.17 [43.88–62.33] | +33.80% | large (>15%) |
| legacy-v1 | 39.30 [35.23–40.26] | 56.12 [43.56–62.29] | +42.78% | large (>15%) |
| legacy-tuned | 38.11 [34.50–41.09] | 57.63 [39.01–64.72] | +51.22% | large (>15%) |
| eft | 41.79 [38.34–44.42] | 38.67 [35.24–64.21] | -7.47% | moderate (5-15%) |
| heft | 36.67 [29.76–38.37] | 61.87 [41.82–64.06] | +68.73% | large (>15%) |
| heft-ra | 34.46 [34.04–36.18] | 61.98 [32.81–63.36] | +79.85% | large (>15%) |
| heft-ra-cap | 35.29 [33.04–35.90] | 30.99 [28.69–63.06] | -12.18% | moderate (5-15%) |
| adaptive-no-preempt | 39.01 [35.95–39.18] | 43.79 [38.93–62.94] | +12.26% | moderate (5-15%) |
| adaptive | 36.59 [36.04–37.10] | 34.38 [31.18–46.75] | -6.05% | moderate (5-15%) |

### edge / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 48.37 [47.42–48.42] | 42.52 [40.05–42.55] | -12.11% | moderate (5-15%) |
| legacy-v1 | 48.05 [47.94–48.42] | 45.79 [40.45–53.72] | -4.69% | small (<=5%) |
| legacy-tuned | 48.05 [47.21–48.62] | 47.82 [39.09–47.99] | -0.48% | small (<=5%) |
| eft | 47.27 [46.97–47.97] | 47.31 [43.89–55.44] | +0.09% | small (<=5%) |
| heft | 47.61 [47.53–49.37] | 38.51 [37.97–46.00] | -19.11% | large (>15%) |
| heft-ra | 47.52 [47.18–48.81] | 38.93 [38.40–41.18] | -18.07% | large (>15%) |
| heft-ra-cap | 47.81 [46.56–48.74] | 41.03 [39.28–41.52] | -14.19% | moderate (5-15%) |
| adaptive-no-preempt | 49.02 [48.18–50.28] | 45.86 [38.36–46.23] | -6.46% | moderate (5-15%) |
| adaptive | 51.81 [48.03–68.23] | 40.81 [40.38–42.80] | -21.24% | large (>15%) |

## Do policy rankings and relative advantages survive?

| Profile | Batch | Metric | Spearman | i5 best within 2% | M2 best within 2% |
|---|---|---|---|---|---|
| balanced | dag | makespan_seconds | -0.07 | heft-ra-cap | legacy-v1 |
| balanced | dag | mean_response_seconds | 0.08 | heft-ra-cap | legacy-v1, heft, heft-ra, adaptive-no-preempt |
| balanced | dag | p95_response_seconds | -0.07 | heft-ra-cap | legacy-v1 |
| balanced | priority | makespan_seconds | 0.15 | eft | adaptive-no-preempt |
| balanced | priority | mean_response_seconds | 0.60 | eft | eft, adaptive-no-preempt |
| balanced | priority | p95_response_seconds | 0.18 | eft | adaptive-no-preempt |
| balanced | priority | critical_response_seconds | 0.53 | adaptive | adaptive-no-preempt |
| homogeneous | dag | makespan_seconds | -0.33 | heft, heft-ra | legacy-v1 |
| homogeneous | dag | mean_response_seconds | 0.22 | legacy-v1, heft, heft-ra | heft-ra-cap |
| homogeneous | dag | p95_response_seconds | -0.33 | heft, heft-ra | legacy-v1 |
| homogeneous | priority | makespan_seconds | 0.73 | kube-default, legacy-v1, heft, adaptive | legacy-v1, heft |
| homogeneous | priority | mean_response_seconds | -0.10 | kube-default, legacy-v1, legacy-tuned, heft-ra, heft-ra-cap, adaptive | legacy-v1, heft |
| homogeneous | priority | p95_response_seconds | 0.73 | kube-default, legacy-v1, heft, adaptive | legacy-v1, heft |
| homogeneous | priority | critical_response_seconds | 0.35 | kube-default, legacy-tuned, eft, adaptive | kube-default, heft, adaptive-no-preempt, adaptive |
| edge | dag | makespan_seconds | -0.13 | heft-ra | heft-ra-cap |
| edge | dag | mean_response_seconds | 0.43 | heft-ra-cap, adaptive | heft-ra-cap |
| edge | dag | p95_response_seconds | -0.13 | heft-ra | heft-ra-cap |
| edge | priority | makespan_seconds | 0.13 | legacy-v1, legacy-tuned, eft, heft, heft-ra, heft-ra-cap | heft, heft-ra |
| edge | priority | mean_response_seconds | -0.53 | legacy-v1, legacy-tuned, eft | heft-ra-cap |
| edge | priority | p95_response_seconds | 0.52 | legacy-v1, eft, heft, heft-ra, heft-ra-cap | heft, heft-ra |
| edge | priority | critical_response_seconds | 0.62 | adaptive | kube-default, legacy-v1, legacy-tuned, adaptive-no-preempt |

Low or negative Spearman means the ranking did not transfer, even if absolute seconds improved. The 2% best sets describe near-ties; they are not confidence intervals.

### DAG makespan improvement over kube-default on the same host

Positive percentages mean faster than that host's kube-default. Changes are percentage points, not percentages. This normalization removes a common scale factor, but cannot remove policy-specific architecture/calibration effects.

| Profile | Policy | i5 improvement | M2 improvement | Change (pp) |
|---|---|---|---|---|
| balanced | heft | -0.22% | +26.22% | +26.44 |
| balanced | heft-ra | +12.75% | +24.85% | +12.10 |
| balanced | heft-ra-cap | +21.78% | -5.71% | -27.49 |
| balanced | adaptive | +5.25% | +20.69% | +15.44 |
| homogeneous | heft | +17.91% | -4.73% | -22.65 |
| homogeneous | heft-ra | +19.45% | -4.11% | -23.56 |
| homogeneous | heft-ra-cap | +15.45% | +3.90% | -11.56 |
| homogeneous | adaptive | -3.60% | +5.60% | +9.21 |
| edge | heft | +5.95% | -18.61% | -24.56 |
| edge | heft-ra | +11.61% | -18.82% | -30.43 |
| edge | heft-ra-cap | +9.48% | +40.59% | +31.11 |
| edge | adaptive | +6.15% | +34.10% | +27.95 |

## Digital-twin transfer accuracy

Twins are calibrated only from each host's own warm-up, never fit to evaluation trials. The table compares predictive accuracy on the two hosts, not identical-input simulation reproducibility.

| Profile | Batch | Metric | i5 Spearman | M2 Spearman | i5 MAPE | M2 MAPE |
|---|---|---|---|---|---|---|
| balanced | dag | makespan_seconds | 0.68 | -0.19 | 6.85% | 32.16% |
| balanced | dag | mean_response_seconds | 0.50 | 0.29 | 8.27% | 27.99% |
| balanced | priority | makespan_seconds | 0.22 | 0.55 | 12.57% | 20.24% |
| balanced | priority | mean_response_seconds | 0.67 | 0.72 | 14.27% | 20.51% |
| homogeneous | dag | makespan_seconds | -0.01 | 0.47 | 17.83% | 46.11% |
| homogeneous | dag | mean_response_seconds | 0.12 | -0.17 | 13.20% | 35.54% |
| homogeneous | priority | makespan_seconds | -0.14 | 0.27 | 11.10% | 16.66% |
| homogeneous | priority | mean_response_seconds | 0.20 | 0.10 | 18.57% | 24.37% |
| edge | dag | makespan_seconds | 0.51 | -0.14 | 5.84% | 43.85% |
| edge | dag | mean_response_seconds | 0.69 | 0.53 | 12.20% | 36.73% |
| edge | priority | makespan_seconds | 0.59 | -0.69 | 19.61% | 28.78% |
| edge | priority | mean_response_seconds | 0.85 | -0.59 | 22.95% | 26.14% |

Poorer twin ranking or larger MAPE is evidence of a portability/model limitation, not a reason to retune and overwrite these runs.

**Important:** balanced DAG makespan twin agreement is Spearman 0.68 / MAPE 6.85% on i5 versus Spearman -0.19 / MAPE 32.16% on M2. Edge DAG MAPE is 5.84% on i5 versus 43.85% on M2. A materially worse ranking or MAPE means the original twin-accuracy conclusion is not reproduced for that host/take. Use additional independently held-out M2 validation before treating twin policy recommendations as reliable. These observations do not identify overfitting, RAM, CPU architecture or any other single cause.

## Priority preemption trade-off

Each row summarizes the three priority trials on one host. Lower critical latency can cost longer batch completion. Preemption is not a universal benefit; compare both objectives rather than choosing only a favorable metric.

| Profile | Host | Adaptive preemptions (sum) | Adaptive critical s | No-preempt critical s | Adaptive makespan s | No-preempt makespan s |
|---|---|---|---|---|---|---|
| balanced | i5 | 19 | 12.32 | 20.48 | 81.63 | 61.19 |
| balanced | M2 | 18 | 13.35 | 12.42 | 70.21 | 48.53 |
| homogeneous | i5 | 0 | 16.09 | 16.57 | 40.75 | 43.26 |
| homogeneous | M2 | 0 | 12.91 | 12.80 | 36.96 | 37.27 |
| edge | i5 | 12 | 15.31 | 16.60 | 51.81 | 49.02 |
| edge | M2 | 6 | 14.81 | 14.45 | 40.81 | 45.86 |

Balanced adaptive critical-latency improvement over no-preempt is 8.16 s on i5 and -0.92 s on M2. Edge adaptive preemptions total 12 on i5 versus 6 on M2; its M2 critical medians are 14.81 s adaptive and 14.45 s without preemption. Asynchronous readiness, host performance and calibration are plausible influences, but this experiment does not isolate the cause.

## Secondary comparison: local execution time versus the retained Ryzen rerun

This is **not** the original i5 comparison. The secondary host was Ryzen 7 PRO 8840HS, 8 cores/16 threads, 64 GiB RAM, Windows 11/WSL2, Python 3.13.16. Different Python/OS and uncontrolled load prevent a pure CPU attribution. One run per suite is descriptive only.

| Suite | Ryzen seconds | M2 seconds | M2 change |
|---|---|---|---|
| closed-exploratory-s0-19 | 69.77 | 50.77 | -27.23% |
| workload-exploratory-s0-19 | 77.15 | 56.67 | -26.55% |
| closed-confirmatory-s200-249 | 137.97 | 110.11 | -20.20% |
| workload-confirmatory-s200-249 | 173.04 | 138.81 | -19.78% |
| closed-holdout-s400-449 | 130.07 | 108.18 | -16.83% |
| workload-holdout-s400-449 | 169.96 | 132.71 | -21.92% |
| closed-holdout2-s600-649 | 128.87 | 103.25 | -19.88% |
| workload-holdout2-s600-649 | 178.85 | 132.24 | -26.06% |
| mechanism-studies | 76.76 | 57.21 | -25.47% |
| legacy-weight-search | 29.28 | 21.19 | -27.62% |
| legacy-factor-ablation | 15.32 | 10.18 | -33.55% |
| legacy-factor-stress | 0.22 | 0.05 | -77.09% |
| contextual-policy-search | 41.98 | 31.10 | -25.92% |

## Conclusions and limits

- Identical-input local model reproducibility and live cross-machine portability are different claims.
- A better CPU does not guarantee the same scheduling-policy winner. Equal CPU quotas constrain CPU time, not instructions per second.
- M2 has less physical RAM; Docker's 7 GB limit is a ceiling, not extra physical memory. macOS swapping was observed after the run.
- This is single-host emulated Kind, not a physical multi-machine Kubernetes experiment.
- Small samples and unavailable i5 host telemetry forbid claims of statistical equivalence or hardware-only causation.
- No larger-slot, higher-worker-cap, longer-work-budget or post-hoc tuned experiment is mixed into the primary tables.
