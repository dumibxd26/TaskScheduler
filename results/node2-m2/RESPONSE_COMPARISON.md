# Node2 versus i5 — full live response-time comparison

This companion to [COMPARISON.md](COMPARISON.md) reports every response metric, not only makespan. Each cell is the median of three trials with min–max range. Negative deltas mean lower latency on M2. Practical small/moderate/large bins are descriptive, not significance or equivalence tests. All global-host and 7 GB Docker caveats from [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md) apply.

## balanced / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 34.61 [33.82–35.86] | 31.59 [31.52–33.10] | -8.72% | moderate (5-15%) |
| kube-default | p95_response_seconds | 45.85 [43.50–48.64] | 43.06 [41.81–43.12] | -6.09% | moderate (5-15%) |
| legacy-v1 | mean_response_seconds | 32.32 [31.34–34.62] | 32.49 [31.05–36.89] | +0.53% | small (<=5%) |
| legacy-v1 | p95_response_seconds | 42.51 [41.71–45.43] | 40.91 [40.31–58.97] | -3.78% | small (<=5%) |
| legacy-tuned | mean_response_seconds | 35.86 [34.62–39.21] | 30.19 [28.34–30.75] | -15.83% | large (>15%) |
| legacy-tuned | p95_response_seconds | 47.55 [47.08–52.71] | 39.93 [37.16–43.19] | -16.03% | large (>15%) |
| eft | mean_response_seconds | 34.53 [33.36–37.48] | 32.72 [30.24–33.47] | -5.26% | moderate (5-15%) |
| eft | p95_response_seconds | 46.50 [43.86–51.30] | 48.28 [37.96–50.01] | +3.83% | small (<=5%) |
| heft | mean_response_seconds | 37.25 [34.59–48.22] | 27.72 [27.35–32.39] | -25.58% | large (>15%) |
| heft | p95_response_seconds | 45.94 [42.85–57.42] | 35.40 [34.20–56.25] | -22.96% | large (>15%) |
| heft-ra | mean_response_seconds | 32.90 [28.55–33.68] | 30.44 [26.69–33.63] | -7.49% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 40.02 [33.88–43.23] | 48.46 [33.68–56.27] | +21.10% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 30.29 [30.12–31.19] | 32.85 [32.26–33.15] | +8.44% | moderate (5-15%) |
| heft-ra-cap | p95_response_seconds | 35.86 [34.73–36.31] | 57.11 [50.13–57.51] | +59.24% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 31.20 [30.86–37.08] | 31.91 [28.20–34.55] | +2.27% | small (<=5%) |
| adaptive-no-preempt | p95_response_seconds | 39.20 [35.95–48.22] | 56.71 [42.35–57.26] | +44.69% | large (>15%) |
| adaptive | mean_response_seconds | 33.00 [31.52–34.09] | 27.45 [27.04–31.57] | -16.82% | large (>15%) |
| adaptive | p95_response_seconds | 43.44 [41.45–46.41] | 35.79 [34.64–41.59] | -17.62% | large (>15%) |

