# Why FWPS stayed on HEFT-RA-cap

Post-hoc investigation of [frozen evaluation 1](physical-fwps-v1/README.md),
run `1220083449` at `74aa7d9`. No parameters were fitted. The observations below
explain the recorded decisions; they are not an independent validation of a fix.

## The selector was working, but never saw a qualifying gain

For each of the 50 active FWPS decisions, compare the incumbent's global score
with the minimum of the four logged scores. Lower is better.

| Forecast result | Decisions |
|---|---:|
| All four tied | 30 |
| HEFT-RA-cap strictly best | 9 |
| EFT better by 3.61% | 10 |
| All three alternatives better by 5.40% | 1 |

All 11 positive gains were below **11.23%**. No timeout or missing-profile
fallback occurred. The median time to evaluate one workflow was 6.14 ms.
Across dispatched ticks, total policy decision time averaged 20 ms per FWPS
trial (sum `decide_ms` once per distinct `decided_at`). This is not a
seconds-long cost of running four simulations.

[The selector](../services/fwps.py#L75) requires an improvement strictly
greater than the larger of the 5% margin and the largest relative runtime
spread across the workflow's templates and eligible nodes. The
[spread](../models/profile.py#L28) is population standard deviation divided
by median, not uncertainty in the **difference** between two global scores.
Three Intel archive samples (about 3.51, 4.09 and 3.14 s) set the 11.23%
threshold for both pipelines, even for placements not using Intel for that
task. The ingestion-only backlog had a 6.35% threshold and always tied.
Lowering the configured 5% floor alone would change **zero** decisions.

Both pipelines have one producer and two leaves. EFT and HEFT share the
same node score and differ in task ordering; HEFT-RA-cap's lookahead has
no children to score at the leaves. [Workflow arbitration](../services/workflow_policy.py#L59)
also fixes the ordering between workflows. Equal scores are therefore
plausible and do not prove the same algorithm was invoked four times.

All decisions were at admission. [Reforecasting](../services/fwps.py#L135)
is off by default and has a 10-second cooldown when enabled. In 7 of 10
dynamic FWPS trials `reporting` was still BEST_EFFORT when scored; in the
other 3 it was already CRITICAL. Updated live priority is not a new policy
forecast.

## The 7.08-second error is mostly missing wall time

For the 20 shadow `reporting` workflows, the mean forecast was 5.89 s
remaining versus 12.98 s observed. Every forecast was early. The analogous
20 active decisions were early by 6.40 s on average.

The following signed decomposition reconciles **observed minus forecast**
for each shadow trial. Positive means time missing from the admission forecast.
The original analyzer uses the opposite sign. Values are means in seconds.

| Component | Analytics | Dynamic priority | All |
|---|---:|---:|---:|
| Decision to producer bind | 0.02 | 0.21 | 0.12 |
| Producer completion to last-finishing child's Pod creation | 1.21 | 1.17 | 1.19 |
| Child Pod creation to bind | 0.56 | 0.62 | 0.59 |
| Bind to observed completion, less worker runtime and predicted startup | 4.17 | 4.88 | 4.53 |
| Non-transfer worker runtime minus bind estimate | -0.27 | -1.11 | -0.69 |
| Transfer time minus bind estimate | -0.32 | 0.11 | -0.10 |
| Realized path's bind estimates minus admission forecast | 3.29 | -0.39 | 1.45 |
| **Total (before rounding)** | **8.67** | **5.50** | **7.08** |

To reproduce from `matched-final.json`, select `fwps-shadow` and join tasks
to `scheduler_events.binds` and `predictions` by Pod name. Use `generate`
and the child with the latest controller `finished_at`, not both parallel
children. Sum the last four components over that path, subtracting the
admission forecast only once. Worker `runtime_seconds` includes
`transfer_seconds`. The path estimate is the sum of `startup_s`, `runtime_s`
and `transfer_s` at each actual placement. The admission estimate is
`candidates["heft-ra-cap"].finishes[workflow]` from the admission decision.
The total equals `completion_epoch - decision.at - admission estimate`.
This uses worker durations rather than subtracting clocks on different hosts.

The 4.53 s residual combines startup the profile missed, process overhead
and the time until the controller observes success. It cannot be attributed
entirely to one Kubernetes component. The path term includes new information,
placement and which branch finished last; it is not pure network error.
The small signed transfer residual is not a claim of low absolute transfer error.

### Why the placement itself can change

[Replay](../services/forecast.py#L149) releases capacity when estimated work
ends and can dispatch children immediately. The live system learns
[startup from coarse container timestamps](../controlplane/scheduler/main.py#L749),
observes [Pod success](../controlplane/controller/main.py#L576), creates
children on a [2-second reconciliation loop](../controlplane/controller/main.py#L749)
and binds on a [1-second scheduler loop](../controlplane/scheduler/main.py#L1025).
Three of the six template/node combinations had zero median startup in
calibration. A constant added to the final ETA would not fix placement order.

All ten analytics shadow forecasts for `reporting` were 4.01 s. In eight
trials the four children of both pipelines shared a scheduling tick. Both
archive tasks got the two Mac slots and `reporting` aggregation went to
Intel, requiring a remote read. The mean miss was 9.68 s. In the two
separate-wave trials both `reporting` children ran on the Mac and the mean
miss was 4.64 s. The same association appears in active analytics trials
(five per group, 9.35 versus 4.80 s). This is observational, not a controlled
intervention on the tick interval.

## Why the native comparison needs a timing control

On the last-finishing workflow path of each analytics trial, FWPS averaged
1.52 s more makespan than native. The path spent **1.09 s less** in worker
runtime including transfer, but **1.58 s more** between Pod creation and
observed completion outside that runtime, **0.80 s more** before the first
Pod was created, and about **0.22 s more** in dependency and admission offsets.
Native bind timestamps were not collected, so the difference cannot all be
attributed to scheduler latency. The runner [restarts the controller for native](../experiments/k8s/native.py#L151)
but [the scheduler for custom policies](../run_k8s_experiment.py#L514).
Different submission phases relative to reconciliation are a potential
confound even with equal task slots.

In the eight shadow comparisons where EFT was forecast better for `reporting`,
EFT beat the incumbent in only four matched runs. Its mean summed response
was 0.68 s higher. Four pairs had different effective priorities at the
producer's first placement. The 6/20 best-arm hit rate therefore measures
separate noisy runs, not identical snapshots. It does not justify removing
the threshold.

## Next development checks, in order

1. Measure bind, process start/end, success observation, slot release and
   child creation separately. Model these events in replay, then check
   predicted versus observed scheduling waves as well as ETA. Exclude
   standalone calibration fixture preparation from normal launch estimates.
2. Align controller warm-up and submission phases across arms. Separate
   controlled priority changes before/after binding. Compare event-driven
   dispatch with periodic dispatch on development runs only.
3. Evaluate uncertainty in paired policy differences on diverse DAGs with
   enough choices to change placement. Log simulated placements and distinct
   plans, not just scores. Freeze changes before collecting new validation data.
