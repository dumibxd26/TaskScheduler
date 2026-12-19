# Node2 versus i5 — full live response-time comparison

This companion to [COMPARISON.md](COMPARISON.md) reports every response metric, not only makespan. Each cell is the median of three trials with min–max range. Negative deltas mean lower latency on M2. Practical small/moderate/large bins are descriptive, not significance or equivalence tests. All global-host and 7 GB Docker caveats from [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md) apply.

## balanced / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 34.61 [33.82–35.86] | 35.94 [29.12–37.18] | +3.85% | small (<=5%) |
| kube-default | p95_response_seconds | 45.85 [43.50–48.64] | 53.39 [38.60–56.32] | +16.44% | large (>15%) |
| legacy-v1 | mean_response_seconds | 32.32 [31.34–34.62] | 28.84 [27.57–30.05] | -10.78% | moderate (5-15%) |
| legacy-v1 | p95_response_seconds | 42.51 [41.71–45.43] | 37.31 [35.02–40.54] | -12.24% | moderate (5-15%) |
| legacy-tuned | mean_response_seconds | 35.86 [34.62–39.21] | 30.64 [28.64–32.16] | -14.56% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 47.55 [47.08–52.71] | 38.81 [38.64–39.18] | -18.38% | large (>15%) |
| eft | mean_response_seconds | 34.53 [33.36–37.48] | 32.05 [30.30–35.27] | -7.19% | moderate (5-15%) |
| eft | p95_response_seconds | 46.50 [43.86–51.30] | 45.49 [38.75–52.49] | -2.16% | small (<=5%) |
| heft | mean_response_seconds | 37.25 [34.59–48.22] | 28.61 [28.58–31.37] | -23.19% | large (>15%) |
| heft | p95_response_seconds | 45.94 [42.85–57.42] | 39.39 [36.69–49.23] | -14.27% | moderate (5-15%) |
| heft-ra | mean_response_seconds | 32.90 [28.55–33.68] | 28.83 [27.87–32.30] | -12.36% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 40.02 [33.88–43.23] | 40.12 [37.71–52.30] | +0.26% | small (<=5%) |
| heft-ra-cap | mean_response_seconds | 30.29 [30.12–31.19] | 32.07 [30.63–32.31] | +5.88% | moderate (5-15%) |
| heft-ra-cap | p95_response_seconds | 35.86 [34.73–36.31] | 56.44 [50.78–57.91] | +57.37% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 31.20 [30.86–37.08] | 28.53 [28.36–29.98] | -8.56% | moderate (5-15%) |
| adaptive-no-preempt | p95_response_seconds | 39.20 [35.95–48.22] | 38.74 [37.82–41.43] | -1.16% | small (<=5%) |
| adaptive | mean_response_seconds | 33.00 [31.52–34.09] | 30.43 [29.26–30.76] | -7.79% | moderate (5-15%) |
| adaptive | p95_response_seconds | 43.44 [41.45–46.41] | 42.34 [37.57–44.20] | -2.55% | small (<=5%) |

