# Node2 M2 take-to-take repeatability

Previous take: `results/node2-m2`. Current take: `results/node2-m2-take2`.

## Answer

The local model is equivalent within 1e-9 across the repeated run. The current live matrix is **not expected to be exactly repeatable**: the median makespan change from take one to take two is -1.06%, the median absolute policy-cell change is 5.89%, and the largest absolute change is 64.41%.

## Resource and protocol match

Global Docker/host match: **passed**. Worker cap/speed/network match: **3/3 profiles**. Both runs use the same profiles, schedules, seed 2026, three repetitions, fresh host-local calibration, six 500m task slots, and per-worker Docker/network limits. This checks repeatability on the same host, not cross-computer equivalence.

## Interruption confound

- balanced: resumed at 2026-12-06T11:19:20.674858Z after 11 completed trials
A take-two profile with resume history spans infrastructure sessions. Completed trials were not rerun; the saved warm calibration and exact seeded order were retained. This prevents treating the result as an uninterrupted same-session repeat, even though worker caps, speeds and network shaping were verified identical.

## Local repeatability

| Suite | Previous / current | Exact | Equivalent | Max numeric delta |
|---|---|---|---|---|
| closed-exploratory-s0-19 | 18300 / 18300 | 18300 | 18300 | 0.0000000000 |
| workload-exploratory-s0-19 | 4800 / 4800 | 4800 | 4800 | 0.0000000000 |
| closed-confirmatory-s200-249 | 37500 / 37500 | 37500 | 37500 | 0.0000000000 |
| workload-confirmatory-s200-249 | 10000 / 10000 | 10000 | 10000 | 0.0000000000 |
| closed-holdout-s400-449 | 37500 / 37500 | 37500 | 37500 | 0.0000000000 |
| workload-holdout-s400-449 | 10000 / 10000 | 10000 | 10000 | 0.0000000000 |
| closed-holdout2-s600-649 | 37500 / 37500 | 37500 | 37500 | 0.0000000000 |
| workload-holdout2-s600-649 | 10000 / 10000 | 10000 | 10000 | 0.0000000000 |

| Study | Scalar fields | Exact differences | Outside tolerance | Max delta |
|---|---|---|---|---|
| mechanism-studies | 374 | 0 | 0 | 0.0000000000 |
| legacy-weight-search | 6132 | 0 | 0 | 0.0000000000 |
| legacy-factor-ablation | 248 | 0 | 0 | 0.0000000000 |
| legacy-factor-stress | 128 | 0 | 0 | 0.0000000000 |
| contextual-policy-search | 2023 | 0 | 0 | 0.0000000000 |

## Live makespan variability

