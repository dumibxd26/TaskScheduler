# Physical FWPS benchmark: learning and bounded waiting

20 December 2026. [Anonymized trial metrics and learning traces](physical-fwps-wait-44091.json).
For the earlier 240-trial comparison against fixed algorithms, see the
[original evaluation](physical-fwps-v1/README.md) and [diagnosis](physical-fwps-v1-diagnosis.md).
The protocols differ; do not pool the two studies.

On Intel and M2 workers (four and two task slots respectively), 360 trials
completed: 810 workflows and 3,510 successful tasks. Each of four workloads
ran ten blocks with native Kubernetes and eight FWPS configurations:
four waiting rules crossed with frozen or online profiles. The objective
was summed workflow response time. Voluntary waiting was capped at 3 seconds.
Online profiles accumulated within a workload and strategy; successive
rounds are not independent training runs.

## Results

Seconds, lower is better. Response is averaged within each trial first.
Each online cell averages all four rules, including immediate dispatch.
The overall row weights workloads equally.

| Workload | Native response | Online response | Native makespan | Online makespan |
|---|---:|---:|---:|---:|
| Analytics | 12.329 | 11.369 | 12.426 | 13.304 |
| Dynamic priority | 9.534 | 10.970 | 12.967 | 15.405 |
| Fork-join | 18.968 | 14.962 | 25.040 | 20.934 |
| Staggered | 15.733 | 14.888 | 17.737 | 18.489 |
| Overall | 14.141 | 13.047 | 17.042 | 17.033 |

Online FWPS improved mean response by 7.7% (30 of 40 block wins).
Makespan was effectively tied (13 wins). Fork-join accounted for most
of the response gain and was the only workload with lower mean makespan.

Compared with frozen calibration, online profiles reduced mean absolute
admission forecast error from 2.42 to 2.02 seconds. Mean response fell by
0.135 seconds and makespan by 0.529 seconds across paired blocks.

Only 19 tasks waited deliberately. The best observed configuration,
online local waiting (12.899 seconds response, 16.773 seconds makespan),
held just one task. These results do not establish a benefit from waiting
or from policy selection over a fixed HEFT-RA-cap scheduler.