## balanced / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 40.58 [39.89–40.83] | 34.56 [31.98–36.97] | -14.84% | moderate (5-15%) |
| kube-default | p95_response_seconds | 52.34 [50.84–54.97] | 44.01 [40.67–52.04] | -15.92% | large (>15%) |
| kube-default | critical_response_seconds | 19.29 [18.10–21.07] | 13.70 [12.55–14.26] | -28.96% | large (>15%) |
| legacy-v1 | mean_response_seconds | 42.28 [38.73–43.49] | 32.80 [32.27–35.64] | -22.43% | large (>15%) |
| legacy-v1 | p95_response_seconds | 54.49 [49.63–58.19] | 44.51 [42.00–49.89] | -18.31% | large (>15%) |
| legacy-v1 | critical_response_seconds | 20.13 [18.57–21.01] | 13.52 [12.90–14.60] | -32.85% | large (>15%) |
| legacy-tuned | mean_response_seconds | 40.13 [37.51–44.81] | 32.15 [31.61–34.72] | -19.88% | large (>15%) |
| legacy-tuned | p95_response_seconds | 52.56 [48.30–60.14] | 43.42 [42.64–45.39] | -17.39% | large (>15%) |
| legacy-tuned | critical_response_seconds | 18.74 [17.34–21.08] | 12.54 [12.33–14.12] | -33.05% | large (>15%) |
| eft | mean_response_seconds | 38.10 [37.88–41.64] | 33.26 [31.89–36.18] | -12.72% | moderate (5-15%) |
| eft | p95_response_seconds | 48.89 [48.42–56.70] | 44.65 [43.43–51.57] | -8.68% | moderate (5-15%) |
| eft | critical_response_seconds | 17.92 [17.19–19.76] | 13.48 [12.18–14.02] | -24.76% | large (>15%) |
| heft | mean_response_seconds | 45.43 [40.01–55.57] | 41.35 [37.83–42.05] | -8.97% | moderate (5-15%) |
| heft | p95_response_seconds | 50.67 [46.24–65.25] | 49.76 [42.55–51.20] | -1.81% | small (<=5%) |
| heft | critical_response_seconds | 36.08 [28.34–44.04] | 29.76 [29.09–30.79] | -17.52% | large (>15%) |
| heft-ra | mean_response_seconds | 43.87 [43.70–47.81] | 39.20 [38.36–40.75] | -10.65% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 52.34 [50.42–53.36] | 45.86 [44.24–51.52] | -12.37% | moderate (5-15%) |
| heft-ra | critical_response_seconds | 36.66 [33.27–39.26] | 30.91 [29.06–31.13] | -15.68% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 47.05 [45.77–47.81] | 39.12 [37.86–39.98] | -16.84% | large (>15%) |
| heft-ra-cap | p95_response_seconds | 55.75 [51.99–56.14] | 45.03 [42.82–45.77] | -19.23% | large (>15%) |
| heft-ra-cap | critical_response_seconds | 35.16 [34.19–36.17] | 30.65 [27.87–30.91] | -12.82% | moderate (5-15%) |
| adaptive-no-preempt | mean_response_seconds | 42.62 [38.12–45.10] | 33.48 [32.72–36.20] | -21.43% | large (>15%) |
| adaptive-no-preempt | p95_response_seconds | 54.17 [48.36–58.53] | 43.68 [42.28–48.56] | -19.37% | large (>15%) |
| adaptive-no-preempt | critical_response_seconds | 20.48 [17.05–21.57] | 13.92 [13.23–14.57] | -32.03% | large (>15%) |
| adaptive | mean_response_seconds | 40.84 [38.72–42.57] | 34.32 [31.89–34.50] | -15.95% | large (>15%) |
| adaptive | p95_response_seconds | 81.63 [81.36–83.44] | 67.12 [66.42–73.01] | -17.77% | large (>15%) |
| adaptive | critical_response_seconds | 12.32 [12.15–16.55] | 13.11 [9.57–13.32] | +6.47% | moderate (5-15%) |