## balanced / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 40.58 [39.89–40.83] | 34.36 [34.19–37.70] | -15.33% | large (>15%) |
| kube-default | p95_response_seconds | 52.34 [50.84–54.97] | 49.70 [44.88–52.95] | -5.06% | moderate (5-15%) |
| kube-default | critical_response_seconds | 19.29 [18.10–21.07] | 13.68 [12.84–15.80] | -29.06% | large (>15%) |
| legacy-v1 | mean_response_seconds | 42.28 [38.73–43.49] | 32.98 [31.10–34.14] | -21.99% | large (>15%) |
| legacy-v1 | p95_response_seconds | 54.49 [49.63–58.19] | 44.42 [41.29–44.51] | -18.47% | large (>15%) |
| legacy-v1 | critical_response_seconds | 20.13 [18.57–21.01] | 13.21 [12.21–14.74] | -34.40% | large (>15%) |
| legacy-tuned | mean_response_seconds | 40.13 [37.51–44.81] | 36.33 [32.06–37.52] | -9.46% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 52.56 [48.30–60.14] | 52.33 [46.61–52.78] | -0.44% | small (<=5%) |
| legacy-tuned | critical_response_seconds | 18.74 [17.34–21.08] | 14.79 [11.99–15.71] | -21.06% | large (>15%) |
| eft | mean_response_seconds | 38.10 [37.88–41.64] | 32.44 [32.19–36.53] | -14.85% | moderate (5-15%) |
| eft | p95_response_seconds | 48.89 [48.42–56.70] | 44.16 [41.97–51.51] | -9.67% | moderate (5-15%) |
| eft | critical_response_seconds | 17.92 [17.19–19.76] | 13.07 [12.89–15.62] | -27.08% | large (>15%) |
| heft | mean_response_seconds | 45.43 [40.01–55.57] | 38.96 [37.79–40.91] | -14.23% | moderate (5-15%) |
| heft | p95_response_seconds | 50.67 [46.24–65.25] | 46.72 [42.88–50.18] | -7.80% | moderate (5-15%) |
| heft | critical_response_seconds | 36.08 [28.34–44.04] | 29.45 [29.03–30.80] | -18.36% | large (>15%) |
| heft-ra | mean_response_seconds | 43.87 [43.70–47.81] | 37.87 [36.65–39.27] | -13.68% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 52.34 [50.42–53.36] | 44.92 [43.90–52.13] | -14.17% | moderate (5-15%) |
| heft-ra | critical_response_seconds | 36.66 [33.27–39.26] | 29.38 [28.89–30.08] | -19.86% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 47.05 [45.77–47.81] | 39.68 [37.68–40.00] | -15.65% | large (>15%) |
| heft-ra-cap | p95_response_seconds | 55.75 [51.99–56.14] | 44.26 [43.96–45.72] | -20.62% | large (>15%) |
| heft-ra-cap | critical_response_seconds | 35.16 [34.19–36.17] | 30.15 [28.72–30.67] | -14.24% | moderate (5-15%) |
| adaptive-no-preempt | mean_response_seconds | 42.62 [38.12–45.10] | 32.09 [30.99–32.55] | -24.69% | large (>15%) |
| adaptive-no-preempt | p95_response_seconds | 54.17 [48.36–58.53] | 41.52 [39.99–42.16] | -23.34% | large (>15%) |
| adaptive-no-preempt | critical_response_seconds | 20.48 [17.05–21.57] | 12.42 [11.90–13.21] | -39.33% | large (>15%) |
| adaptive | mean_response_seconds | 40.84 [38.72–42.57] | 35.84 [33.85–38.10] | -12.23% | moderate (5-15%) |
| adaptive | p95_response_seconds | 81.63 [81.36–83.44] | 70.21 [66.03–72.70] | -14.00% | moderate (5-15%) |
| adaptive | critical_response_seconds | 12.32 [12.15–16.55] | 13.35 [12.92–14.01] | +8.36% | moderate (5-15%) |

