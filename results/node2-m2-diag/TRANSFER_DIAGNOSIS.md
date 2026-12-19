# Slow core-to-edge transfers on the M2: diagnosis plan

Status: diagnostic trials running (edge profile, DAG batch, `heft-ra-cap`, `heft`, `kube-default`, 3 repetitions, seed 2026, commit `866869b`). Isolation tests below run **after** the trials finish, on the same cluster, never concurrently with a trial.

## What is observed

Early result from the first two diagnostic trials (scheduler predictions are now logged):

| Transfer | Scheduler predicted | Measured |
|---|---:|---:|
| 96 MiB core -> edge | 0.9-1.1 s | 31-37 s |
| 24 MiB core -> edge | 0.24 s | 9.1 s |
| 96 MiB core -> core | ~0.9 s | 0.9-7.4 s |

Earlier runs, same worker caps and network shaping (96 MiB remote inputs, edge DAG batch):

| Run | Median to edge workers | Pulls over 10 s |
|---|---:|---:|
| i5 | 1.45 s | 0 / 27 |
| Ryzen | 1.72 s | 0 / 25 |
| M2 take one | 27.39 s | 16 / 27 |
| M2 take two | 32.07 s | 16 / 28 |

Same placement on M2 take two (`heft-ra-cap`) gave edge pulls of ~37 s in one repetition and ~2 s in another.

## Why the scheduler does not see it

The scheduler prices a transfer as `bytes x sharing / probe bandwidth`. The probe reports core -> edge at ~90-98 MiB/s.

Estimate pipeline (live scheduler):

1. `ts-bw-probe` (host network, 200m CPU) downloads 100 MiB `/_probe.bin` from every peer's fileserver every 600 s, staggered, and annotates its own node with `ts.io/bw-from-<peer>` in MiB/s.
2. Every 30 s the scheduler reads those annotations into `bandwidth_matrix[(producer, consumer)]` (bytes/s); a missing pair defaults to 100 MiB/s.
3. EFT, HEFT and Adaptive: transfer = sum over remote inputs of `bytes / bandwidth` (`services/ect.py`).
4. HEFT-RA / HEFT-RA-cap: transfer = max over remote inputs of `bytes x sharing / bandwidth`, where `sharing` = 1 + pulls from the same producer planned this tick or started within the last ~20 s.
5. `kube-default` and Legacy do not rank nodes by predicted transfer time.

Measured task transfer times are never fed back: `BandwidthCollector.refine_from_transfer` exists in `services/bandwidth.py` but nothing calls it.

The probe and a task download differ in several ways:

| Factor | Bandwidth probe | Task input download |
|---|---|---|
| Network path | host network (`hostNetwork: true`) | pod network (veth / kindnet) |
| CPU limit | 200m probe container | 500m task container |
| Worker load | idle cluster, staggered probes | other tasks running on the same 0.85-CPU edge worker |
| Data sink | read and discarded | written to a file (`urlretrieve`) |
| Concurrency | one probe at a time | fan-out siblings pull at the same time |

Network shaping is egress-only `tc netem`: edge workers 15 ms / 40 Mbit, core workers 1 ms / 1000 Mbit. A core -> edge download therefore crosses the fast core egress; only its ACKs cross the edge qdisc.

## Hypotheses

- **H1 receiver CPU contention**: the edge worker's 0.85-CPU cap is consumed by co-located tasks, starving the download. Scheduler-relevant: predictable from what already runs on the node.
- **H2 pod CPU limit**: the 500m task limit alone throttles the download on arm64 Docker.
- **H3 pod network path**: veth/kindnet on the M2 Docker VM is slow, independent of CPU.
- **H4 netem interaction**: the 15 ms / 40 Mbit edge qdisc delays ACKs or queues enough to slow pod traffic but not the host-network probe.
- **H5 shared VM bottleneck**: concurrent downloads into edge workers saturate something in the Docker VM.

## Test matrix

Each test: 96 MiB file served by core-2's fileserver, 3 repetitions, idle cluster unless stated. Record wall time per download.

Setup:

