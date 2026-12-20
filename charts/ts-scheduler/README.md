# TaskScheduler chart and physical lab

Install **one release per dedicated cluster**, instead of `make install` or
Kustomize (same names, ports and scheduler identity). Run from the checkout root.
Use a trusted cluster with Linux workers, a default storage class and permission
for CRDs, RBAC, host networking and hostPath. Label schedulable workers with
`node-type=GENERAL`, `ts.capacity/cpu` (cores) and `ts.capacity/memory` (MiB)
after reserving system headroom. Use `ts-system` for the release; the scheduler
excludes this namespace from task accounting. `workloadNamespace` must already
exist and defaults to `default`.

```sh
helm lint charts/ts-scheduler
helm template ts charts/ts-scheduler -n ts-system --include-crds
# Kind: make images load. Registry alternative: make images-multiarch REGISTRY=registry.example.org/lab
helm upgrade --install ts charts/ts-scheduler -n ts-system --create-namespace \
  --kube-context "$CONTEXT" --wait --timeout 10m --set taskTemplates.enabled=true
kubectl --context "$CONTEXT" -n default apply -f examples/linear-3task.yaml
kubectl --context "$CONTEXT" -n default get workflows
```

For registry pulls, add `--set registry=registry.example.org/lab`; configure
registry trust and access separately. The prefix applies to all chart images,
including demo TaskTemplates, **not** arbitrary submitted objects. Disable
local profile persistence with `--set scheduler.persistence.enabled=false`
for `emptyDir` plus the workload ConfigMap. `bwProbe.enabled=false` skips the
startup wait; thermal collection is optional and may find no VM sensor.
`nodeSelector` can pin both control-plane Deployments. Do not expose TCP 8080
outside the trusted data network: nginx serves `/var/lib/ts-data` without auth.

### Configuration

Pass `-f lab.yaml` to the install/upgrade. Defaults keep `adaptive`, one shared
scheduler, round-robin arbitration, global objective and all prediction
switches off. This example selects per-workflow placement:

```yaml
scheduler:
  policy: workflow-rr
  workflowPolicies: {"*": heft-ra-cap, linear-pipeline-1: eft}
  objective: global
  arbitration: round-robin
  transferPredictor: shadow
  contextualPredictions: "off"
  reforecast: "off"
bwProbe:
  sizesMiB: "1,8,32"
controller:
  checkpointClaim: ""  # existing ReadWriteMany PVC in the workload namespace
```

`workflowPolicies` becomes JSON in `TS_WORKFLOW_POLICIES`; keys are Workflow
names, values `eft`, `heft`, `heft-ra-cap` or `adaptive-no-preempt`. Use
`scheduler.policy=fwps-shadow` for non-acting forecasts or `fwps` for selection
instead of assignments. `values.schema.json` lists all modes, including
`ibws`, `adaptive-cost`, `peft`, `adaptive-ra-cap`, `tows`, `iamp`, `fapr`
and `iadcs`. Quote `"off"`/`"on"` in YAML. `transferPredictor` also accepts
`shadow`; legacy `transferLearning: true` requires the predictor off.
The probe size list defaults to empty. Checkpointable tasks need shared RWX
storage for cross-node recovery; K3s local-path is not shared.

**Optional dashboard:** build `docker build -f clientapp/Dockerfile -t ts-client:latest .`
and load it on all nodes (or push with the registry prefix). Pre-create
`ts-system` and Secret `ts-client-auth` there with `TS_API_TOKEN` and optional
`TS_VIEWER_TOKEN` (distinct, at least 24 printable non-space ASCII characters).
Never put tokens in values. Add `--set client.enabled=true` and optionally
`--set client.existingSecret=...`. The client can list nodes, read task and
scheduler logs and manage Workflows. Use
`kubectl --context "$CONTEXT" -n ts-system port-forward svc/ts-client 8080:8080`
or a separately secured TLS endpoint; no public ingress is installed.

Helm installs missing CRDs but does **not** upgrade or remove them. Review
`kubectl --context "$CONTEXT" diff -f crds/` and apply the root CRDs separately
before upgrading existing clusters. After changing CRDs or demo templates,
refresh `charts/ts-scheduler/crds/` and `charts/ts-scheduler/files/tasktemplates.yaml`
from `crds/` and `examples/tasktemplates.yaml`. `helm uninstall ts -n ts-system`
removes chart resources including the profile PVC, not host files, workload
objects created outside Helm, or VMs. Supply the intended `--kube-context`.

### Intel + Mac: dedicated two-VM K3s workflow

