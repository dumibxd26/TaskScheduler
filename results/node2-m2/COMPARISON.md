# Node2 M2 versus the original i5-8300H

## Answer

The local modeled outcomes are equivalent within 1e-9: **165,477/165,600 records exactly equal**. Summary/study details are below. Live Kubernetes is not deterministic: absolute timings and policy rankings must be assessed separately.

Across the 54 profile × batch × policy makespan cells, the median of cell-specific percentage changes is **-3.86%** (negative means the M2 run was faster). This is a descriptive median of ratios, not a hardware-only speedup or a paired statistical estimate.

**The overall live differences are not uniformly small:** only 10/54 makespan cells differ by ≤5%; 24/54 differ by >15%. A small pooled median conceals substantial improvements and regressions that cancel each other. In balanced DAGs, the i5's near-best set is heft-ra-cap, while M2's is heft, adaptive; the makespan rank correlation is -0.68. It is not defensible to say the live results or winners are the same.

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
| makespan_seconds | 10 | 20 | 24 |
| mean_response_seconds | 9 | 28 | 17 |
| p95_response_seconds | 9 | 14 | 31 |
| critical_response_seconds | 1 | 5 | 21 |

## Live makespan by matched policy cell

Values are medians of three trials, with min–max ranges. Negative changes favor Node2. The full mean/P95/critical response results and repetition-level ratios are in [comparison.json](comparison.json).

### balanced / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 45.87 [43.52–48.66] | 43.06 [41.82–43.13] | -6.11% | moderate (5-15%) |
| legacy-v1 | 42.54 [41.73–45.44] | 40.91 [40.31–58.97] | -3.83% | small (<=5%) |
| legacy-tuned | 47.57 [47.11–52.74] | 39.93 [37.16–43.20] | -16.06% | large (>15%) |
| eft | 46.51 [43.88–51.32] | 48.28 [37.96–50.01] | +3.80% | small (<=5%) |
| heft | 45.97 [42.87–57.48] | 35.40 [34.20–56.25] | -22.99% | large (>15%) |
| heft-ra | 40.02 [33.89–43.25] | 48.47 [33.68–56.27] | +21.11% | large (>15%) |
| heft-ra-cap | 35.88 [34.74–36.31] | 57.11 [50.13–57.51] | +59.18% | large (>15%) |
| adaptive-no-preempt | 39.21 [35.97–48.24] | 56.72 [42.36–57.26] | +44.63% | large (>15%) |
| adaptive | 43.46 [41.47–46.43] | 35.79 [34.64–41.59] | -17.65% | large (>15%) |

### balanced / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 59.37 [57.87–61.99] | 51.03 [47.68–59.06] | -14.04% | moderate (5-15%) |
| legacy-v1 | 61.56 [56.67–65.22] | 51.53 [49.00–56.91] | -16.29% | large (>15%) |
| legacy-tuned | 59.59 [55.32–67.17] | 50.43 [49.66–52.42] | -15.37% | large (>15%) |
| eft | 55.95 [55.47–63.74] | 51.67 [50.46–58.59] | -7.65% | moderate (5-15%) |
| heft | 57.70 [53.28–72.28] | 56.78 [49.57–58.23] | -1.60% | small (<=5%) |
| heft-ra | 59.39 [57.46–60.59] | 52.89 [51.25–58.54] | -10.94% | moderate (5-15%) |
| heft-ra-cap | 62.78 [59.01–63.23] | 52.04 [49.84–52.79] | -17.10% | large (>15%) |
| adaptive-no-preempt | 61.19 [55.39–65.63] | 50.70 [49.29–55.58] | -17.15% | large (>15%) |
| adaptive | 81.63 [81.36–83.44] | 67.12 [66.42–73.01] | -17.77% | large (>15%) |

### homogeneous / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 35.16 [34.66–35.35] | 41.56 [33.68–41.77] | +18.21% | large (>15%) |
| legacy-v1 | 34.35 [33.88–34.70] | 37.91 [36.68–42.17] | +10.35% | moderate (5-15%) |
| legacy-tuned | 34.61 [33.47–35.17] | 35.53 [34.20–36.51] | +2.66% | small (<=5%) |
| eft | 34.19 [33.99–37.28] | 40.14 [36.94–42.85] | +17.41% | large (>15%) |
| heft | 28.86 [28.71–33.16] | 36.23 [33.72–41.49] | +25.53% | large (>15%) |
| heft-ra | 28.32 [27.38–28.38] | 39.21 [27.20–42.21] | +38.44% | large (>15%) |
| heft-ra-cap | 29.73 [28.31–33.22] | 45.12 [39.65–45.83] | +51.78% | large (>15%) |
| adaptive-no-preempt | 36.59 [36.21–38.93] | 38.34 [34.49–41.12] | +4.80% | small (<=5%) |
| adaptive | 36.42 [29.53–36.94] | 39.97 [37.26–40.68] | +9.73% | moderate (5-15%) |

