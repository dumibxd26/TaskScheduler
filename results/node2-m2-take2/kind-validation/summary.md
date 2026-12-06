# Kind validation summary

Integrity: passed. same-host Kind worker containers with emulated speeds, slot capacities, and tc-netem links; descriptive, three repetitions per profile, batch, and policy.

## Pooled `priority` batch (median over trials)

| Policy | Trials | Makespan (s) | Mean response (s) | P95 response (s) | Critical (s) | Preemptions | Remote reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| heft-ra | 9 | 38.93 | 28.14 | 33.26 | 18.89 | 0 | 4.0 |
| heft-ra-cap | 9 | 41.03 | 27.04 | 34.02 | 18.38 | 0 | 3.0 |
| heft | 9 | 41.08 | 28.09 | 34.07 | 19.34 | 0 | 3.0 |
| adaptive | 9 | 41.59 | 27.77 | 40.81 | 13.90 | 24 | 3.0 |
| kube-default | 9 | 42.52 | 27.68 | 35.50 | 13.68 | 0 | 3.0 |
| legacy-v1 | 9 | 45.79 | 29.13 | 38.78 | 13.31 | 0 | 2.0 |
| adaptive-no-preempt | 9 | 45.86 | 28.82 | 38.83 | 12.80 | 0 | 3.0 |
| eft | 9 | 47.31 | 29.87 | 40.30 | 14.33 | 0 | 3.0 |
| legacy-tuned | 9 | 47.82 | 28.07 | 40.80 | 14.26 | 0 | 2.0 |

## Pooled `dag` batch (median over trials)

| Policy | Trials | Makespan (s) | Mean response (s) | P95 response (s) | Critical (s) | Preemptions | Remote reads |
|---|---:|---:|---:|---:|---:|---:|---:|
| adaptive | 9 | 37.58 | 28.99 | 37.57 | n/a | 0 | 5.0 |
| eft | 9 | 38.75 | 29.40 | 38.75 | n/a | 0 | 5.0 |
| legacy-tuned | 9 | 38.82 | 28.64 | 38.81 | n/a | 0 | 4.0 |
| adaptive-no-preempt | 9 | 39.88 | 28.36 | 39.88 | n/a | 0 | 4.0 |
| legacy-v1 | 9 | 40.55 | 28.84 | 40.54 | n/a | 0 | 6.0 |
| heft-ra | 9 | 41.43 | 27.87 | 41.43 | n/a | 0 | 3.0 |
| heft | 9 | 41.82 | 28.58 | 41.81 | n/a | 0 | 4.0 |
| kube-default | 9 | 43.88 | 31.76 | 43.87 | n/a | 0 | 5.0 |
| heft-ra-cap | 9 | 47.66 | 28.38 | 47.66 | n/a | 0 | 4.0 |

## Per-profile medians

### balanced / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| legacy-v1 | 37.31 | 28.84 | 31.53 | 21.95 |
| adaptive-no-preempt | 38.75 | 28.53 | 28.08 | 22.05 |
| legacy-tuned | 38.82 | 30.64 | 31.53 | 21.95 |
| heft | 39.39 | 28.61 | 28.08 | 22.05 |
| heft-ra | 40.12 | 28.83 | 24.34 | 20.94 |
| adaptive | 42.34 | 30.43 | 28.08 | 22.05 |
| eft | 45.50 | 32.05 | 31.53 | 21.95 |
| kube-default | 53.39 | 35.94 | 29.44 | 22.87 |
| heft-ra-cap | 56.44 | 32.07 | 28.08 | 22.05 |

makespan_seconds: Spearman -0.19, MAPE 32.2%, live best legacy-v1, twin best heft-ra.

mean_response_seconds: Spearman 0.29, MAPE 28.0%, live best adaptive-no-preempt, heft, heft-ra, legacy-v1, twin best heft-ra.

### balanced / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| adaptive-no-preempt | 48.53 | 32.09 | 39.05 | 26.99 |
| eft | 51.18 | 32.44 | 40.06 | 27.03 |
| heft-ra-cap | 51.27 | 39.68 | 46.25 | 32.06 |
| legacy-v1 | 51.43 | 32.98 | 40.06 | 27.03 |
| heft-ra | 51.94 | 37.87 | 46.25 | 32.06 |
| heft | 53.75 | 38.96 | 46.25 | 32.06 |
| kube-default | 56.72 | 34.36 | 41.03 | 27.15 |
| legacy-tuned | 59.35 | 36.33 | 40.06 | 27.03 |
| adaptive | 70.21 | 35.84 | 53.44 | 23.27 |