```sh
CORE2_IP=$(kubectl get node ts-node-core-2 -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
docker exec ts-cluster-worker2 sh -c 'head -c 100663296 /dev/urandom > /var/lib/ts-data/_diag96.bin'
URL=http://$CORE2_IP:8080/_diag96.bin

# Pod on a fixed node (bypasses schedulers), Python urllib like the task code.
pull_pod() {  # name node cpu-limit sink(file|discard)
  code="import time,urllib.request as u;t=time.perf_counter()
if '$4'=='file': u.urlretrieve('$URL','/tmp/x')
else:
  r=u.urlopen('$URL')
  while r.read(1<<20): pass
print(round(time.perf_counter()-t,2))"
  kubectl run "$1" --restart=Never --image=ts-task-cpu:v1 --overrides="$(jq -nc \
    --arg n "$1" --arg node "$2" --arg cpu "$3" --arg code "$code" \
    '{spec:{nodeName:$node,containers:[{name:$n,image:"ts-task-cpu:v1",imagePullPolicy:"Never",
      resources:{requests:{cpu:$cpu},limits:{cpu:$cpu}},command:["python3","-c",$code]}]}}')"
  kubectl wait --for=jsonpath='{.status.phase}'=Succeeded "pod/$1" --timeout=300s >/dev/null
  echo "$1 $(kubectl logs "$1")"; kubectl delete pod "$1" --wait=false >/dev/null
}
burner() {  # name node cpu-limit
  kubectl run "$1" --restart=Never --image=ts-task-cpu:v1 --overrides="$(jq -nc \
    --arg n "$1" --arg node "$2" --arg cpu "$3" \
    '{spec:{nodeName:$node,containers:[{name:$n,image:"ts-task-cpu:v1",imagePullPolicy:"Never",
      resources:{requests:{cpu:$cpu},limits:{cpu:$cpu}},command:["python3","-c","while True: pass"]}]}}')"
  kubectl wait --for=condition=Ready "pod/$1" --timeout=120s >/dev/null
}
```

| ID | Test | Command | Isolates |
|---|---|---|---|
| A | Node-level curl, no pod, idle: core-1 and edge-1 | `docker exec ts-cluster-worker curl -s -o /dev/null -w '%{time_total}\n' $URL` (and `ts-cluster-worker3`) | Docker VM + netem path without pod limits (H3/H4 at node level) |
| B1 | Pod on edge-1, 500m, write to file | `pull_pod diag-b1 ts-node-edge-1 500m file` | Exact task path, idle (H2/H3) |
| B2 | Same, discard | `pull_pod diag-b2 ts-node-edge-1 500m discard` | File write cost |
| B3 | Same, 2 CPUs limit | `pull_pod diag-b3 ts-node-edge-1 2 file` | Pod CPU limit (H2) |
| B4 | Pod on core-1, 500m, file | `pull_pod diag-b4 ts-node-core-1 500m file` | Edge-specific vs everywhere |
| C | B1 while a 500m busy-loop runs on edge-1 | `burner diag-burn ts-node-edge-1 500m; pull_pod diag-c ts-node-edge-1 500m file; kubectl delete pod diag-burn` | Receiver CPU contention (H1) |
| D | C with edge-1 worker cap raised to 4 CPUs | `docker update --cpus 4 ts-cluster-worker3`, run C, then `docker update --cpus 0.85 ts-cluster-worker3` | Confirms H1 is the worker cap |
| E | B1 with edge-1 netem removed | `docker exec ts-cluster-worker3 tc qdisc del dev eth0 root`, run B1, then `.venv-node2/bin/python kind_lab.py apply-network edge` | Shaping interaction (H4) |
| F | Two B1 pulls at once, edge-1 and edge-2 | run two `pull_pod` calls in the background, then `wait` | Shared VM bottleneck (H5) |

Monitor during C/D: `docker stats --no-stream ts-cluster-worker3`.

Restore and verify after D/E: `docker inspect -f '{{.HostConfig.NanoCpus}}' ts-cluster-worker3` must be `850000000`; `docker exec ts-cluster-worker3 tc qdisc show dev eth0` must show `delay 15ms rate 40Mbit`. Remove the test file: `docker exec ts-cluster-worker2 rm /var/lib/ts-data/_diag96.bin`.

## How to read the outcome

