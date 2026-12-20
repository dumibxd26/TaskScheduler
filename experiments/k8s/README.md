# Live benchmark protocol

These commands **modify a dedicated test cluster**: the runner restarts deployments,
installs templates, replaces probe settings and deletes `ts-exp-*` workflows and data.
Use a separate results file per profile, objective, arbitration and phase. The historical
default policies and `batches.yaml` remain the same; `kube-default` is the TS proxy.

Build `ts-task-analytics:v1` using `tasks\task_analytics\Dockerfile` with the repository
root as context. Load it on every worker for that worker's architecture. Use the same
source revision everywhere. The analytics workflow generates one million deterministic
transaction records (12 MB), then transfers the resulting file to a daily balance
aggregation and a gzip export. Work does not scale with emulated node speed or time.
Standalone calibration of each consumer prepares its own fixture before `TaskReport`;
that preparation still occupies a slot and can affect observed startup latency.

Example in PowerShell:

```powershell
$common = @(
    '--profile', 'physical-k3s',
    '--templates', 'experiments\k8s\fixed-templates.yaml',
    '--batch-file', 'experiments\k8s\fixed-batches.yaml',
    '--batches', 'analytics', 'dynamic-priority',
    '--policies', 'workflow-rr', 'fwps-shadow', 'fwps',
    '--objective', 'global', '--arbitration', 'round-robin',
    '--shadow-target', 'reporting',
    '--shadow-candidates', 'eft', 'heft', 'heft-ra-cap', 'adaptive-no-preempt'
)
python run_k8s_experiment.py @common --phase development --repetitions 3 --seed 2026 --output results\dev.json
python analyze_fwps.py results\dev.json
```

`workflow-rr` takes optional `--workflow-policies '{"reporting":"eft","*":"heft"}'`
using stable workflow names, not trial-specific names. `--arbitration` also supports
`weighted-fair` and `shortest-path`. `--objective` also supports `self`, `makespan`,
`fairness`, `balanced`, `network` and `deadline` (set `deadlineSeconds` in the batch).
The dynamic batch patches the two live Workflow priorities two seconds from the start
of submission. Check recorded patch times, states, bindings and effective priorities;
acceptance by the API alone does not demonstrate reordering or preemption.

Freeze the code, images, profile, batches, policies, selection settings and repetition
count after development. Record the revision, image digests, host mapping and clock
synchronization with the evidence. Do not tune with final data. Run the frozen matrix
with a separate seed, calibration and output, for example:

```powershell
python run_k8s_experiment.py @common --phase final --repetitions 10 --seed 9374 --output results\final.json
python analyze_fwps.py results\final.json --output results\final-summary.json
```

Final runs require at least three repetitions and a new output path. To resume a partial
run with saved calibration, repeat the same command with `--resume`. Each repetition
randomizes all batch/policy arms; each TS trial reloads the calibration, not its predecessor.
Analysis accepts one completed file, never pooling development and final results.

## What the shadow comparison measures

`fwps-shadow` executes HEFT-RA-cap. Each `--shadow-candidates` entry adds a separate
`workflow-rr` trial per batch and repetition varying **only** the target workload
(default: first workflow); its neighbors retain HEFT-RA-cap. Selection regret equals
the recommended arm's **measured** cost minus the lowest measured cost in that block.
Use all candidates for full coverage. Missing recommendations are unscored, not wins.
The signed control error compares the forecast finish against the actual shadow finish.
Results reflect whole-batch repetitions, not identical live snapshots or later reselections.

Costs are response seconds for self, sum of responses for global, elapsed batch span
for makespan, half self plus half mean response for balanced, remote bytes for network,
and total submission-relative tardiness for deadline. Fairness uses maximum response
divided by the workflow's longest dependency path of median calibration task runtimes,
a frozen proxy rather than an observed isolated run. The fastest noisy observation
in each block is an optimistic comparator; inspect individual blocks and repeatability.

## Native Kubernetes comparison

Add `kube-native` to `--policies` for a real `default-scheduler` arm, not a TS policy.
Use a dedicated singleton `ts-controller` in `ts-system`, standard scheduler profiles,
no concurrent submissions or mutating admission policies, and stable Ready workers.
All templates must share the same CPU/memory slot with logical demand equal to
requests **and** limits. The accelerated historical templates intentionally fail this
check. Workers must be compatible with every template, untainted, and labeled with
`node-type`, `ts.capacity/cpu` and `ts.capacity/memory`. Cordon or hard-taint nonworkers.
TS's labeled slots must equal Kubernetes' allocatable slots after system requests and
Pod count limits; mismatches abort rather than silently reporting an unfair baseline.

The controller is switched via `TS_POD_SCHEDULER_NAME`, rolled out, cleaned and restored
in a `finally` block. After a hard process/host failure, verify or restore the original
setting before restarting. Native trials record the effective Pod scheduler, resources
and assigned node, not TS predictor events, bind timestamps or native preemption telemetry.
Workflow priority updates are **not** Kubernetes PriorityClass changes.