makespan_seconds: Spearman 0.55, MAPE 20.2%, live best adaptive-no-preempt, twin best adaptive-no-preempt.

mean_response_seconds: Spearman 0.72, MAPE 20.5%, live best adaptive-no-preempt, eft, twin best adaptive.

### edge / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft-ra-cap | 30.99 | 24.15 | 26.63 | 17.87 |
| adaptive | 34.38 | 27.04 | 26.63 | 18.67 |
| eft | 38.67 | 27.91 | 23.92 | 20.85 |
| adaptive-no-preempt | 43.79 | 29.49 | 26.63 | 18.67 |
| kube-default | 52.17 | 35.79 | 27.10 | 19.84 |
| legacy-v1 | 56.12 | 36.40 | 23.14 | 19.39 |
| legacy-tuned | 57.63 | 33.44 | 23.14 | 19.39 |
| heft | 61.87 | 31.92 | 26.63 | 18.67 |
| heft-ra | 61.98 | 29.54 | 26.63 | 18.67 |

makespan_seconds: Spearman -0.14, MAPE 43.8%, live best heft-ra-cap, twin best legacy-tuned, legacy-v1.

mean_response_seconds: Spearman 0.53, MAPE 36.7%, live best heft-ra-cap, twin best heft-ra-cap.

### edge / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft | 38.51 | 28.09 | 31.40 | 21.07 |
| heft-ra | 38.93 | 28.14 | 31.40 | 21.07 |
| adaptive | 40.81 | 27.77 | 57.45 | 23.39 |
| heft-ra-cap | 41.03 | 27.04 | 31.40 | 21.07 |
| kube-default | 42.52 | 27.68 | 31.49 | 20.26 |
| legacy-v1 | 45.79 | 29.13 | 31.39 | 20.24 |
| adaptive-no-preempt | 45.86 | 28.82 | 31.38 | 20.24 |
| eft | 47.31 | 29.87 | 31.39 | 20.24 |
| legacy-tuned | 47.82 | 28.07 | 31.39 | 20.24 |

makespan_seconds: Spearman -0.69, MAPE 28.8%, live best heft, heft-ra, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

mean_response_seconds: Spearman -0.59, MAPE 26.1%, live best heft-ra-cap, twin best adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1.

### homogeneous / dag

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| legacy-v1 | 35.43 | 27.67 | 19.82 | 16.67 |
| adaptive | 37.56 | 25.71 | 21.44 | 17.00 |
| heft-ra-cap | 38.24 | 24.47 | 18.94 | 16.27 |
| legacy-tuned | 38.30 | 27.60 | 19.30 | 16.54 |
| eft | 38.39 | 25.91 | 24.81 | 18.57 |
| kube-default | 39.79 | 28.34 | 20.11 | 16.93 |
| adaptive-no-preempt | 39.88 | 26.44 | 21.44 | 17.00 |
| heft-ra | 41.43 | 26.24 | 21.44 | 17.00 |
| heft | 41.68 | 25.41 | 21.44 | 17.00 |

makespan_seconds: Spearman 0.47, MAPE 46.1%, live best legacy-v1, twin best heft-ra-cap, legacy-tuned.

mean_response_seconds: Spearman -0.17, MAPE 35.5%, live best heft-ra-cap, twin best heft-ra-cap, legacy-tuned.

### homogeneous / priority

| Policy | Makespan (s) | Mean response (s) | Twin makespan (s) | Twin mean response (s) |
|---|---:|---:|---:|---:|
| heft | 34.84 | 19.70 | 29.77 | 15.42 |
| legacy-v1 | 35.36 | 20.07 | 29.77 | 15.31 |
| legacy-tuned | 36.22 | 21.05 | 29.77 | 15.31 |
| kube-default | 36.36 | 20.21 | 29.77 | 15.36 |
| heft-ra | 36.67 | 20.87 | 29.77 | 15.42 |
| eft | 36.83 | 21.56 | 29.77 | 15.42 |
| adaptive | 36.96 | 20.75 | 36.77 | 17.03 |
| adaptive-no-preempt | 37.27 | 20.65 | 29.77 | 15.42 |
| heft-ra-cap | 39.66 | 20.38 | 29.77 | 15.31 |