`scripts/physical_cluster.py` runs locally on each host, never SSHs to the
other, and **only prints a plan unless `--apply` is passed**. It is separate
from the legacy four-agent scripts and does not read `cluster.env`, rewrite
kubeconfigs, delete VMs, open firewalls or stand up an insecure registry.
Use Python 3.11+, Multipass with a configured bridged network, native Docker
and GNU make on both hosts. Use the same source and K3s version. Each VM needs
3 CPUs, 4 GiB RAM and 24 GiB disk. Permit between VMs TCP 6443 (server),
10250 and 8080 and UDP 8472 (Flannel VXLAN) on a trusted LAN only. Synchronize
clocks and reserve stable bridged IPv4 addresses. No NAT fallback.

1. On **each host** run `python scripts/physical_cluster.py create --host mac --apply`
   (use `intel` on Intel). `info --host mac --apply` reports addresses.
   Obtain a reviewed K3s installer and select a pinned `vX.Y.Z+k3sN` release.
   Example in Bash, with operator-supplied paths and VM IPs:

   ```sh
   lab() { python scripts/physical_cluster.py "$@"; }
   ips=(--mac-ip "$MAC_VM_IP" --intel-ip "$INTEL_VM_IP")
   install_args=("${ips[@]}" --installer "$INSTALLER" --version "$K3S_VERSION")
   # Intel first:
   lab install --host intel "${install_args[@]}" --apply
   # Mac after private handoff of the server's secure agent token:
   lab install --host mac "${install_args[@]}" --token-file "$AGENT_TOKEN_FILE" --apply
   # On each host with HOST_ROLE=mac or intel:
   lab images --host "$HOST_ROLE" --fixed --apply
   ```

   This is a fresh install only. Use protected files outside the checkout
   for `/var/lib/rancher/k3s/server/agent-token` and the admin kubeconfig
   `/etc/rancher/k3s/k3s.yaml`; transfer through an approved secure channel.
   In a dedicated kubeconfig copy use `https://<Intel-VM-IP>:6443`, keep the CA
   and set its current context to the one you pass. No credentials are printed
   by the wrapper. `images` builds each architecture on its own host and loads
   K3s containerd; add `--client` for the dashboard, omit `--fixed` if not
   running analytics. Reusing tags requires rolling existing pods after import.

2. On the operator machine install `requirements.txt`, kubectl and Helm. Both
   nodes run tasks. `check` requires ready rollouts and positive directed
   measurements less than 15 minutes old; wait for the staggered probes.
   `path-test` runs and deletes two ordinary test Pods, checking the entire
   100 MiB zero-filled file in each direction. It does not measure task-to-disk
   performance or establish that a specific DAG crosses hosts.

   ```sh
   target=("${ips[@]}" --kubeconfig "$LAB_CONFIG" --context "$CONTEXT")
   lab deploy "${target[@]}" --apply                 # optional --values lab.yaml
   lab status "${target[@]}" --apply
   lab check "${target[@]}" --apply
   lab path-test "${target[@]}" --apply
   trial=(--fixed --phase development --repetitions 1 --policies adaptive fwps-shadow \
          --transfer-predictor shadow --output results/physical/dev.json)
   lab benchmark "${target[@]}" "${trial[@]}" --apply
   # Only after interruption with a saved calibration:
   lab benchmark "${target[@]}" "${trial[@]}" --resume --apply
   ```

   Benchmark only on an idle, isolated lab with native-loaded images,
   `workloadNamespace=default` and probes enabled. The existing runner replaces
   experiment templates, cleans `ts-exp-*` workflows, pods and files, refreshes
   probes and patches the scheduler. Do not run concurrent trials. The wrapper
   restores scheduler and probe settings on normal exit or caught failure;
   after a hard interruption redeploy original values and verify probes.
   Keep the `.nodes.json` mapping with each result (contains local IPs);
   resume requires identical node identities, addresses, capacity and protocol.
   `--phase final` requires at least three repetitions. `kube-native` additionally
   requires matching native and logical slot counts after reservations; these
   conservative default capacity labels do not guarantee parity.

3. Verify no active work, then on Mac run
   `lab stop --host mac --confirm-idle ts-mac --apply`, then on Intel
   `lab stop --host intel --confirm-idle ts-intel --apply`. Stop is a graceful VM
   stop, not a drain; the operator must confirm idle. Resume with
   `lab start --host intel --apply` then `lab start --host mac --apply`.
   Recheck addresses, rollouts and fresh probe measurements before new work.