| Pattern | Conclusion | Consequence for the research |
|---|---|---|
| B1 fast idle, C slow, D fast | Receiver CPU contention (H1) | Strong motivation: delay depends on co-located load the scheduler can observe and learn |
| B1 slow, B3 fast | 500m pod limit throttles network receive on this VM (H2) | Host-specific artifact; scheduler could learn it per node, but report as a platform effect |
| A fast, B1 and B4 slow, B3 slow | Pod network path (H3) | Docker-on-macOS artifact; report as portability limitation |
| B1 slow, E fast | netem + pod traffic interaction (H4) | Emulation artifact; fix the emulation before drawing scheduler conclusions |
| B1 fast alone, F slow | Shared VM bottleneck (H5) | Concurrency-dependent; scheduler-relevant only if modeled as shared capacity |
| All fast | Not reproduced outside a trial | Something trial-specific (e.g. other pods' I/O); compare per-trial node load next |

## Results

Logs: [isolation.log](isolation.log) (matrix above, 3 repetitions) and [isolation2.log](isolation2.log) (read-size follow-up, [isolation_tests_2.sh](isolation_tests_2.sh)). Edge-1 cap and qdisc were verified restored after each run.

### Matrix (seconds per 96 MiB pull, repetitions 1 / 2 / 3)

| Test | Result | Reading |
|---|---|---|
| A node-level curl, core / edge | 0.82-0.83 / 0.91-1.43 | Network path and edge shaping are fast |
| B1 pod 500m, file | 2.49 / 1.89 / **37.63** | Slow mode occurs on an idle edge worker |
| B2 pod 500m, discard (1 MiB reads) | 0.99 / 1.01 / 0.93 | Never slow |
| B3 pod 2 CPUs, file | 3.01 / 2.31 / **37.40** | Not the pod CPU limit |
| B4 core-1 pod, file | 2.22 / 6.25 / 6.05 | Core receivers never reach the slow mode |
| C busy-loop on edge-1 | **37.93 / 27.90 / 36.86** | |
| D C with worker cap 4 CPUs | **37.10 / 36.87** / 1.55 | Not the worker CPU cap |
| E edge-1 netem removed | 5.12 / 6.09 / 5.29 | Never slow without the 15 ms edge qdisc |
| F concurrent, edge-1 / edge-2 | **33.63** / 3.99, **37.59** / 2.34, 3.01 / 1.07 | Bimodal per connection |

H1 (receiver CPU contention), H2 (pod CPU limit) and H5 (shared VM bottleneck) are rejected: the slow mode appears idle, with 2 CPUs, and with a 4-CPU worker cap. The edge worker showed no memory pressure.

### Read-size follow-up (edge-1, 500m pod, 5 repetitions)

| Download loop | Seconds |
|---|---|
| `urlretrieve` (8 KiB reads) to file, as the task code | 2.74, **32.73**, 4.20, **31.68**, **27.36**, **37.10** |
| 8 KiB reads, discarded | 2.40, **36.94**, **37.21**, 1.76, 1.36 |
| 1 MiB reads to file | 0.94, 1.05, 0.95, 0.95, 0.99, 0.93 |

Sender (`ss -tin` on core-2) during a slow `urlretrieve` pull: `rtt 17.2 ms`, `cwnd 10`, `snd_wnd 81920`, `rcv_space 65483`, **`rwnd_limited 100%`**.

### Conclusion

The slow mode is **receive-window limited**: the edge pod's TCP receive window stays at ~64-80 KiB, so over the ~17 ms round trip created by the edge worker's 15 ms egress delay (applied to its ACKs) throughput is capped near 2.6-4.7 MiB/s. 96 MiB then takes ~37 s, 24 MiB ~9 s, matching every slow trial transfer. It appears only when the receiver reads in small 8 KiB chunks (`urllib.request.urlretrieve` in `tasks/emulation.py`), and only sometimes; 1 MiB reads were fast in 6/6 pulls. Core receivers (1 ms delay) are not affected because the same window suffices at a short RTT.

This is consistent with H4 (an interaction of the emulated edge delay with the receiver), triggered by the task's small-read download loop on the M2 Docker VM's Linux kernel (`7.0.14-linuxkit`). The i5 and Ryzen runs used the same task code and shaping without the slow mode, so receive-window autotuning on this VM is the likely platform difference; that last step is inferred, not isolated.

Consequences:

- The bandwidth probe reads 1 MiB chunks, so it never sees the slow mode; scheduler transfer predictions of ~1 s are correct for the network but not for the task's download loop.
- This is a **measurement artifact of the task harness on this host**, not evidence that edge links or scheduling decisions are slow. M2 edge and balanced live results involving remote pulls into edge workers are affected by it.
- Fix candidate: stage inputs with 1 MiB reads in `tasks/emulation.py`. Changing it alters the live protocol, so all live profiles would need rerunning on every host to stay comparable.
- Learning from real transfers (now implemented, `TS_TRANSFER_LEARNING`) would adapt to this slow mode, but because it is bimodal per connection it would mostly learn a pessimistic average rather than a stable link property.