## homogeneous / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 25.57 [25.18–26.43] | 28.34 [27.73–31.76] | +10.83% | moderate (5-15%) |
| kube-default | p95_response_seconds | 35.15 [34.65–35.33] | 39.79 [36.86–41.54] | +13.22% | moderate (5-15%) |
| legacy-v1 | mean_response_seconds | 25.01 [24.87–25.06] | 27.67 [21.29–28.56] | +10.63% | moderate (5-15%) |
| legacy-v1 | p95_response_seconds | 34.33 [33.87–34.69] | 35.43 [31.11–41.52] | +3.18% | small (<=5%) |
| legacy-tuned | mean_response_seconds | 25.62 [25.21–26.79] | 27.60 [25.95–27.64] | +7.73% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 34.57 [33.46–35.15] | 38.30 [36.35–38.55] | +10.77% | moderate (5-15%) |
| eft | mean_response_seconds | 25.49 [25.45–27.97] | 25.91 [24.44–29.40] | +1.65% | small (<=5%) |
| eft | p95_response_seconds | 34.18 [33.97–37.26] | 38.38 [35.44–42.79] | +12.31% | moderate (5-15%) |
| heft | mean_response_seconds | 24.94 [24.64–27.05] | 25.41 [20.69–27.79] | +1.89% | small (<=5%) |
| heft | p95_response_seconds | 28.85 [28.70–33.14] | 41.68 [25.84–43.89] | +44.44% | large (>15%) |
| heft-ra | mean_response_seconds | 24.62 [24.15–24.65] | 26.24 [21.00–26.80] | +6.57% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 28.31 [27.36–28.37] | 41.43 [25.50–44.24] | +46.33% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 25.16 [25.00–25.68] | 24.47 [24.30–28.38] | -2.74% | small (<=5%) |
| heft-ra-cap | p95_response_seconds | 29.71 [28.30–33.20] | 38.24 [38.18–47.66] | +28.73% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 27.44 [27.18–27.65] | 26.44 [23.07–28.22] | -3.67% | small (<=5%) |
| adaptive-no-preempt | p95_response_seconds | 36.57 [36.19–38.91] | 39.88 [30.06–43.92] | +9.04% | moderate (5-15%) |
| adaptive | mean_response_seconds | 26.56 [25.18–27.87] | 25.71 [25.16–29.49] | -3.19% | small (<=5%) |
| adaptive | p95_response_seconds | 36.39 [29.51–36.93] | 37.56 [36.01–41.26] | +3.21% | small (<=5%) |

## homogeneous / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 23.88 [23.19–24.27] | 20.21 [20.01–22.34] | -15.36% | large (>15%) |
| kube-default | p95_response_seconds | 33.22 [32.69–35.29] | 29.34 [27.86–31.98] | -11.67% | moderate (5-15%) |
| kube-default | critical_response_seconds | 16.21 [14.97–16.25] | 12.82 [12.29–14.40] | -20.90% | large (>15%) |
| legacy-v1 | mean_response_seconds | 24.32 [24.22–24.54] | 20.07 [19.31–21.01] | -17.48% | large (>15%) |
| legacy-v1 | p95_response_seconds | 33.43 [33.29–33.85] | 28.35 [28.24–29.14] | -15.19% | large (>15%) |
| legacy-v1 | critical_response_seconds | 16.59 [16.49–17.13] | 13.31 [12.33–14.13] | -19.75% | large (>15%) |
| legacy-tuned | mean_response_seconds | 24.03 [23.91–27.38] | 21.05 [20.50–21.65] | -12.41% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 34.49 [33.78–37.58] | 29.22 [28.58–30.94] | -15.28% | large (>15%) |
| legacy-tuned | critical_response_seconds | 16.32 [15.76–18.83] | 13.46 [12.98–14.26] | -17.53% | large (>15%) |
| eft | mean_response_seconds | 24.55 [24.37–25.62] | 21.56 [20.01–22.54] | -12.17% | moderate (5-15%) |
| eft | p95_response_seconds | 35.25 [34.18–36.35] | 29.80 [28.74–31.33] | -15.47% | large (>15%) |
| eft | critical_response_seconds | 16.26 [16.23–17.41] | 14.33 [12.81–14.37] | -11.82% | moderate (5-15%) |
| heft | mean_response_seconds | 24.74 [23.87–25.24] | 19.70 [19.22–21.08] | -20.37% | large (>15%) |
| heft | p95_response_seconds | 33.11 [32.87–34.58] | 27.83 [26.72–34.07] | -15.96% | large (>15%) |
| heft | critical_response_seconds | 17.24 [16.98–18.66] | 12.95 [12.70–13.01] | -24.90% | large (>15%) |
| heft-ra | mean_response_seconds | 23.89 [23.65–24.93] | 20.87 [19.45–21.07] | -12.65% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 34.41 [33.57–34.42] | 29.65 [28.05–30.37] | -13.83% | moderate (5-15%) |
| heft-ra | critical_response_seconds | 17.25 [16.41–17.36] | 13.66 [13.54–14.90] | -20.81% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 24.02 [23.95–24.77] | 20.38 [19.84–22.03] | -15.14% | large (>15%) |
| heft-ra-cap | p95_response_seconds | 34.86 [34.57–35.07] | 32.64 [27.67–33.13] | -6.35% | moderate (5-15%) |
| heft-ra-cap | critical_response_seconds | 16.88 [15.92–17.02] | 13.62 [12.06–14.64] | -19.33% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 25.01 [24.36–25.36] | 20.65 [20.47–23.13] | -17.45% | large (>15%) |
| adaptive-no-preempt | p95_response_seconds | 36.23 [35.85–40.64] | 30.26 [29.86–32.77] | -16.49% | large (>15%) |
| adaptive-no-preempt | critical_response_seconds | 16.57 [16.21–16.65] | 12.80 [11.86–14.32] | -22.75% | large (>15%) |
| adaptive | mean_response_seconds | 24.08 [23.88–24.39] | 20.75 [20.25–21.88] | -13.83% | moderate (5-15%) |
| adaptive | p95_response_seconds | 33.73 [33.13–34.18] | 29.95 [29.39–34.57] | -11.19% | moderate (5-15%) |
| adaptive | critical_response_seconds | 16.09 [15.27–16.23] | 12.91 [12.42–13.90] | -19.78% | large (>15%) |

