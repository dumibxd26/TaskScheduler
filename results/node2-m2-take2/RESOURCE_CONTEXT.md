# Node2 resource context — Docker resources

This separate note prevents Docker VM headroom from being confused with matched worker capacity or a measured memory speedup.

## What was used for this run

This run used the existing Docker setting: 7144 MiB with 1024 MiB VM swap; Docker exposed 6.743 GiB and 8 vCPUs. The earlier take-one project initially changed Docker from 4 GB to 7 GB; no complete 4 GB Node2 benchmark was ever run. Both M2 takes therefore use the same 7 GB global setting and are directly repeatable only at that global allocation.

No complete benchmark was run at 4 GB. Therefore **there is no measured 4-versus-7 GB performance comparison**. The original i5's global Docker cap was not retained, so 7 GB cannot be called globally memory-matched to that computer.

## What stayed matched

| Profile | Worker | CPU quota | Memory MiB | CPU shares | Delay ms | Rate Mbit/s |
|---|---|---|---|---|---|---|
| balanced | ts-node-cpu | 1.35 | 1024 | 2048 | 2.0 | 800.0 |
| balanced | ts-node-edge | 0.85 | 800 | 1024 | 10.0 | 60.0 |
| balanced | ts-node-io | 0.85 | 800 | 1024 | 2.0 | 800.0 |
| balanced | ts-node-mem | 1.35 | 1024 | 2048 | 2.0 | 800.0 |
| homogeneous | ts-node-equal-1 | 1.35 | 1024 | 2048 | 4.0 | 400.0 |
| homogeneous | ts-node-equal-2 | 1.35 | 1024 | 2048 | 4.0 | 400.0 |
| homogeneous | ts-node-equal-3 | 1.35 | 1024 | 2048 | 4.0 | 400.0 |
| edge | ts-node-core-1 | 1.35 | 1024 | 2048 | 1.0 | 1000.0 |
| edge | ts-node-core-2 | 1.35 | 1024 | 2048 | 1.0 | 1000.0 |
| edge | ts-node-edge-1 | 0.85 | 800 | 1024 | 15.0 | 40.0 |
| edge | ts-node-edge-2 | 0.85 | 800 | 1024 | 15.0 | 40.0 |

Workers still expose six 0.5-CPU task slots in total, with the original per-task memory requests, emulated speeds, network shaping and CPU shares. Increasing VM headroom does not increase these task slots. The control-plane container remains uncapped beyond the VM's global pool, as in the retained protocol.

## Fair interpretation

Call the primary evidence **worker-cap- and protocol-matched, global-host-unmatched**. It is a useful portability test under identical worker constraints, not a controlled CPU-only or memory-only experiment. Faster cores, ARM64 versus x86-64, macOS/LinuxKit versus Windows/WSL2, storage and recalibration can change task/control-plane costs differently. The M2's 8 GB unified memory also serves macOS and GPU; configuring nearly 7 GB for the VM leaves limited headroom.

The initial host swap snapshot was `vm.swapusage: total = 2048.00M  used = 762.56M  free = 1285.44M  (encrypted)` and the saved end-of-live snapshot was `vm.swapusage: total = 3072.00M  used = 1493.19M  free = 1578.81M  (encrypted)`. See [environment-resume-kubernetes-after.json](environment-resume-kubernetes-after.json). These are endpoint snapshots, not peak/continuous telemetry; swapping was observed, but its effect on individual trials is unquantified. Worker restart and integrity checks passed; absence of those failures does not prove absence of memory contention.

## How a separate capacity study would need to be designed

An actual 4-versus-7 GB study would rerun the same complete profile/workload/policy matrix with unchanged worker caps, fresh calibration, multiple independently ordered sessions, fixed host/background load and continuous memory/swap telemetry at both VM settings. A higher-task-capacity study must use separately named profiles and artifact directories, and compare within each resource regime. Neither result may be substituted into the present primary matrix. No such unmeasured results are claimed here.
