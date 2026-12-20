"""Manage a dedicated two-host K3s lab. Every command is offline until --apply."""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
ARCH = {"ts-mac": "arm64", "ts-intel": "amd64"}
IMAGES = ("control-plane", "fileserver", "bw-probe", "thermal", "task-io", "task-mem", "task-cpu")
SYSTEM = "ts-system"


def run(*command, capture=False, data=None, env=None):
    result = subprocess.run(command, cwd=ROOT, check=True, input=data, env=env,
                            stdout=subprocess.PIPE if capture else None)
    if capture:
        return result.stdout.decode().strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def lan_ip(raw):
    ip = ipaddress.IPv4Address(raw)
    if not any(ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12",
                                                           "192.168.0.0/16")):
        raise argparse.ArgumentTypeError("supply the VM's private bridged IPv4 address")
    return str(ip)


def install(args, name, vm):
    """Install once, using an operator-reviewed installer and a pinned release."""
    require(re.fullmatch(r"v\d+\.\d+\.\d+\+k3s\d+", args.version), "pin a K3s release")
    installer = args.installer.read_bytes()
    require(installer.startswith(b"#!"), "expected a reviewed K3s install script")
    vm("sh", "-c", "test ! -e /usr/local/bin/k3s && test ! -e /etc/rancher/k3s/config.yaml")
    interfaces = json.loads(vm("ip", "-j", "-4", "addr", "show", capture=True))
    ip = args.mac_ip if name == "ts-mac" else args.intel_ip
    iface = [i["ifname"] for i in interfaces if any(
        a["local"] == ip for a in i.get("addr_info", []))]
    require(len(iface) == 1, f"expected one LAN interface on {name} with {ip}")
    env = [f"INSTALL_K3S_VERSION={args.version}"]
    if name == "ts-intel":
        flags = ["server", f"--tls-san={ip}", f"--advertise-address={ip}",
                 "--disable=traefik", "--disable=servicelb"]
    else:
        require(args.token_file and ip != args.intel_ip, "supply --token-file and distinct VM IPs")
        token = args.token_file.read_bytes().strip()
        require(token.startswith(b"K10") and b"::" in token, "use the server's secure agent token")
        vm("python3", "-c", "import socket,sys; socket.create_connection((sys.argv[1],6443),5).close()",
           args.intel_ip)
        token_file = "/etc/rancher/k3s/ts-agent.token"
        vm("sudo", "sh", "-c", f"set -euC; umask 077; mkdir -p /etc/rancher/k3s; cat > {token_file}",
           data=token)
        env += [f"K3S_URL=https://{args.intel_ip}:6443", f"K3S_TOKEN_FILE={token_file}"]
        flags = ["agent"]
    vm("sudo", "env", *env, "sh", "-s", "-", *flags, f"--node-name={name}",
       f"--node-ip={ip}", f"--flannel-iface={iface[0]}", "--node-label=node-type=GENERAL",
       "--node-label=ts.capacity/cpu=1", "--node-label=ts.capacity/memory=2048",
       f"--node-label=ts.io/physical-host={args.host}", data=installer)


def load_images(args, name, vm):
    arch = ARCH[name]
    require(run("docker", "info", "--format", "{{.Architecture}}", capture=True)
            in (arch, {"amd64": "x86_64", "arm64": "aarch64"}[arch]),
            f"use a native {arch} Docker engine")
    run("make", "images", env={**os.environ, "DOCKER_DEFAULT_PLATFORM": f"linux/{arch}"})
    images = [f"ts-{image}:v1" for image in IMAGES]
    extras = []
    if args.fixed:
        extras.append(("ts-task-analytics:v1", ROOT / "tasks" / "task_analytics" / "Dockerfile"))
    if args.client:
        extras.append(("ts-client:latest", ROOT / "clientapp" / "Dockerfile"))
    for tag, dockerfile in extras:
        run("docker", "build", "--platform", f"linux/{arch}", "-t", tag, "-f", dockerfile, ".")
        images.append(tag)
    actual = run("docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}",
                 *images, capture=True)
    require(actual.splitlines() == [f"linux/{arch}"] * len(images), "unexpected image platform")
    archive = ROOT / f"ts-images-{uuid4().hex}.tar"
    remote = f"/home/ubuntu/{archive.name}"
    try:
        run("docker", "save", "-o", archive, *images)
        try:
            run("multipass", "transfer", archive, f"{name}:{remote}")
            vm("sudo", "k3s", "ctr", "images", "import", remote)
        finally:
            vm("rm", "-f", remote)
    finally:
        archive.unlink(missing_ok=True)