## edge / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 28.58 [28.36–29.80] | 35.79 [29.09–38.59] | +25.22% | large (>15%) |
| kube-default | p95_response_seconds | 38.97 [38.68–42.38] | 52.16 [43.87–62.33] | +33.84% | large (>15%) |
| legacy-v1 | mean_response_seconds | 28.45 [28.23–29.32] | 36.40 [29.26–36.58] | +27.95% | large (>15%) |
| legacy-v1 | p95_response_seconds | 39.28 [35.21–40.25] | 56.11 [43.55–62.29] | +42.84% | large (>15%) |
| legacy-tuned | mean_response_seconds | 28.66 [28.34–29.74] | 33.44 [27.46–35.97] | +16.68% | large (>15%) |
| legacy-tuned | p95_response_seconds | 38.09 [34.49–41.07] | 57.62 [39.00–64.71] | +51.27% | large (>15%) |
| eft | mean_response_seconds | 29.23 [28.86–30.04] | 27.91 [25.39–35.08] | -4.54% | small (<=5%) |
| eft | p95_response_seconds | 41.78 [38.33–44.40] | 38.66 [35.23–64.20] | -7.45% | moderate (5-15%) |
| heft | mean_response_seconds | 28.06 [24.39–30.88] | 31.92 [26.88–32.18] | +13.75% | moderate (5-15%) |
| heft | p95_response_seconds | 36.66 [29.75–38.37] | 61.87 [41.81–64.06] | +68.80% | large (>15%) |
| heft-ra | mean_response_seconds | 28.36 [27.87–28.50] | 29.54 [24.17–33.15] | +4.18% | small (<=5%) |
| heft-ra | p95_response_seconds | 34.45 [34.04–36.16] | 61.98 [32.81–63.36] | +79.93% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 27.47 [26.50–29.33] | 24.15 [23.25–33.26] | -12.06% | moderate (5-15%) |
| heft-ra-cap | p95_response_seconds | 35.27 [33.02–35.88] | 30.99 [28.69–63.06] | -12.15% | moderate (5-15%) |
| adaptive-no-preempt | mean_response_seconds | 28.46 [27.68–29.81] | 29.49 [26.79–33.83] | +3.60% | small (<=5%) |
| adaptive-no-preempt | p95_response_seconds | 38.99 [35.93–39.18] | 43.78 [38.92–62.94] | +12.29% | moderate (5-15%) |
| adaptive | mean_response_seconds | 27.64 [27.12–28.07] | 27.04 [22.74–28.99] | -2.18% | small (<=5%) |
| adaptive | p95_response_seconds | 36.58 [36.00–37.08] | 34.36 [31.18–46.75] | -6.05% | moderate (5-15%) |