makespan_seconds: Spearman 0.27, MAPE 16.7%, live best heft, legacy-v1, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

mean_response_seconds: Spearman 0.10, MAPE 24.4%, live best heft, legacy-v1, twin best adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1.

## Twin agreement (original twin)

| Profile | Batch | Metric | Spearman | MAPE | Mean bias | Live best | Twin best |
|---|---|---|---:|---:|---:|---|---|
| balanced | dag | makespan_seconds | -0.19 | 32.2% | -32.2% | legacy-v1 | heft-ra |
| balanced | dag | mean_response_seconds | 0.29 | 28.0% | -28.0% | adaptive-no-preempt, heft, heft-ra, legacy-v1 | heft-ra |
| balanced | priority | makespan_seconds | 0.55 | 20.2% | -20.2% | adaptive-no-preempt | adaptive-no-preempt |
| balanced | priority | mean_response_seconds | 0.72 | 20.5% | -20.5% | adaptive-no-preempt, eft | adaptive |
| edge | dag | makespan_seconds | -0.14 | 43.8% | -43.8% | heft-ra-cap | legacy-tuned, legacy-v1 |
| edge | dag | mean_response_seconds | 0.53 | 36.7% | -36.7% | heft-ra-cap | heft-ra-cap |
| edge | priority | makespan_seconds | -0.69 | 28.8% | -19.7% | heft, heft-ra | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |
| edge | priority | mean_response_seconds | -0.59 | 26.1% | -26.1% | heft-ra-cap | adaptive-no-preempt, eft, kube-default, legacy-tuned, legacy-v1 |
| homogeneous | dag | makespan_seconds | 0.47 | 46.1% | -46.1% | legacy-v1 | heft-ra-cap, legacy-tuned |
| homogeneous | dag | mean_response_seconds | -0.17 | 35.5% | -35.5% | heft-ra-cap | heft-ra-cap, legacy-tuned |
| homogeneous | priority | makespan_seconds | 0.27 | 16.7% | -16.7% | heft, legacy-v1 | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |
| homogeneous | priority | mean_response_seconds | 0.10 | 24.4% | -24.4% | heft, legacy-v1 | adaptive-no-preempt, eft, heft, heft-ra, heft-ra-cap, kube-default, legacy-tuned, legacy-v1 |

## Paired contrasts (ratio policy / baseline, matched trials)