### homogeneous / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 40.24 [39.70–42.32] | 40.78 [35.29–41.38] | +1.36% | small (<=5%) |
| legacy-v1 | 40.46 [40.31–40.87] | 35.12 [35.05–35.85] | -13.21% | moderate (5-15%) |
| legacy-tuned | 41.51 [40.80–44.61] | 35.74 [35.22–36.06] | -13.90% | moderate (5-15%) |
| eft | 42.27 [41.20–43.38] | 38.64 [37.06–40.60] | -8.59% | moderate (5-15%) |
| heft | 40.14 [39.90–41.61] | 39.96 [39.19–43.05] | -0.46% | small (<=5%) |
| heft-ra | 41.44 [40.60–41.44] | 36.21 [35.43–36.29] | -12.60% | moderate (5-15%) |
| heft-ra-cap | 41.88 [41.60–42.10] | 34.39 [34.03–37.68] | -17.88% | large (>15%) |
| adaptive-no-preempt | 43.26 [42.87–47.67] | 36.58 [36.41–39.02] | -15.44% | large (>15%) |
| adaptive | 40.75 [40.15–41.19] | 37.64 [37.59–38.67] | -7.61% | moderate (5-15%) |

### edge / dag

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 38.99 [38.70–42.39] | 37.47 [36.78–52.25] | -3.90% | small (<=5%) |
| legacy-v1 | 39.30 [35.23–40.26] | 45.90 [41.09–52.41] | +16.80% | large (>15%) |
| legacy-tuned | 38.11 [34.50–41.09] | 60.71 [46.86–62.11] | +59.30% | large (>15%) |
| eft | 41.79 [38.34–44.42] | 46.76 [46.66–71.94] | +11.88% | moderate (5-15%) |
| heft | 36.67 [29.76–38.37] | 56.55 [36.69–61.49] | +54.22% | large (>15%) |
| heft-ra | 34.46 [34.04–36.18] | 37.70 [34.08–61.92] | +9.39% | moderate (5-15%) |
| heft-ra-cap | 35.29 [33.04–35.90] | 39.94 [27.88–63.16] | +13.18% | moderate (5-15%) |
| adaptive-no-preempt | 39.01 [35.95–39.18] | 43.17 [35.84–66.14] | +10.67% | moderate (5-15%) |
| adaptive | 36.59 [36.04–37.10] | 34.95 [34.74–73.97] | -4.48% | small (<=5%) |

### edge / priority

| Policy | i5 median [range] s | M2 median [range] s | Change | Size |
|---|---|---|---|---|
| kube-default | 48.37 [47.42–48.42] | 53.16 [43.19–56.16] | +9.90% | moderate (5-15%) |
| legacy-v1 | 48.05 [47.94–48.42] | 41.26 [41.09–53.00] | -14.13% | moderate (5-15%) |
| legacy-tuned | 48.05 [47.21–48.62] | 45.70 [39.26–46.68] | -4.90% | small (<=5%) |
| eft | 47.27 [46.97–47.97] | 53.37 [40.10–55.75] | +12.90% | moderate (5-15%) |
| heft | 47.61 [47.53–49.37] | 38.69 [38.23–53.79] | -18.72% | large (>15%) |
| heft-ra | 47.52 [47.18–48.81] | 38.15 [37.76–38.51] | -19.71% | large (>15%) |
| heft-ra-cap | 47.81 [46.56–48.74] | 52.89 [37.74–54.93] | +10.63% | moderate (5-15%) |
| adaptive-no-preempt | 49.02 [48.18–50.28] | 42.57 [41.48–52.90] | -13.17% | moderate (5-15%) |
| adaptive | 51.81 [48.03–68.23] | 43.13 [42.91–49.39] | -16.76% | large (>15%) |

## Do policy rankings and relative advantages survive?