| Profile | Batch | Policy | Take 1 s | Take 2 s | Change | Size |
|---|---|---|---|---|---|---|
| balanced | priority | kube-default | 51.03 | 56.72 | +11.14% | moderate (5-15%) |
| balanced | priority | legacy-v1 | 51.53 | 51.43 | -0.19% | small (<=5%) |
| balanced | priority | legacy-tuned | 50.43 | 59.35 | +17.68% | large (>15%) |
| balanced | priority | eft | 51.67 | 51.18 | -0.94% | small (<=5%) |
| balanced | priority | heft | 56.78 | 53.75 | -5.33% | moderate (5-15%) |
| balanced | priority | heft-ra | 52.89 | 51.94 | -1.81% | small (<=5%) |
| balanced | priority | heft-ra-cap | 52.04 | 51.27 | -1.49% | small (<=5%) |
| balanced | priority | adaptive-no-preempt | 50.70 | 48.53 | -4.27% | small (<=5%) |
| balanced | priority | adaptive | 67.12 | 70.21 | +4.60% | small (<=5%) |
| balanced | dag | kube-default | 43.06 | 53.39 | +23.98% | large (>15%) |
| balanced | dag | legacy-v1 | 40.91 | 37.31 | -8.80% | moderate (5-15%) |
| balanced | dag | legacy-tuned | 39.93 | 38.82 | -2.78% | small (<=5%) |
| balanced | dag | eft | 48.28 | 45.50 | -5.77% | moderate (5-15%) |
| balanced | dag | heft | 35.40 | 39.39 | +11.27% | moderate (5-15%) |
| balanced | dag | heft-ra | 48.47 | 40.12 | -17.22% | large (>15%) |
| balanced | dag | heft-ra-cap | 57.11 | 56.44 | -1.18% | small (<=5%) |
| balanced | dag | adaptive-no-preempt | 56.72 | 38.75 | -31.68% | large (>15%) |
| balanced | dag | adaptive | 35.79 | 42.34 | +18.31% | large (>15%) |
| homogeneous | priority | kube-default | 40.78 | 36.36 | -10.84% | moderate (5-15%) |
| homogeneous | priority | legacy-v1 | 35.12 | 35.36 | +0.69% | small (<=5%) |
| homogeneous | priority | legacy-tuned | 35.74 | 36.22 | +1.35% | small (<=5%) |
| homogeneous | priority | eft | 38.64 | 36.83 | -4.70% | small (<=5%) |
| homogeneous | priority | heft | 39.96 | 34.84 | -12.81% | moderate (5-15%) |
| homogeneous | priority | heft-ra | 36.21 | 36.67 | +1.25% | small (<=5%) |
| homogeneous | priority | heft-ra-cap | 34.39 | 39.66 | +15.32% | large (>15%) |
| homogeneous | priority | adaptive-no-preempt | 36.58 | 37.27 | +1.87% | small (<=5%) |
| homogeneous | priority | adaptive | 37.64 | 36.96 | -1.81% | small (<=5%) |
| homogeneous | dag | kube-default | 41.56 | 39.79 | -4.25% | small (<=5%) |
| homogeneous | dag | legacy-v1 | 37.91 | 35.43 | -6.54% | moderate (5-15%) |
| homogeneous | dag | legacy-tuned | 35.53 | 38.30 | +7.80% | moderate (5-15%) |
| homogeneous | dag | eft | 40.14 | 38.39 | -4.38% | small (<=5%) |
| homogeneous | dag | heft | 36.23 | 41.68 | +15.04% | large (>15%) |
| homogeneous | dag | heft-ra | 39.21 | 41.43 | +5.67% | moderate (5-15%) |
| homogeneous | dag | heft-ra-cap | 45.12 | 38.24 | -15.23% | large (>15%) |
| homogeneous | dag | adaptive-no-preempt | 38.34 | 39.88 | +4.01% | small (<=5%) |
| homogeneous | dag | adaptive | 39.97 | 37.56 | -6.02% | moderate (5-15%) |
| edge | priority | kube-default | 53.16 | 42.52 | -20.02% | large (>15%) |
| edge | priority | legacy-v1 | 41.26 | 45.79 | +10.99% | moderate (5-15%) |
| edge | priority | legacy-tuned | 45.70 | 47.82 | +4.65% | small (<=5%) |
| edge | priority | eft | 53.37 | 47.31 | -11.34% | moderate (5-15%) |
| edge | priority | heft | 38.69 | 38.51 | -0.47% | small (<=5%) |
| edge | priority | heft-ra | 38.15 | 38.93 | +2.05% | small (<=5%) |
| edge | priority | heft-ra-cap | 52.89 | 41.03 | -22.43% | large (>15%) |
| edge | priority | adaptive-no-preempt | 42.57 | 45.86 | +7.73% | moderate (5-15%) |
| edge | priority | adaptive | 43.13 | 40.81 | -5.38% | moderate (5-15%) |
| edge | dag | kube-default | 37.47 | 52.17 | +39.23% | large (>15%) |
| edge | dag | legacy-v1 | 45.90 | 56.12 | +22.25% | large (>15%) |
| edge | dag | legacy-tuned | 60.71 | 57.63 | -5.07% | moderate (5-15%) |
| edge | dag | eft | 46.76 | 38.67 | -17.30% | large (>15%) |
| edge | dag | heft | 56.55 | 61.87 | +9.41% | moderate (5-15%) |
| edge | dag | heft-ra | 37.70 | 61.98 | +64.41% | large (>15%) |
| edge | dag | heft-ra-cap | 39.94 | 30.99 | -22.41% | large (>15%) |
| edge | dag | adaptive-no-preempt | 43.17 | 43.79 | +1.44% | small (<=5%) |
| edge | dag | adaptive | 34.95 | 34.38 | -1.64% | small (<=5%) |

Within-take makespan median CV is 7.08% for take one and 6.77% for take two; the median range-overlap fraction is 0.49. Take two was faster in 30/54 makespan cells and slower in 24/54. These are descriptive n=3 measures, not uncertainty intervals.

## Largest makespan drifts

| Profile / batch | Policy | Change | Take 1 CV | Take 2 CV | Range overlap | Geometric ratio |
|---|---|---|---|---|---|---|
| edge / dag | heft-ra | +64.41% | 27.73% | 26.73% | 0.91 | 1.174 |
| edge / dag | kube-default | +39.23% | 16.93% | 14.29% | 0.33 | 1.256 |
| balanced / dag | adaptive-no-preempt | -31.68% | 13.24% | 3.90% | 0.00 | 0.761 |
| balanced / dag | kube-default | +23.98% | 1.41% | 15.69% | 0.07 | 1.143 |
| edge / priority | heft-ra-cap | -22.43% | 15.81% | 2.36% | 0.13 | 0.848 |
| edge / dag | heft-ra-cap | -22.41% | 33.53% | 38.35% | 0.97 | 0.927 |
| edge / dag | legacy-v1 | +22.25% | 9.98% | 14.44% | 0.42 | 1.155 |
| edge / priority | kube-default | -20.02% | 10.90% | 2.80% | 0.00 | 0.825 |
| balanced / dag | adaptive | +18.31% | 8.15% | 6.75% | 0.42 | 1.109 |
| balanced / priority | legacy-tuned | +17.68% | 2.28% | 4.88% | 0.00 | 1.132 |
| edge / dag | eft | -17.30% | 21.58% | 28.07% | 0.48 | 0.823 |
| balanced / dag | heft-ra | -17.22% | 20.31% | 14.72% | 0.65 | 0.952 |