| Batch | Policy vs baseline | Metric | Pairs | Mean ratio | 95% bootstrap CI | Wins / losses |
|---|---|---|---:|---:|---|---:|
| dag | heft vs kube-default | makespan_seconds | 9 | 0.955 | 0.834-1.068 | 4 / 4 |
| dag | heft vs kube-default | mean_response_seconds | 9 | 0.865 | 0.821-0.908 | 9 / 0 |
| dag | heft vs kube-default | p95_response_seconds | 9 | 0.955 | 0.834-1.068 | 4 / 4 |
| dag | heft-ra vs heft | makespan_seconds | 9 | 1.049 | 0.817-1.286 | 4 / 4 |
| dag | heft-ra vs heft | mean_response_seconds | 9 | 0.996 | 0.900-1.094 | 5 / 4 |
| dag | heft-ra vs heft | p95_response_seconds | 9 | 1.049 | 0.817-1.286 | 4 / 4 |
| dag | heft-ra-cap vs heft | makespan_seconds | 9 | 1.106 | 0.843-1.347 | 3 / 6 |
| dag | heft-ra-cap vs heft | mean_response_seconds | 9 | 1.011 | 0.900-1.117 | 4 / 5 |
| dag | heft-ra-cap vs heft | p95_response_seconds | 9 | 1.106 | 0.843-1.347 | 3 / 6 |
| dag | heft-ra-cap vs heft-ra | makespan_seconds | 9 | 1.086 | 0.883-1.270 | 3 / 6 |
| dag | heft-ra-cap vs heft-ra | mean_response_seconds | 9 | 1.020 | 0.928-1.099 | 3 / 5 |
| dag | heft-ra-cap vs heft-ra | p95_response_seconds | 9 | 1.086 | 0.883-1.270 | 3 / 6 |
| dag | heft vs eft | makespan_seconds | 9 | 1.060 | 0.879-1.278 | 3 / 5 |
| dag | heft vs eft | mean_response_seconds | 9 | 0.967 | 0.865-1.074 | 6 / 3 |
| dag | heft vs eft | p95_response_seconds | 9 | 1.060 | 0.879-1.278 | 3 / 5 |
| dag | legacy-tuned vs legacy-v1 | makespan_seconds | 9 | 1.048 | 0.911-1.194 | 3 / 6 |
| dag | legacy-tuned vs legacy-v1 | mean_response_seconds | 9 | 1.031 | 0.929-1.137 | 5 / 4 |
| dag | legacy-tuned vs legacy-v1 | p95_response_seconds | 9 | 1.048 | 0.911-1.194 | 3 / 6 |
| dag | adaptive vs heft | makespan_seconds | 9 | 0.926 | 0.769-1.100 | 6 / 3 |
| dag | adaptive vs heft | mean_response_seconds | 9 | 0.996 | 0.917-1.083 | 5 / 4 |
| dag | adaptive vs heft | p95_response_seconds | 9 | 0.926 | 0.769-1.100 | 6 / 3 |
| priority | adaptive vs adaptive-no-preempt | makespan_seconds | 9 | 1.137 | 0.997-1.287 | 3 / 5 |
| priority | adaptive vs adaptive-no-preempt | mean_response_seconds | 9 | 1.033 | 0.977-1.086 | 3 / 5 |
| priority | adaptive vs adaptive-no-preempt | p95_response_seconds | 9 | 1.274 | 1.085-1.484 | 1 / 7 |
| priority | adaptive vs adaptive-no-preempt | critical_response_seconds | 9 | 1.053 | 0.998-1.099 | 1 / 8 |
| priority | heft vs kube-default | makespan_seconds | 9 | 0.977 | 0.931-1.030 | 6 / 2 |
| priority | heft vs kube-default | mean_response_seconds | 9 | 1.044 | 0.986-1.090 | 2 / 6 |
| priority | heft vs kube-default | p95_response_seconds | 9 | 0.982 | 0.927-1.043 | 6 / 2 |
| priority | heft vs kube-default | critical_response_seconds | 9 | 1.518 | 1.207-1.857 | 1 / 7 |
| priority | heft-ra vs heft | makespan_seconds | 9 | 0.995 | 0.946-1.040 | 3 / 6 |
| priority | heft-ra vs heft | mean_response_seconds | 9 | 0.989 | 0.948-1.022 | 2 / 3 |
| priority | heft-ra vs heft | p95_response_seconds | 9 | 0.995 | 0.937-1.048 | 3 / 5 |
| priority | heft-ra vs heft | critical_response_seconds | 9 | 1.009 | 0.957-1.060 | 4 / 5 |
| priority | heft-ra-cap vs heft | makespan_seconds | 9 | 1.006 | 0.945-1.062 | 4 / 5 |
| priority | heft-ra-cap vs heft | mean_response_seconds | 9 | 1.000 | 0.965-1.042 | 5 / 4 |
| priority | heft-ra-cap vs heft | p95_response_seconds | 9 | 1.004 | 0.942-1.064 | 4 / 5 |
| priority | heft-ra-cap vs heft | critical_response_seconds | 9 | 0.997 | 0.957-1.043 | 5 / 3 |
| priority | heft-ra-cap vs heft-ra | makespan_seconds | 9 | 1.013 | 0.968-1.052 | 3 / 5 |
| priority | heft-ra-cap vs heft-ra | mean_response_seconds | 9 | 1.013 | 0.984-1.042 | 3 / 6 |
| priority | heft-ra-cap vs heft-ra | p95_response_seconds | 9 | 1.012 | 0.963-1.053 | 3 / 5 |
| priority | heft-ra-cap vs heft-ra | critical_response_seconds | 9 | 0.992 | 0.935-1.040 | 3 / 4 |
| priority | legacy-tuned vs legacy-v1 | makespan_seconds | 9 | 1.052 | 0.955-1.124 | 2 / 7 |
| priority | legacy-tuned vs legacy-v1 | mean_response_seconds | 9 | 1.038 | 0.991-1.080 | 2 / 7 |
| priority | legacy-tuned vs legacy-v1 | p95_response_seconds | 9 | 1.063 | 0.957-1.142 | 2 / 7 |
| priority | legacy-tuned vs legacy-v1 | critical_response_seconds | 9 | 1.038 | 1.005-1.070 | 2 / 6 |