def local(args):
    name = f"ts-{args.host}"

    def vm(*command, **options):
        return run("multipass", "exec", name, "--", *command, **options)

    if args.action == "create":
        marker = f"#cloud-config\nwrite_files:\n  - path: /etc/ts-lab-id\n    content: {name}\n"
        run("multipass", "launch", "--name", name, "--bridged", "--cpus", "3",
            "--memory", "4G", "--disk", "24G", "--cloud-init", "-", "24.04",
            data=marker.encode())
        run("multipass", "info", name)
        return
    if args.action in ("start", "info"):
        run("multipass", args.action, name)
        return
    require(vm("cat", "/etc/ts-lab-id", capture=True) == name, "not a script-owned VM")
    if args.action == "stop":
        require(args.confirm_idle == name, f"verify no running work, then --confirm-idle {name}")
        run("multipass", "stop", name)
        return
    require(vm("dpkg", "--print-architecture", capture=True) == ARCH[name],
            f"{name} must be {ARCH[name]}")
    if args.action == "install":
        install(args, name, vm)
    else:
        load_images(args, name, vm)


def inventory(nodes, args):
    expected = {"ts-mac": args.mac_ip, "ts-intel": args.intel_ip}
    require(args.mac_ip != args.intel_ip and set(nodes) == set(ARCH),
            "expected only ts-mac and ts-intel on distinct LAN addresses")
    records = {}
    for name, node in nodes.items():
        meta, status = node["metadata"], node["status"]
        labels = meta["labels"]
        arch = status["nodeInfo"]["architecture"]
        ip = next((a["address"] for a in status["addresses"] if a["type"] == "InternalIP"), None)
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in status["conditions"])
        spec = node.get("spec", {})
        blocked = any(t["effect"] in ("NoSchedule", "NoExecute") for t in spec.get("taints", []))
        require(ready and not blocked and not spec.get("unschedulable"), f"{name} not schedulable")
        require(ip == expected[name] and arch == ARCH[name] and
                labels.get("ts.io/physical-host") == name.removeprefix("ts-") and
                labels.get("node-type") == "GENERAL" and "k3s" in status["nodeInfo"]["kubeletVersion"],
                f"{name}: wrong cluster, architecture, IP or scheduling labels")
        records[name] = {"uid": meta["uid"], "ip": ip, "arch": arch,
                         "cpu": labels["ts.capacity/cpu"], "memoryMi": labels["ts.capacity/memory"]}
    return records


def probes(nodes, now):
    for name, node in nodes.items():
        annotations = node["metadata"].get("annotations", {})
        age = now - int(annotations.get("ts.io/bw-last-probed-at", "0"))
        require(-30 <= age <= 900, f"{name}: missing/stale probe or clock skew; wait for a new round")
        for peer in nodes.keys() - {name}:
            rate = float(annotations.get(f"ts.io/bw-from-{peer}", "0"))
            require(math.isfinite(rate) and rate > 0, f"no usable bandwidth from {peer} to {name}")
            print(f"{peer} -> {name}: {rate:.2f} MiB/s, age {age:.0f}s")


def test_paths(kubectl, records):
    """Download the known 100 MiB probe from an ordinary Pod on the other VM."""
    image = kubectl("-n", SYSTEM, "get", "ds/ts-bw-probe", "-o",
                    "jsonpath={.spec.template.spec.containers[0].image}", capture=True)
    script = """
import http.client, sys, time
start = time.monotonic()
connection = http.client.HTTPConnection(sys.argv[1], 8080, timeout=60)
connection.request('GET', '/_probe.bin')
response = connection.getresponse()
if response.status != 200:
    raise RuntimeError(response.status)
total = 0
while chunk := response.read(1 << 20):
    total += len(chunk)
    if chunk.count(0) != len(chunk):
        raise RuntimeError('corrupt probe')
if total != 100 << 20:
    raise RuntimeError(f'expected 100 MiB, got {total} bytes')
print(f'{total} bytes in {time.monotonic()-start:.3f}s')
"""
    for receiver, source in (("ts-intel", "ts-mac"), ("ts-mac", "ts-intel")):
        name = f"ts-path-{uuid4().hex[:12]}"
        pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name}, "spec": {
            "nodeName": receiver, "restartPolicy": "Never", "activeDeadlineSeconds": 150,
            "automountServiceAccountToken": False, "containers": [{
                "name": "probe", "image": image, "imagePullPolicy": "IfNotPresent",
                "command": ["python3", "-c", script, records[source]["ip"]],
            }]}}
        print(f"Testing {source} -> {receiver}", flush=True)
        kubectl("-n", SYSTEM, "create", "-f", "-", data=json.dumps(pod).encode())
        try:
            kubectl("-n", SYSTEM, "wait", "--for=jsonpath={.status.phase}=Succeeded",
                    f"pod/{name}", "--timeout=160s")
            kubectl("-n", SYSTEM, "logs", name)
        finally:
            kubectl("-n", SYSTEM, "delete", f"pod/{name}", "--ignore-not-found", "--wait=false")