## edge / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 31.83 [31.20–31.94] | 27.68 [25.11–28.20] | -13.04% | moderate (5-15%) |
| kube-default | p95_response_seconds | 41.34 [40.39–41.38] | 35.50 [33.03–35.53] | -14.13% | moderate (5-15%) |
| kube-default | critical_response_seconds | 17.33 [15.28–17.34] | 14.55 [11.97–15.41] | -16.02% | large (>15%) |
| legacy-v1 | mean_response_seconds | 31.52 [31.48–31.86] | 29.13 [27.14–29.32] | -7.59% | moderate (5-15%) |
| legacy-v1 | p95_response_seconds | 41.02 [40.92–41.39] | 38.78 [34.00–46.69] | -5.47% | moderate (5-15%) |
| legacy-v1 | critical_response_seconds | 15.89 [15.80–16.29] | 14.38 [13.02–14.66] | -9.50% | moderate (5-15%) |
| legacy-tuned | mean_response_seconds | 31.46 [30.96–31.66] | 28.07 [26.04–30.49] | -10.78% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 41.03 [40.19–41.59] | 40.80 [33.13–40.96] | -0.56% | small (<=5%) |
| legacy-tuned | critical_response_seconds | 16.04 [15.36–16.64] | 14.65 [13.03–15.81] | -8.64% | moderate (5-15%) |
| eft | mean_response_seconds | 31.08 [30.85–31.09] | 29.87 [27.11–31.16] | -3.92% | small (<=5%) |
| eft | p95_response_seconds | 40.22 [39.93–40.94] | 40.30 [36.87–48.44] | +0.19% | small (<=5%) |
| eft | critical_response_seconds | 16.06 [15.19–16.56] | 14.85 [12.89–15.58] | -7.50% | moderate (5-15%) |
| heft | mean_response_seconds | 34.93 [34.33–35.70] | 28.09 [27.23–30.43] | -19.57% | large (>15%) |
| heft | p95_response_seconds | 40.58 [40.50–42.36] | 32.69 [32.40–38.98] | -19.45% | large (>15%) |
| heft | critical_response_seconds | 23.73 [22.25–25.61] | 19.34 [18.89–21.71] | -18.51% | large (>15%) |
| heft-ra | mean_response_seconds | 34.09 [33.29–34.42] | 28.14 [26.79–28.27] | -17.45% | large (>15%) |
| heft-ra | p95_response_seconds | 40.48 [40.17–41.78] | 33.26 [32.80–34.17] | -17.83% | large (>15%) |
| heft-ra | critical_response_seconds | 23.60 [23.18–24.03] | 18.89 [18.32–19.37] | -19.94% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 35.04 [33.93–35.52] | 27.04 [26.60–28.88] | -22.83% | large (>15%) |
| heft-ra-cap | p95_response_seconds | 40.78 [39.53–41.69] | 34.02 [33.57–34.51] | -16.58% | large (>15%) |
| heft-ra-cap | critical_response_seconds | 23.89 [22.55–26.22] | 18.38 [17.99–20.20] | -23.09% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 32.12 [31.58–32.74] | 28.82 [25.15–29.08] | -10.27% | moderate (5-15%) |
| adaptive-no-preempt | p95_response_seconds | 41.99 [41.14–43.25] | 38.83 [32.47–39.21] | -7.52% | moderate (5-15%) |
| adaptive-no-preempt | critical_response_seconds | 16.60 [15.75–17.20] | 14.45 [12.27–14.62] | -12.94% | moderate (5-15%) |
| adaptive | mean_response_seconds | 33.45 [32.80–37.24] | 27.77 [25.97–28.27] | -16.99% | large (>15%) |
| adaptive | p95_response_seconds | 51.81 [48.03–68.23] | 40.81 [40.38–41.75] | -21.24% | large (>15%) |
| adaptive | critical_response_seconds | 15.31 [15.18–16.96] | 14.81 [14.37–14.84] | -3.25% | small (<=5%) |