## homogeneous / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 25.57 [25.18–26.43] | 29.53 [26.15–31.91] | +15.48% | large (>15%) |
| kube-default | p95_response_seconds | 35.15 [34.65–35.33] | 41.56 [33.67–41.77] | +18.25% | large (>15%) |
| legacy-v1 | mean_response_seconds | 25.01 [24.87–25.06] | 28.57 [27.70–29.88] | +14.22% | moderate (5-15%) |
| legacy-v1 | p95_response_seconds | 34.33 [33.87–34.69] | 37.90 [36.68–42.17] | +10.40% | moderate (5-15%) |
| legacy-tuned | mean_response_seconds | 25.62 [25.21–26.79] | 26.24 [25.91–26.99] | +2.43% | small (<=5%) |
| legacy-tuned | p95_response_seconds | 34.57 [33.46–35.15] | 35.53 [34.20–36.51] | +2.76% | small (<=5%) |
| eft | mean_response_seconds | 25.49 [25.45–27.97] | 28.40 [27.41–30.18] | +11.39% | moderate (5-15%) |
| eft | p95_response_seconds | 34.18 [33.97–37.26] | 40.14 [36.94–42.85] | +17.46% | large (>15%) |
| heft | mean_response_seconds | 24.94 [24.64–27.05] | 27.22 [23.11–28.65] | +9.12% | moderate (5-15%) |
| heft | p95_response_seconds | 28.85 [28.70–33.14] | 36.23 [33.72–41.49] | +25.55% | large (>15%) |
| heft-ra | mean_response_seconds | 24.62 [24.15–24.65] | 25.93 [21.50–26.05] | +5.34% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 28.31 [27.36–28.37] | 39.21 [27.20–42.21] | +38.47% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 25.16 [25.00–25.68] | 27.73 [26.11–27.79] | +10.22% | moderate (5-15%) |
| heft-ra-cap | p95_response_seconds | 29.71 [28.30–33.20] | 45.12 [39.65–45.83] | +51.87% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 27.44 [27.18–27.65] | 25.32 [23.57–29.55] | -7.75% | moderate (5-15%) |
| adaptive-no-preempt | p95_response_seconds | 36.57 [36.19–38.91] | 38.34 [34.49–41.12] | +4.84% | small (<=5%) |
| adaptive | mean_response_seconds | 26.56 [25.18–27.87] | 28.64 [25.99–28.72] | +7.84% | moderate (5-15%) |
| adaptive | p95_response_seconds | 36.39 [29.51–36.93] | 39.97 [37.26–40.68] | +9.82% | moderate (5-15%) |

## homogeneous / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 23.88 [23.19–24.27] | 21.51 [19.61–22.39] | -9.90% | moderate (5-15%) |
| kube-default | p95_response_seconds | 33.22 [32.69–35.29] | 33.77 [28.28–34.37] | +1.64% | small (<=5%) |
| kube-default | critical_response_seconds | 16.21 [14.97–16.25] | 13.36 [12.27–13.68] | -17.58% | large (>15%) |
| legacy-v1 | mean_response_seconds | 24.32 [24.22–24.54] | 20.48 [20.29–20.88] | -15.80% | large (>15%) |
| legacy-v1 | p95_response_seconds | 33.43 [33.29–33.85] | 28.10 [28.03–28.83] | -15.93% | large (>15%) |
| legacy-v1 | critical_response_seconds | 16.59 [16.49–17.13] | 13.19 [13.11–13.96] | -20.51% | large (>15%) |
| legacy-tuned | mean_response_seconds | 24.03 [23.91–27.38] | 20.80 [19.33–20.98] | -13.45% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 34.49 [33.78–37.58] | 28.73 [28.21–29.04] | -16.68% | large (>15%) |
| legacy-tuned | critical_response_seconds | 16.32 [15.76–18.83] | 12.90 [12.33–13.98] | -20.96% | large (>15%) |
| eft | mean_response_seconds | 24.55 [24.37–25.62] | 21.73 [21.34–23.20] | -11.49% | moderate (5-15%) |
| eft | p95_response_seconds | 35.25 [34.18–36.35] | 31.62 [30.04–33.57] | -10.30% | moderate (5-15%) |
| eft | critical_response_seconds | 16.26 [16.23–17.41] | 14.49 [13.90–15.62] | -10.85% | moderate (5-15%) |
| heft | mean_response_seconds | 24.74 [23.87–25.24] | 21.85 [20.95–22.24] | -11.67% | moderate (5-15%) |
| heft | p95_response_seconds | 33.11 [32.87–34.58] | 32.94 [32.17–36.03] | -0.52% | small (<=5%) |
| heft | critical_response_seconds | 17.24 [16.98–18.66] | 14.02 [12.92–14.06] | -18.69% | large (>15%) |
| heft-ra | mean_response_seconds | 23.89 [23.65–24.93] | 20.85 [20.29–21.24] | -12.75% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 34.41 [33.57–34.42] | 29.20 [28.41–29.26] | -15.14% | large (>15%) |
| heft-ra | critical_response_seconds | 17.25 [16.41–17.36] | 13.49 [13.25–14.32] | -21.78% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 24.02 [23.95–24.77] | 19.43 [19.22–21.74] | -19.12% | large (>15%) |
| heft-ra-cap | p95_response_seconds | 34.86 [34.57–35.07] | 27.38 [27.01–30.65] | -21.46% | large (>15%) |
| heft-ra-cap | critical_response_seconds | 16.88 [15.92–17.02] | 13.01 [12.46–14.82] | -22.93% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 25.01 [24.36–25.36] | 21.06 [20.41–21.59] | -15.78% | large (>15%) |
| adaptive-no-preempt | p95_response_seconds | 36.23 [35.85–40.64] | 29.56 [29.40–32.00] | -18.42% | large (>15%) |
| adaptive-no-preempt | critical_response_seconds | 16.57 [16.21–16.65] | 13.43 [12.59–13.98] | -18.95% | large (>15%) |
| adaptive | mean_response_seconds | 24.08 [23.88–24.39] | 21.64 [20.80–21.78] | -10.12% | moderate (5-15%) |
| adaptive | p95_response_seconds | 33.73 [33.13–34.18] | 30.62 [30.56–31.65] | -9.20% | moderate (5-15%) |
| adaptive | critical_response_seconds | 16.09 [15.27–16.23] | 14.45 [13.60–14.61] | -10.24% | moderate (5-15%) |

