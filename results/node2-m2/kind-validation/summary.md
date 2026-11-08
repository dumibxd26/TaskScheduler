# Kind validation summary

Integrity: passed. same-host Kind worker containers with emulated speeds, slot capacities, and tc-netem links; descriptive, three repetitions per profile, batch, and policy.

## Pooled `priority` batch (median over trials)

| Policy | Trials | Makespan (s) | Mean response (s) | P95 response (s) | Critical (s) | Preemptions | Remote reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| heft-ra | 9 | 38.15 | 27.75 | 32.32 | 19.08 | 0 | 3.0 |
| legacy-v1 | 9 | 41.26 | 26.36 | 34.24 | 13.19 | 0 | 3.0 |
| adaptive-no-preempt | 9 | 42.57 | 28.30 | 35.55 | 13.43 | 0 | 3.0 |
| heft | 9 | 43.05 | 28.36 | 36.03 | 19.31 | 0 | 3.0 |
| adaptive | 9 | 43.13 | 28.32 | 43.13 | 14.45 | 27 | 4.0 |
| legacy-tuned | 9 | 45.70 | 28.59 | 38.68 | 13.49 | 0 | 3.0 |
| kube-default | 9 | 47.68 | 29.04 | 40.67 | 13.68 | 0 | 3.0 |
| heft-ra-cap | 9 | 49.84 | 30.17 | 42.82 | 18.60 | 0 | 3.0 |
| eft | 9 | 50.46 | 29.24 | 43.43 | 13.90 | 0 | 3.0 |

## Pooled `dag` batch (median over trials)

| Policy | Trials | Makespan (s) | Mean response (s) | P95 response (s) | Critical (s) | Preemptions | Remote reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| heft | 9 | 36.69 | 27.72 | 36.69 | n/a | 0 | 4.0 |
| adaptive | 9 | 37.26 | 27.49 | 37.26 | n/a | 0 | 5.0 |
| heft-ra | 9 | 39.21 | 26.07 | 39.21 | n/a | 0 | 4.0 |
| legacy-tuned | 9 | 39.93 | 29.54 | 39.93 | n/a | 0 | 4.0 |
| legacy-v1 | 9 | 41.09 | 29.88 | 41.09 | n/a | 0 | 6.0 |
| kube-default | 9 | 41.77 | 31.52 | 41.77 | n/a | 0 | 5.0 |
| adaptive-no-preempt | 9 | 42.36 | 29.17 | 42.35 | n/a | 0 | 5.0 |
| heft-ra-cap | 9 | 45.83 | 27.79 | 45.83 | n/a | 0 | 4.0 |
| eft | 9 | 46.66 | 30.23 | 46.65 | n/a | 0 | 6.0 |

## Per-profile medians

### balanced / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft | 35.40 | 27.72 | 29.62 | 22.60 |
| adaptive | 35.79 | 27.45 | 29.62 | 22.60 |
| legacy-tuned | 39.93 | 30.19 | 37.80 | 25.14 |
| legacy-v1 | 40.91 | 32.49 | 37.81 | 25.14 |
| kube-default | 43.06 | 31.59 | 31.57 | 24.58 |
| eft | 48.28 | 32.72 | 37.80 | 25.14 |
| heft-ra | 48.47 | 30.44 | 25.99 | 21.36 |
| adaptive-no-preempt | 56.72 | 31.91 | 29.62 | 22.60 |
| heft-ra-cap | 57.11 | 32.85 | 29.62 | 22.60 |

makespan_seconds: Spearman -0.25, MAPE 26.4%, live best adaptive, heft, twin best heft-ra.

mean_response_seconds: Spearman 0.31, MAPE 23.5%, live best adaptive, heft, twin best heft-ra.

### balanced / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| legacy-tuned | 50.43 | 32.15 | 42.98 | 28.35 |
| adaptive-no-preempt | 50.70 | 33.48 | 42.98 | 28.29 |
| kube-default | 51.03 | 34.56 | 42.98 | 28.35 |
| legacy-v1 | 51.53 | 32.80 | 42.98 | 28.35 |
| eft | 51.67 | 33.26 | 42.98 | 28.35 |
| heft-ra-cap | 52.04 | 39.12 | 47.10 | 33.84 |
| heft-ra | 52.89 | 39.20 | 47.10 | 33.84 |
| heft | 56.78 | 41.35 | 47.10 | 33.84 |
| adaptive | 67.12 | 34.32 | 54.28 | 24.44 |