## Difference bins

| Metric | Small ≤5% | Moderate >5–15% | Large >15% |
|---|---|---|---|
| makespan_seconds | 22 | 17 | 15 |
| mean_response_seconds | 32 | 20 | 2 |
| p95_response_seconds | 20 | 18 | 16 |
| critical_response_seconds | 20 | 6 | 1 |

## Policy-rank stability

| Profile | Batch | Metric | Spearman | Take 1 best within 2% | Take 2 best within 2% |
|---|---|---|---|---|---|
| balanced | dag | makespan_seconds | 0.30 | heft, adaptive | legacy-v1 |
| balanced | dag | mean_response_seconds | 0.35 | heft, adaptive | legacy-v1, heft, heft-ra, adaptive-no-preempt |
| balanced | dag | p95_response_seconds | 0.30 | heft, adaptive | legacy-v1 |
| balanced | priority | makespan_seconds | 0.23 | kube-default, legacy-tuned, adaptive-no-preempt | adaptive-no-preempt |
| balanced | priority | mean_response_seconds | 0.62 | legacy-tuned | eft, adaptive-no-preempt |
| balanced | priority | p95_response_seconds | 0.23 | kube-default, legacy-tuned, adaptive-no-preempt | adaptive-no-preempt |
| balanced | priority | critical_response_seconds | 0.48 | legacy-tuned | adaptive-no-preempt |
| homogeneous | dag | makespan_seconds | -0.17 | legacy-tuned, heft | legacy-v1 |
| homogeneous | dag | mean_response_seconds | 0.17 | adaptive-no-preempt | heft-ra-cap |
| homogeneous | dag | p95_response_seconds | -0.17 | legacy-tuned, heft | legacy-v1 |
| homogeneous | priority | makespan_seconds | -0.25 | heft-ra-cap | legacy-v1, heft |
| homogeneous | priority | mean_response_seconds | 0.02 | heft-ra-cap | legacy-v1, heft |
| homogeneous | priority | p95_response_seconds | -0.25 | heft-ra-cap | legacy-v1, heft |
| homogeneous | priority | critical_response_seconds | 0.07 | legacy-tuned, heft-ra-cap | kube-default, heft, adaptive-no-preempt, adaptive |
| edge | dag | makespan_seconds | 0.37 | adaptive | heft-ra-cap |
| edge | dag | mean_response_seconds | 0.30 | heft-ra | heft-ra-cap |
| edge | dag | p95_response_seconds | 0.37 | adaptive | heft-ra-cap |
| edge | priority | makespan_seconds | 0.57 | heft, heft-ra | heft, heft-ra |
| edge | priority | mean_response_seconds | -0.47 | legacy-v1 | heft-ra-cap |
| edge | priority | p95_response_seconds | 0.47 | heft-ra | heft, heft-ra |
| edge | priority | critical_response_seconds | 0.82 | legacy-v1, eft | kube-default, legacy-v1, legacy-tuned, adaptive-no-preempt |

## Preemption repeatability

| Profile | Policy | Take 1 preemptions | Take 2 preemptions | Take 1 critical s | Take 2 critical s |
|---|---|---|---|---|---|
| balanced | adaptive | 19 | 18 | 13.11 | 13.35 |
| balanced | adaptive-no-preempt | 0 | 0 | 13.92 | 12.42 |
| homogeneous | adaptive | 0 | 0 | 14.45 | 12.91 |
| homogeneous | adaptive-no-preempt | 0 | 0 | 13.43 | 12.80 |
| edge | adaptive | 8 | 6 | 14.71 | 14.81 |
| edge | adaptive-no-preempt | 0 | 0 | 13.32 | 14.45 |

## Interpretation

Identical or tolerance-equivalent local simulation records support deterministic model reproducibility. Live variability is descriptive evidence from two runs with n=3 per policy cell, not a confidence interval. Pairing is by repetition within the identical seeded schedule; independent host conditions are assumed, not tested. CV and range overlap describe trial-to-trial dispersion and do not estimate between-session population variance. Rank reversals and large repeat changes are warnings that a single live winner is unstable on this host. Differences cannot be selectively rerun, filtered or retuned for this report; the first complete integrity-passing matrix from each take is retained.