| Profile | Batch | Metric | Spearman | i5 best within 2% | M2 best within 2% |
|---|---|---|---|---|---|
| balanced | dag | makespan_seconds | -0.68 | heft-ra-cap | heft, adaptive |
| balanced | dag | mean_response_seconds | -0.62 | heft-ra-cap | heft, adaptive |
| balanced | dag | p95_response_seconds | -0.68 | heft-ra-cap | heft, adaptive |
| balanced | priority | makespan_seconds | 0.12 | eft | kube-default, legacy-tuned, adaptive-no-preempt |
| balanced | priority | mean_response_seconds | 0.72 | eft | legacy-tuned |
| balanced | priority | p95_response_seconds | 0.05 | eft | kube-default, legacy-tuned, adaptive-no-preempt |
| balanced | priority | critical_response_seconds | 0.92 | adaptive | legacy-tuned |
| homogeneous | dag | makespan_seconds | 0.00 | heft, heft-ra | legacy-tuned, heft |
| homogeneous | dag | mean_response_seconds | 0.07 | legacy-v1, heft, heft-ra | adaptive-no-preempt |
| homogeneous | dag | p95_response_seconds | 0.00 | heft, heft-ra | legacy-tuned, heft |
| homogeneous | priority | makespan_seconds | -0.38 | kube-default, legacy-v1, heft, adaptive | heft-ra-cap |
| homogeneous | priority | mean_response_seconds | 0.40 | kube-default, legacy-v1, legacy-tuned, heft-ra, heft-ra-cap, adaptive | heft-ra-cap |
| homogeneous | priority | p95_response_seconds | -0.38 | kube-default, legacy-v1, heft, adaptive | heft-ra-cap |
| homogeneous | priority | critical_response_seconds | -0.18 | kube-default, legacy-tuned, eft, adaptive | legacy-tuned, heft-ra-cap |
| edge | dag | makespan_seconds | 0.40 | heft-ra | adaptive |
| edge | dag | mean_response_seconds | 0.68 | heft-ra-cap, adaptive | heft-ra |
| edge | dag | p95_response_seconds | 0.40 | heft-ra | adaptive |
| edge | priority | makespan_seconds | 0.07 | legacy-v1, legacy-tuned, eft, heft, heft-ra, heft-ra-cap | heft, heft-ra |
| edge | priority | mean_response_seconds | 0.00 | legacy-v1, legacy-tuned, eft | legacy-v1 |
| edge | priority | p95_response_seconds | 0.12 | legacy-v1, eft, heft, heft-ra, heft-ra-cap | heft-ra |
| edge | priority | critical_response_seconds | 0.65 | adaptive | legacy-v1, eft |

Low or negative Spearman means the ranking did not transfer, even if absolute seconds improved. The 2% best sets describe near-ties; they are not confidence intervals.

### DAG makespan improvement over kube-default on the same host

Positive percentages mean faster than that host's kube-default. Changes are percentage points, not percentages. This normalization removes a common scale factor, but cannot remove policy-specific architecture/calibration effects.

| Profile | Policy | i5 improvement | M2 improvement | Change (pp) |
|---|---|---|---|---|
| balanced | heft | -0.22% | +17.80% | +18.02 |
| balanced | heft-ra | +12.75% | -12.54% | -25.30 |
| balanced | heft-ra-cap | +21.78% | -32.62% | -54.40 |
| balanced | adaptive | +5.25% | +16.89% | +11.64 |
| homogeneous | heft | +17.91% | +12.83% | -5.09 |
| homogeneous | heft-ra | +19.45% | +5.66% | -13.79 |
| homogeneous | heft-ra-cap | +15.45% | -8.56% | -24.01 |
| homogeneous | adaptive | -3.60% | +3.83% | +7.43 |
| edge | heft | +5.95% | -50.94% | -56.89 |
| edge | heft-ra | +11.61% | -0.63% | -12.23 |
| edge | heft-ra-cap | +9.48% | -6.61% | -16.09 |
| edge | adaptive | +6.15% | +6.72% | +0.57 |

## Digital-twin transfer accuracy

Twins are calibrated only from each host's own warm-up, never fit to evaluation trials. The table compares predictive accuracy on the two hosts, not identical-input simulation reproducibility.

| Profile | Batch | Metric | i5 Spearman | M2 Spearman | i5 MAPE | M2 MAPE |
|---|---|---|---|---|---|---|
| balanced | dag | makespan_seconds | 0.68 | -0.25 | 6.85% | 26.36% |
| balanced | dag | mean_response_seconds | 0.50 | 0.31 | 8.27% | 23.45% |
| balanced | priority | makespan_seconds | 0.22 | 0.89 | 12.57% | 15.09% |
| balanced | priority | mean_response_seconds | 0.67 | 0.60 | 14.27% | 16.42% |
| homogeneous | dag | makespan_seconds | -0.01 | -0.02 | 17.83% | 36.44% |
| homogeneous | dag | mean_response_seconds | 0.12 | 0.57 | 13.20% | 31.60% |
| homogeneous | priority | makespan_seconds | -0.14 | 0.14 | 11.10% | 11.81% |
| homogeneous | priority | mean_response_seconds | 0.20 | 0.62 | 18.57% | 20.87% |
| edge | dag | makespan_seconds | 0.51 | 0.10 | 5.84% | 41.07% |
| edge | dag | mean_response_seconds | 0.69 | 0.66 | 12.20% | 38.21% |
| edge | priority | makespan_seconds | 0.59 | 0.27 | 19.61% | 29.78% |
| edge | priority | mean_response_seconds | 0.85 | 0.00 | 22.95% | 29.47% |