makespan_seconds: Spearman 0.89, MAPE 15.1%, live best adaptive-no-preempt, kube-default, legacy-tuned, twin best adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1.

mean_response_seconds: Spearman 0.60, MAPE 16.4%, live best legacy-tuned, twin best adaptive.

### edge / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| adaptive | 34.95 | 27.49 | 25.70 | 17.56 |
| kube-default | 37.47 | 28.12 | 28.05 | 17.66 |
| heft-ra | 37.70 | 26.07 | 25.70 | 17.56 |
| heft-ra-cap | 39.94 | 26.66 | 22.14 | 17.31 |
| adaptive-no-preempt | 43.17 | 29.17 | 25.70 | 17.56 |
| legacy-v1 | 45.90 | 28.74 | 25.71 | 17.74 |
| eft | 46.76 | 30.23 | 25.70 | 19.32 |
| heft | 56.55 | 29.82 | 25.70 | 17.56 |
| legacy-tuned | 60.71 | 33.85 | 25.71 | 17.74 |

makespan_seconds: Spearman 0.10, MAPE 41.1%, live best adaptive, twin best heft-ra-cap.

mean_response_seconds: Spearman 0.66, MAPE 38.2%, live best heft-ra, twin best adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap.

### edge / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft-ra | 38.15 | 27.75 | 30.82 | 20.56 |
| heft | 38.69 | 28.36 | 30.82 | 20.56 |
| legacy-v1 | 41.26 | 26.36 | 30.82 | 19.72 |
| adaptive-no-preempt | 42.57 | 28.30 | 30.82 | 19.75 |
| adaptive | 43.13 | 28.32 | 50.46 | 20.13 |
| legacy-tuned | 45.70 | 28.59 | 30.82 | 19.72 |
| heft-ra-cap | 52.89 | 30.17 | 30.82 | 20.56 |
| kube-default | 53.16 | 29.04 | 30.82 | 19.74 |
| eft | 53.37 | 29.24 | 30.82 | 19.72 |

makespan_seconds: Spearman 0.27, MAPE 29.8%, live best heft, heft-ra, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

mean_response_seconds: Spearman 0.00, MAPE 29.5%, live best legacy-v1, twin best adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1.

### homogeneous / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| legacy-tuned | 35.53 | 26.24 | 25.66 | 18.79 |
| heft | 36.23 | 27.22 | 24.12 | 18.27 |
| legacy-v1 | 37.91 | 28.57 | 26.27 | 19.98 |
| adaptive-no-preempt | 38.34 | 25.32 | 24.12 | 18.27 |
| heft-ra | 39.21 | 25.93 | 24.12 | 18.27 |
| adaptive | 39.97 | 28.64 | 24.12 | 18.27 |
| eft | 40.14 | 28.40 | 25.67 | 19.32 |
| kube-default | 41.56 | 29.53 | 25.69 | 19.54 |
| heft-ra-cap | 45.12 | 27.73 | 24.12 | 18.40 |

makespan_seconds: Spearman -0.02, MAPE 36.4%, live best heft, legacy-tuned, twin best adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap.

mean_response_seconds: Spearman 0.57, MAPE 31.6%, live best adaptive-no-preempt, twin best adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap.

### homogeneous / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft-ra-cap | 34.39 | 19.43 | 32.34 | 16.39 |
| legacy-v1 | 35.12 | 20.48 | 32.34 | 16.33 |
| legacy-tuned | 35.74 | 20.80 | 32.34 | 16.33 |
| heft-ra | 36.21 | 20.85 | 32.34 | 16.44 |
| adaptive-no-preempt | 36.58 | 21.06 | 32.34 | 16.43 |
| adaptive | 37.64 | 21.64 | 39.34 | 18.54 |
| eft | 38.64 | 21.73 | 32.34 | 16.43 |
| heft | 39.96 | 21.85 | 32.34 | 16.44 |
| kube-default | 40.78 | 21.51 | 32.34 | 16.37 |