## edge / dag

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 28.58 [28.36–29.80] | 28.12 [27.27–32.79] | -1.61% | small (<=5%) |
| kube-default | p95_response_seconds | 38.97 [38.68–42.38] | 37.46 [36.77–52.25] | -3.88% | small (<=5%) |
| legacy-v1 | mean_response_seconds | 28.45 [28.23–29.32] | 28.74 [28.03–30.53] | +1.03% | small (<=5%) |
| legacy-v1 | p95_response_seconds | 39.28 [35.21–40.25] | 45.90 [41.09–52.40] | +16.84% | large (>15%) |
| legacy-tuned | mean_response_seconds | 28.66 [28.34–29.74] | 33.85 [29.54–37.91] | +18.12% | large (>15%) |
| legacy-tuned | p95_response_seconds | 38.09 [34.49–41.07] | 60.71 [46.86–62.11] | +59.36% | large (>15%) |
| eft | mean_response_seconds | 29.23 [28.86–30.04] | 30.23 [29.51–34.88] | +3.41% | small (<=5%) |
| eft | p95_response_seconds | 41.78 [38.33–44.40] | 46.75 [46.65–71.94] | +11.91% | moderate (5-15%) |
| heft | mean_response_seconds | 28.06 [24.39–30.88] | 29.82 [27.29–30.43] | +6.28% | moderate (5-15%) |
| heft | p95_response_seconds | 36.66 [29.75–38.37] | 56.55 [36.69–61.49] | +54.29% | large (>15%) |
| heft-ra | mean_response_seconds | 28.36 [27.87–28.50] | 26.07 [24.53–30.83] | -8.05% | moderate (5-15%) |
| heft-ra | p95_response_seconds | 34.45 [34.04–36.16] | 37.70 [34.07–61.92] | +9.43% | moderate (5-15%) |
| heft-ra-cap | mean_response_seconds | 27.47 [26.50–29.33] | 26.66 [24.71–32.48] | -2.92% | small (<=5%) |
| heft-ra-cap | p95_response_seconds | 35.27 [33.02–35.88] | 39.94 [27.88–63.15] | +13.24% | moderate (5-15%) |
| adaptive-no-preempt | mean_response_seconds | 28.46 [27.68–29.81] | 29.17 [24.92–42.28] | +2.48% | small (<=5%) |
| adaptive-no-preempt | p95_response_seconds | 38.99 [35.93–39.18] | 43.16 [35.83–66.14] | +10.70% | moderate (5-15%) |
| adaptive | mean_response_seconds | 27.64 [27.12–28.07] | 27.49 [24.48–42.93] | -0.57% | small (<=5%) |
| adaptive | p95_response_seconds | 36.58 [36.00–37.08] | 34.95 [34.74–73.97] | -4.46% | small (<=5%) |

## edge / priority