def benchmark(args, records, config, kubectl):
    output = args.output.resolve()
    mapping = output.with_suffix(".nodes.json")
    require(output != mapping and output.suffix == ".json", "use a new .json result path")
    if args.resume:
        require(output.is_file() and mapping.is_file(), "resume needs result and node mapping")
        require(json.loads(mapping.read_text(encoding="utf-8")) == records,
                "physical cluster changed; start a new run")
    else:
        require(not output.exists() and not mapping.exists(), "result exists; use --resume or a new path")
    command = [sys.executable, "run_k8s_experiment.py", "--profile", "physical-k3s",
               "--output", output, "--repetitions", str(args.repetitions), "--phase", args.phase,
               "--policies", *args.policies, "--transfer-predictor", args.transfer_predictor,
               "--workflow-policies", args.workflow_policies, "--seed", str(args.seed),
               "--objective", args.objective, "--arbitration", args.arbitration]
    if args.fixed:
        folder = ROOT / "experiments" / "k8s"
        command.extend(["--templates", folder / "fixed-templates.yaml",
                        "--batch-file", folder / "fixed-batches.yaml"])
    command.extend(["--batches", *(args.batches or (["analytics", "dynamic-priority"]
                                                   if args.fixed else ["priority", "dag"]))])
    if args.resume:
        command.append("--resume")

    # The runner patches the scheduler and extends the probe interval to 24 h.
    # Restore only the environment settings it owns, not whole objects.
    restores = {}
    for resource, keys in {
        "ds/ts-bw-probe": {"TS_PROBE_INTERVAL_S"},
        "deploy/ts-scheduler": {"TS_POLICY", "TS_OBJECTIVE", "TS_ARBITRATION",
                                "TS_WORKFLOW_POLICIES", "TS_TRANSFER_PREDICTOR",
                                "TS_RANDOM_SEED", "TS_PROFILE_PATH", "TS_PROFILE_CONFIGMAP",
                                "TS_PERSIST_INTERVAL_S", "TS_TRANSFER_LEARNING"},
    }.items():
        obj = json.loads(kubectl("-n", SYSTEM, "get", resource, "-o", "json", capture=True))
        require(obj["metadata"]["annotations"]["meta.helm.sh/release-name"] == "ts",
                f"expected chart-managed {resource}")
        container = obj["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e.get("value") for e in container["env"]}
        require(env.get("TS_NAMESPACE") in (None, "default"), "benchmarks require workloadNamespace=default")
        restores[resource] = {"name": container["name"],
                              "env": [{"name": k, "value": env[k]} if k in env
                                      else {"name": k, "$patch": "delete"} for k in sorted(keys)]}
    if not args.resume:
        output.parent.mkdir(parents=True, exist_ok=True)
        with mapping.open("x", encoding="utf-8") as handle:
            json.dump(records, handle, indent=2)
    try:
        run(*command, env={**os.environ, "KUBECONFIG": str(config)})
    finally:
        if not output.exists() and not args.resume:
            mapping.unlink(missing_ok=True)
        for resource, container in restores.items():
            patch = {"spec": {"template": {"spec": {"containers": [container]}}}}
            kubectl("-n", SYSTEM, "patch", resource, "--type=strategic", "-p", json.dumps(patch))


def cluster(args):
    config = args.kubeconfig.resolve(strict=True)
    require(config.is_file() and os.pathsep not in str(config), "provide a single dedicated kubeconfig")
    # The benchmark loads KUBECONFIG's current context, not kubectl's --context.
    current = run("kubectl", "--kubeconfig", config, "config", "current-context", capture=True)
    require(current == args.context, "dedicated kubeconfig's current context must match --context")

    def kubectl(*command, **options):
        return run("kubectl", "--kubeconfig", config, "--context", current, *command, **options)

    endpoint = kubectl("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}",
                       capture=True)
    require(endpoint == f"https://{args.intel_ip}:6443", "unexpected K3s API endpoint")
    listing = json.loads(kubectl("get", "nodes", "-o", "json", "--request-timeout=10s", capture=True))
    nodes = {n["metadata"]["name"]: n for n in listing["items"]}
    records = inventory(nodes, args)
    print(json.dumps(records, indent=2))
    if args.action == "deploy":
        options = ["-f", args.values.resolve(strict=True)] if args.values else []
        run("helm", "upgrade", "--install", "ts", ROOT / "charts" / "ts-scheduler",
            "--namespace", SYSTEM, "--create-namespace", "--kubeconfig", config,
            "--kube-context", current, "--wait", "--timeout", "10m", *options)
        return
    kubectl("-n", SYSTEM, "get", "deployment,daemonset,pods", "-o", "wide")
    if args.action == "status":
        return
    for resource in ("deployment/ts-controller", "deployment/ts-scheduler",
                     "daemonset/ts-fileserver", "daemonset/ts-bw-probe"):
        kubectl("-n", SYSTEM, "rollout", "status", resource, "--timeout=60s")
    probes(nodes, int(time.time()))
    if args.action == "path-test":
        test_paths(kubectl, records)
    if args.action == "benchmark":
        items = json.loads(kubectl("-n", "default", "get", "workflows.ts.io", "-o", "json",
                                   capture=True))["items"]
        for item in items:
            name = item["metadata"]["name"]
            require(item.get("status", {}).get("state") in ("FINISHED", "FAILED") or
                    (args.resume and name.startswith("ts-exp-")),
                    f"active workflow {name}; use a dedicated idle lab")
        benchmark(args, records, config, kubectl)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest="action")
    for action in ("create", "install", "images", "info", "start", "stop",
                   "deploy", "status", "check", "path-test", "benchmark"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--apply", action="store_true", help="execute instead of printing a plan")
        if action in ("create", "install", "images", "info", "start", "stop"):
            cmd.add_argument("--host", choices=("mac", "intel"), required=True)
            cmd.set_defaults(execute=local)
        else:
            cmd.add_argument("--kubeconfig", required=True, type=Path)
            cmd.add_argument("--context", required=True)
            cmd.set_defaults(execute=cluster)
        if action in ("install", "deploy", "status", "check", "path-test", "benchmark"):
            cmd.add_argument("--mac-ip", required=True, type=lan_ip)
            cmd.add_argument("--intel-ip", required=True, type=lan_ip)
        if action in ("images", "benchmark"):
            cmd.add_argument("--fixed", action="store_true", help="include fixed analytics workloads")
        if action == "stop":
            cmd.add_argument("--confirm-idle", required=True, metavar="VM_NAME")
        elif action == "install":
            cmd.add_argument("--installer", type=Path, required=True)
            cmd.add_argument("--version", required=True)
            cmd.add_argument("--token-file", type=Path, help="Mac only: protected secure agent token")
        elif action == "images":
            cmd.add_argument("--client", action="store_true")
        elif action == "deploy":
            cmd.add_argument("--values", type=Path)
        elif action == "benchmark":
            cmd.add_argument("--output", type=Path, required=True)
            cmd.add_argument("--resume", action="store_true")
            cmd.add_argument("--repetitions", type=int, default=3)
            cmd.add_argument("--seed", type=int, default=2026)
            cmd.add_argument("--phase", choices=("development", "final"), default="development")
            cmd.add_argument("--policies", nargs="+", default=["adaptive"])
            cmd.add_argument("--batches", nargs="+")
            cmd.add_argument("--workflow-policies", default="{}")
            cmd.add_argument("--objective", default="global")
            cmd.add_argument("--arbitration", default="round-robin")
            cmd.add_argument("--transfer-predictor", choices=("off", "shadow", "on"), default="off")
    args = parser.parse_args(argv)
    if not args.apply:
        target = f"ts-{args.host}" if args.execute == local else f"{args.context} (ts-mac + ts-intel)"
        print(f"Offline plan: {args.action} on {target}; add --apply to execute")
        return
    try:
        args.execute(args)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