makespan_seconds: Spearman 0.14, MAPE 11.8%, live best heft-ra-cap, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

mean_response_seconds: Spearman 0.62, MAPE 20.9%, live best heft-ra-cap, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

## Twin agreement (original twin)

| Profile | Batch | Metric | Spearman | MAPE | Mean bias | Live best | Twin best |
|---|---|---|---:|---:|---:|---|---|
| balanced | dag | makespan_seconds | -0.25 | 26.4% | -26.4% | adaptive, heft | heft-ra |
| balanced | dag | mean_response_seconds | 0.31 | 23.5% | -23.5% | adaptive, heft | heft-ra |
| balanced | priority | makespan_seconds | 0.89 | 15.1% | -15.1% | adaptive-no-preempt, kube-default, legacy-tuned | adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1 |
| balanced | priority | mean_response_seconds | 0.60 | 16.4% | -16.4% | legacy-tuned | adaptive |
| edge | dag | makespan_seconds | 0.10 | 41.1% | -41.1% | adaptive | heft-ra-cap |
| edge | dag | mean_response_seconds | 0.66 | 38.2% | -38.2% | heft-ra | adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap |
| edge | priority | makespan_seconds | 0.27 | 29.8% | -26.0% | heft, heft-ra | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |
| edge | priority | mean_response_seconds | 0.00 | 29.5% | -29.5% | legacy-v1 | adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1 |
| homogeneous | dag | makespan_seconds | -0.02 | 36.4% | -36.4% | heft, legacy-tuned | adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap |
| homogeneous | dag | mean_response_seconds | 0.57 | 31.6% | -31.6% | adaptive-no-preempt | adaptive, adaptive-no-preempt, heft, heft-ra, heft-ra-cap |
| homogeneous | priority | makespan_seconds | 0.14 | 11.8% | -10.8% | heft-ra-cap | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |
| homogeneous | priority | mean_response_seconds | 0.62 | 20.9% | -20.9% | heft-ra-cap | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |

## Paired contrasts (ratio policy / baseline, matched trials)