| Policy | Metric | i5 median [range] s | M2 median [range] s | Delta | Size |
|---|---|---|---|---|---|
| kube-default | mean_response_seconds | 31.83 [31.20–31.94] | 29.04 [27.56–30.73] | -8.76% | moderate (5-15%) |
| kube-default | p95_response_seconds | 41.34 [40.39–41.38] | 46.15 [36.16–49.13] | +11.62% | moderate (5-15%) |
| kube-default | critical_response_seconds | 17.33 [15.28–17.34] | 14.64 [12.22–15.93] | -15.53% | large (>15%) |
| legacy-v1 | mean_response_seconds | 31.52 [31.48–31.86] | 26.36 [25.98–30.37] | -16.39% | large (>15%) |
| legacy-v1 | p95_response_seconds | 41.02 [40.92–41.39] | 34.24 [34.07–45.98] | -16.54% | large (>15%) |
| legacy-v1 | critical_response_seconds | 15.89 [15.80–16.29] | 12.71 [12.05–14.16] | -19.98% | large (>15%) |
| legacy-tuned | mean_response_seconds | 31.46 [30.96–31.66] | 28.59 [26.20–29.01] | -9.14% | moderate (5-15%) |
| legacy-tuned | p95_response_seconds | 41.03 [40.19–41.59] | 38.68 [33.47–39.66] | -5.72% | moderate (5-15%) |
| legacy-tuned | critical_response_seconds | 16.04 [15.36–16.64] | 14.27 [13.49–14.63] | -11.00% | moderate (5-15%) |
| eft | mean_response_seconds | 31.08 [30.85–31.09] | 29.24 [26.87–31.13] | -5.93% | moderate (5-15%) |
| eft | p95_response_seconds | 40.22 [39.93–40.94] | 46.34 [34.24–48.74] | +15.22% | large (>15%) |
| eft | critical_response_seconds | 16.06 [15.19–16.56] | 12.94 [12.50–14.53] | -19.40% | large (>15%) |
| heft | mean_response_seconds | 34.93 [34.33–35.70] | 28.36 [27.65–32.51] | -18.79% | large (>15%) |
| heft | p95_response_seconds | 40.58 [40.50–42.36] | 33.51 [32.69–46.77] | -17.43% | large (>15%) |
| heft | critical_response_seconds | 23.73 [22.25–25.61] | 19.31 [18.77–19.64] | -18.62% | large (>15%) |
| heft-ra | mean_response_seconds | 34.09 [33.29–34.42] | 27.75 [27.24–28.21] | -18.59% | large (>15%) |
| heft-ra | p95_response_seconds | 40.48 [40.17–41.78] | 32.32 [32.28–33.24] | -20.17% | large (>15%) |
| heft-ra | critical_response_seconds | 23.60 [23.18–24.03] | 19.08 [18.63–19.41] | -19.15% | large (>15%) |
| heft-ra-cap | mean_response_seconds | 35.04 [33.93–35.52] | 30.17 [27.40–32.40] | -13.90% | moderate (5-15%) |
| heft-ra-cap | p95_response_seconds | 40.78 [39.53–41.69] | 45.87 [32.47–47.89] | +12.47% | moderate (5-15%) |
| heft-ra-cap | critical_response_seconds | 23.89 [22.55–26.22] | 18.60 [18.22–23.04] | -22.15% | large (>15%) |
| adaptive-no-preempt | mean_response_seconds | 32.12 [31.58–32.74] | 28.30 [27.33–28.83] | -11.89% | moderate (5-15%) |
| adaptive-no-preempt | p95_response_seconds | 41.99 [41.14–43.25] | 35.55 [34.46–45.88] | -15.34% | large (>15%) |
| adaptive-no-preempt | critical_response_seconds | 16.60 [15.75–17.20] | 13.32 [12.28–14.48] | -19.76% | large (>15%) |
| adaptive | mean_response_seconds | 33.45 [32.80–37.24] | 28.32 [27.38–30.86] | -15.36% | large (>15%) |
| adaptive | p95_response_seconds | 51.81 [48.03–68.23] | 43.13 [42.91–43.96] | -16.76% | large (>15%) |
| adaptive | critical_response_seconds | 15.31 [15.18–16.96] | 14.71 [14.68–14.98] | -3.93% | small (<=5%) |