Poorer twin ranking or larger MAPE is evidence of a portability/model limitation, not a reason to retune and overwrite these runs.

**Important:** balanced DAG makespan twin agreement fell from Spearman 0.68 / MAPE 6.85% on i5 to −0.25 / 26.36% on M2; edge DAG MAPE rose from 5.84% to 41.07%. The original twin-accuracy conclusion is therefore not reproduced on this host. Use additional independently held-out M2 validation before treating twin policy recommendations as reliable. These observations do not identify overfitting, RAM, CPU architecture or any other single cause.

## Priority preemption trade-off

Each row summarizes the three priority trials on one host. Lower critical latency can cost longer batch completion. Preemption is not a universal benefit; compare both objectives rather than choosing only a favorable metric.

| Profile | Host | Adaptive preemptions (sum) | Adaptive critical s | No-preempt critical s | Adaptive makespan s | No-preempt makespan s |
|---|---|---|---|---|---|---|
| balanced | i5 | 19 | 12.32 | 20.48 | 81.63 | 61.19 |
| balanced | M2 | 19 | 13.11 | 13.92 | 67.12 | 50.70 |
| homogeneous | i5 | 0 | 16.09 | 16.57 | 40.75 | 43.26 |
| homogeneous | M2 | 0 | 14.45 | 13.43 | 37.64 | 36.58 |
| edge | i5 | 12 | 15.31 | 16.60 | 51.81 | 49.02 |
| edge | M2 | 8 | 14.71 | 13.32 | 43.13 | 42.57 |

Balanced adaptive critical latency improved over no-preempt by about 8.16 s on i5 but only 0.81 s on M2. In edge trials, adaptive preemptions fell from 12 to 8, and adaptive critical latency was **worse** than no-preempt on M2 (14.71 versus 13.32 s). Thus the urgent-priority benefit did not transfer consistently either. Asynchronous readiness, host performance and calibration are plausible influences, but this experiment does not isolate the cause.

## Secondary comparison: local execution time versus the retained Ryzen rerun

This is **not** the original i5 comparison. The secondary host was Ryzen 7 PRO 8840HS, 8 cores/16 threads, 64 GiB RAM, Windows 11/WSL2, Python 3.13.16. Different Python/OS and uncontrolled load prevent a pure CPU attribution. One run per suite is descriptive only.

| Suite | Ryzen seconds | M2 seconds | M2 change |
|---|---|---|---|
| closed-exploratory-s0-19 | 69.77 | 58.65 | -15.93% |
| workload-exploratory-s0-19 | 77.15 | 66.15 | -14.27% |
| closed-confirmatory-s200-249 | 137.97 | 120.50 | -12.66% |
| workload-confirmatory-s200-249 | 173.04 | 154.83 | -10.53% |
| closed-holdout-s400-449 | 130.07 | 119.23 | -8.33% |
| workload-holdout-s400-449 | 169.96 | 153.30 | -9.80% |
| closed-holdout2-s600-649 | 128.87 | 120.08 | -6.82% |
| workload-holdout2-s600-649 | 178.85 | 153.34 | -14.27% |
| mechanism-studies | 76.76 | 66.95 | -12.78% |
| legacy-weight-search | 29.28 | 25.16 | -14.05% |
| legacy-factor-ablation | 15.32 | 12.01 | -21.61% |
| legacy-factor-stress | 0.22 | 0.05 | -75.27% |
| contextual-policy-search | 41.98 | 36.55 | -12.93% |

## Conclusions and limits

- Identical-input local model reproducibility and live cross-machine portability are different claims.
- A better CPU does not guarantee the same scheduling-policy winner. Equal CPU quotas constrain CPU time, not instructions per second.
- M2 has less physical RAM; Docker's 7 GB limit is a ceiling, not extra physical memory. macOS swapping was observed after the run.
- This is single-host emulated Kind, not a physical multi-machine Kubernetes experiment.
- Small samples and unavailable i5 host telemetry forbid claims of statistical equivalence or hardware-only causation.
- No larger-slot, higher-worker-cap, longer-work-budget or post-hoc tuned experiment is mixed into the primary tables.