| Batch | Policy vs baseline | Metric | Pairs | Mean ratio | 95% bootstrap CI | Wins / losses |
|---|---|---|---:|---:|---|---:|
| dag | heft vs kube-default | makespan_seconds | 9 | 1.062 | 0.909-1.251 | 4 / 4 |
| dag | heft vs kube-default | mean_response_seconds | 9 | 0.936 | 0.889-0.990 | 6 / 2 |
| dag | heft vs kube-default | p95_response_seconds | 9 | 1.062 | 0.909-1.251 | 4 / 4 |
| dag | heft-ra vs heft | makespan_seconds | 9 | 0.997 | 0.851-1.189 | 6 / 2 |
| dag | heft-ra vs heft | mean_response_seconds | 9 | 0.972 | 0.892-1.057 | 6 / 3 |
| dag | heft-ra vs heft | p95_response_seconds | 9 | 0.997 | 0.851-1.189 | 6 / 2 |
| dag | heft-ra-cap vs heft | makespan_seconds | 9 | 1.135 | 0.926-1.346 | 3 / 6 |
| dag | heft-ra-cap vs heft | mean_response_seconds | 9 | 1.042 | 0.972-1.110 | 3 / 5 |
| dag | heft-ra-cap vs heft | p95_response_seconds | 9 | 1.135 | 0.926-1.346 | 3 / 6 |
| dag | heft-ra-cap vs heft-ra | makespan_seconds | 9 | 1.157 | 0.988-1.366 | 2 / 7 |
| dag | heft-ra-cap vs heft-ra | mean_response_seconds | 9 | 1.081 | 1.021-1.155 | 1 / 6 |
| dag | heft-ra-cap vs heft-ra | p95_response_seconds | 9 | 1.157 | 0.988-1.366 | 2 / 7 |
| dag | heft vs eft | makespan_seconds | 9 | 0.953 | 0.796-1.141 | 6 / 3 |
| dag | heft vs eft | mean_response_seconds | 9 | 0.921 | 0.855-0.989 | 6 / 2 |
| dag | heft vs eft | p95_response_seconds | 9 | 0.953 | 0.796-1.141 | 6 / 3 |
| dag | legacy-tuned vs legacy-v1 | makespan_seconds | 9 | 1.002 | 0.894-1.116 | 6 / 3 |
| dag | legacy-tuned vs legacy-v1 | mean_response_seconds | 9 | 0.990 | 0.908-1.087 | 6 / 3 |
| dag | legacy-tuned vs legacy-v1 | p95_response_seconds | 9 | 1.002 | 0.894-1.116 | 6 / 3 |
| dag | adaptive vs heft | makespan_seconds | 9 | 0.976 | 0.835-1.096 | 4 / 5 |
| dag | adaptive vs heft | mean_response_seconds | 9 | 1.043 | 0.948-1.159 | 4 / 4 |
| dag | adaptive vs heft | p95_response_seconds | 9 | 0.976 | 0.835-1.096 | 4 / 5 |
| priority | adaptive vs adaptive-no-preempt | makespan_seconds | 9 | 1.117 | 1.000-1.227 | 2 / 6 |
| priority | adaptive vs adaptive-no-preempt | mean_response_seconds | 9 | 1.011 | 0.966-1.053 | 4 / 4 |
| priority | adaptive vs adaptive-no-preempt | p95_response_seconds | 9 | 1.234 | 1.082-1.387 | 2 / 7 |
| priority | adaptive vs adaptive-no-preempt | critical_response_seconds | 9 | 1.015 | 0.914-1.101 | 2 / 6 |
| priority | heft vs kube-default | makespan_seconds | 9 | 0.984 | 0.898-1.071 | 6 / 3 |
| priority | heft vs kube-default | mean_response_seconds | 9 | 1.071 | 1.013-1.132 | 2 / 6 |
| priority | heft vs kube-default | p95_response_seconds | 9 | 0.993 | 0.901-1.092 | 6 / 3 |
| priority | heft vs kube-default | critical_response_seconds | 9 | 1.543 | 1.226-1.882 | 1 / 8 |
| priority | heft-ra vs heft | makespan_seconds | 9 | 0.927 | 0.849-1.010 | 7 / 1 |
| priority | heft-ra vs heft | mean_response_seconds | 9 | 0.962 | 0.918-1.006 | 6 / 3 |
| priority | heft-ra vs heft | p95_response_seconds | 9 | 0.917 | 0.832-1.010 | 7 / 2 |
| priority | heft-ra vs heft | critical_response_seconds | 9 | 1.004 | 0.972-1.040 | 5 / 4 |
| priority | heft-ra-cap vs heft | makespan_seconds | 9 | 0.980 | 0.892-1.094 | 6 / 3 |
| priority | heft-ra-cap vs heft | mean_response_seconds | 9 | 0.971 | 0.933-1.008 | 4 / 2 |
| priority | heft-ra-cap vs heft | p95_response_seconds | 9 | 0.970 | 0.873-1.089 | 5 / 3 |
| priority | heft-ra-cap vs heft | critical_response_seconds | 9 | 1.006 | 0.954-1.065 | 3 / 3 |
| priority | heft-ra-cap vs heft-ra | makespan_seconds | 9 | 1.070 | 0.958-1.211 | 5 / 3 |
| priority | heft-ra-cap vs heft-ra | mean_response_seconds | 9 | 1.013 | 0.965-1.067 | 5 / 4 |
| priority | heft-ra-cap vs heft-ra | p95_response_seconds | 9 | 1.073 | 0.951-1.225 | 5 / 3 |
| priority | heft-ra-cap vs heft-ra | critical_response_seconds | 9 | 1.005 | 0.949-1.075 | 5 / 2 |
| priority | legacy-tuned vs legacy-v1 | makespan_seconds | 9 | 0.992 | 0.916-1.057 | 3 / 4 |
| priority | legacy-tuned vs legacy-v1 | mean_response_seconds | 9 | 0.997 | 0.951-1.041 | 4 / 3 |
| priority | legacy-tuned vs legacy-v1 | p95_response_seconds | 9 | 0.996 | 0.913-1.069 | 3 / 4 |
| priority | legacy-tuned vs legacy-v1 | critical_response_seconds | 9 | 1.007 | 0.950-1.072 | 6 / 3 |
