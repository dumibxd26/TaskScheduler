"""Portable, measured reproduction of the retained suites; never writes baselines.

Run with the chosen interpreter. Each stage is resumable at successful command
boundaries. Failed experiment files are retained, not silently overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGES = ("ts-control-plane:v1", "ts-fileserver:v1", "ts-bw-probe:v1",
          "ts-thermal:v1", "ts-task-io:v1", "ts-task-mem:v1", "ts-task-cpu:v1")
PHASES = (("exploratory-s0-19", "0:20", "0"),
          ("confirmatory-s200-249", "200:250", "0.1"),
          ("holdout-s400-449", "400:450", "0.1"),
          ("holdout2-s600-649", "600:650", "0.1"))
COMMON = "eft,heft,heft-ra,heft-ra-cap,k8s-default,legacy,legacy-v1,legacy-tuned,adaptive-no-preempt,adaptive"


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def capture(arguments: list[str]) -> str:
    result = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def snapshot() -> dict:
    docker = json.loads(capture(["docker", "info", "--format", "{{json .}} "]))
    tracked = capture(["git", "ls-files"]).splitlines()
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
              for name in tracked if (ROOT / name).is_file()
              and (name.endswith((".py", ".yaml", ".txt")) or "Dockerfile" in name)
              and not name.startswith("results/")}
    hardware = {
        "recorded_at": utc(), "source_commit": capture(["git", "rev-parse", "HEAD"]),
        "branch": capture(["git", "branch", "--show-current"]),
        "python": sys.version, "python_executable": sys.executable,
        "platform": platform.platform(), "architecture": platform.machine(),
        "dependencies": capture([sys.executable, "-m", "pip", "freeze"]).splitlines(),
        "kind": capture(["kind", "version"]),
        "kubectl": json.loads(capture(["kubectl", "version", "--client", "-o", "json"])),
        "docker": {key: docker.get(key) for key in (
            "ServerVersion", "Architecture", "NCPU", "MemTotal", "KernelVersion",
            "CgroupVersion", "Driver", "OperatingSystem")},
        "source_sha256": hashes,
    }
    if sys.platform == "darwin":
        # Exclude serial numbers and UUIDs from the public evidence.
        raw = json.loads(capture(["system_profiler", "SPHardwareDataType", "-json"]))
        row = raw["SPHardwareDataType"][0]
        hardware["hardware"] = {key: value for key, value in row.items()
                                if not any(word in key.lower() for word in ("serial", "uuid", "udid"))}
        hardware["os"] = capture(["sw_vers"])
        hardware["power"] = capture(["pmset", "-g"])
        hardware["memory_pressure"] = capture(["memory_pressure"])
        hardware["swap"] = capture(["sysctl", "vm.swapusage"])
        hardware["disk"] = capture(["df", "-h", str(ROOT)])
        settings = Path.home() / "Library/Group Containers/group.com.docker/settings-store.json"
        if settings.exists():
            config = json.loads(settings.read_text())
            hardware["docker_configured"] = {key: value for key, value in config.items()
                                             if key.lower() in ("memorymib", "cpus", "swapmib")}
    return hardware


class Ledger:
    def __init__(self, output: Path):
        self.output = output
        self.path = output / "commands.json"
        self.rows = json.loads(self.path.read_text()) if self.path.exists() else []

    def run(self, name: str, arguments: list[str], artifact: Path | None = None) -> None:
        previous = [row for row in self.rows if row["name"] == name]
        if previous and previous[-1]["exit_code"] == 0:
            if artifact is not None and not artifact.exists():
                raise RuntimeError(f"Successful {name} is missing its artifact: {artifact}")
            print(f"Already completed: {name}", flush=True)
            return
        if artifact is not None and artifact.exists():
            raise RuntimeError(f"Refusing to overwrite failed/unrecorded artifact: {artifact}")
        attempt = len(previous) + 1
        log = f"{name}.attempt{attempt}.log"
        started, clock = utc(), time.perf_counter()
        print(f"Starting {name} at {started}", flush=True)
        with (self.output / log).open("w", encoding="utf-8") as stream:
            completed = subprocess.run(arguments, cwd=ROOT, stdout=stream,
                                       stderr=subprocess.STDOUT, check=False,
                                       env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
        self.rows.append({"name": name, "executable": arguments[0], "arguments": arguments[1:],
                          "started_at": started, "finished_at": utc(),
                          "wall_seconds": time.perf_counter() - clock,
                          "exit_code": completed.returncode, "log": log})
        write_json(self.path, self.rows)
        print(f"Finished {name}: exit={completed.returncode}, {self.rows[-1]['wall_seconds']:.2f}s", flush=True)
        if completed.returncode:
            print((self.output / log).read_text(encoding="utf-8")[-12000:], flush=True)
            raise RuntimeError(f"{name} failed; retained evidence in {log}")


def local(ledger: Ledger) -> None:
    for phase, seeds, floor in PHASES:
        for mode, prefix, filename in (("run", "closed", "records.jsonl"),
                                        ("workload", "workload", "workload-records.jsonl")):
            name = f"{prefix}-{phase}"
            directory = ledger.output / "sim" / name
            arguments = [sys.executable, "run_experiment_lab.py", mode, "--seeds", seeds,
                         "--sample-uncertainty", "--uncertainty-floor", floor,
                         "--policies", "fcfs,random," + COMMON if floor == "0" else COMMON,
                         "--quiet", "--output", str(directory)]
            if mode == "run" and floor == "0":
                arguments += ["--oracle-max-tasks", "3"]
            ledger.run(name, arguments, directory / filename)
    studies = (
        ("mechanism-studies", "run_mechanism_studies.py", []),
        ("legacy-weight-search", "tune_legacy_weights.py", ["--candidates", "256", "--finalists", "25", "--quiet"]),
        ("legacy-factor-ablation", "run_legacy_ablation.py", ["--seeds", "300:310"]),
        ("legacy-factor-stress", "run_legacy_factor_stress.py", []),
    )
    for name, script, arguments in studies:
        output = ledger.output / f"{name}.json"
        ledger.run(name, [sys.executable, script, *arguments, "--output", str(output)], output)
    output = ledger.output / "contextual-policy-search.json"
    ledger.run("contextual-policy-search", [sys.executable, "tune_contextual_policy.py",
               "--candidates", "64", "--thermal-step", "60", "--quiet", "--profile-output",
               str(ledger.output / "contextual-v1.yaml"), "--report-output", str(output)], output)


def kubernetes(ledger: Ledger, profiles: list[str]) -> None:
    # Match worker quotas; do not change Docker's user-selected global resources.
    ledger.run("build-images", ["make", "images"])
    write_json(ledger.output / "images.json", json.loads(capture(["docker", "image", "inspect", *IMAGES])))
    directory = ledger.output / "kind-validation"
    directory.mkdir(exist_ok=True)
    for profile in profiles:
        output = directory / f"{profile}.json"
        ledger.run(f"{profile}-create", [sys.executable, "kind_lab.py", "create", profile,
                   "--record", str(directory / f"{profile}-cluster.json")])
        ledger.run(f"{profile}-load", ["make", "load"])
        ledger.run(f"{profile}-apply", ["kubectl", "apply", "-k", "."])
        for kind, names in (("deployment", ("ts-controller", "ts-scheduler")),
                            ("daemonset", ("ts-fileserver", "ts-bw-probe", "ts-thermal"))):
            for name in names:
                ledger.run(f"{profile}-rollout-{name}", ["kubectl", "-n", "ts-system", "rollout",
                           "status", f"{kind}/{name}", "--timeout=240s"])
        ledger.run(f"{profile}-trials", [sys.executable, "run_k8s_experiment.py", "--profile", profile,
                   "--repetitions", "3", "--seed", "2026", "--transfer-learning", "off",
                   "--output", str(output)], output)
        ledger.run(f"{profile}-twin", [sys.executable, "kind_twin_predict.py", str(output)],
                   directory / f"{profile}-twin.json")
        ledger.run(f"{profile}-integrity", [sys.executable, "analyze_kind_validation.py",
                   "--results-dir", str(directory), "--profiles", profile])
    ledger.run("kind-analysis", [sys.executable, "analyze_kind_validation.py",
               "--results-dir", str(directory), "--profiles", *profiles])


def resume_kubernetes(ledger: Ledger, profiles: list[str]) -> None:
    directory = ledger.output / "kind-validation"
    directory.mkdir(exist_ok=True)
    for profile in profiles:
        output = directory / f"{profile}.json"
        recovering = output.exists()
        prefix = f"{profile}-recovery" if recovering else profile
        if recovering:
            document = json.loads(output.read_text(encoding="utf-8"))
            if document.get("completed_at") and not document.get("error"):
                print(f"Already complete: {profile}", flush=True)
                continue
            if not document.get("calibration", {}).get("profiles_json"):
                raise RuntimeError(f"{profile} has no saved calibration; cannot resume")
            original_cluster = directory / f"{profile}-cluster.json"
            archived_cluster = directory / f"{profile}-cluster-before-interruption.json"
            if not archived_cluster.exists():
                shutil.copy2(original_cluster, archived_cluster)
        ledger.run(f"{prefix}-create", [sys.executable, "kind_lab.py", "create", profile,
                   "--record", str(directory / f"{profile}-cluster.json")])
        ledger.run(f"{prefix}-load", ["make", "load"])
        ledger.run(f"{prefix}-apply", ["kubectl", "apply", "-k", "."])
        for kind, names in (("deployment", ("ts-controller", "ts-scheduler")),
                            ("daemonset", ("ts-fileserver", "ts-bw-probe", "ts-thermal"))):
            for name in names:
                ledger.run(f"{prefix}-rollout-{name}", ["kubectl", "-n", "ts-system", "rollout",
                           "status", f"{kind}/{name}", "--timeout=240s"])
        trial_arguments = [sys.executable, "run_k8s_experiment.py", "--profile", profile,
                           "--repetitions", "3", "--seed", "2026", "--transfer-learning", "off",
                           "--output", str(output)]
        if recovering:
            trial_arguments.append("--resume")
        ledger.run(f"{prefix}-trials", trial_arguments, None if recovering else output)
        ledger.run(f"{prefix}-twin", [sys.executable, "kind_twin_predict.py", str(output)],
                   directory / f"{profile}-twin.json")
        ledger.run(f"{prefix}-integrity", [sys.executable, "analyze_kind_validation.py",
                   "--results-dir", str(directory), "--profiles", profile])
    ledger.run("kind-analysis-after-resume", [sys.executable, "analyze_kind_validation.py",
               "--results-dir", str(directory), "--profiles", *profiles])


def analysis(ledger: Ledger, previous: Path | None = None) -> None:
    arguments = [sys.executable, "analyze_final_evidence.py"]
    for phase, _, _ in PHASES:
        short = phase.split("-s")[0]
        for prefix, filename in (("closed", "records.jsonl"), ("workload", "workload-records.jsonl")):
            arguments += [f"--{prefix}-{short}", str(ledger.output / "sim" / f"{prefix}-{phase}" / filename)]
    synthesis = ledger.output / "final-evidence-synthesis.json"
    ledger.run("final-evidence-synthesis", [*arguments, "--output", str(synthesis)], synthesis)
    ledger.run("node2-comparison", [sys.executable, "analyze_node2_results.py", "--baseline", "results",
               "--current", str(ledger.output)])
    if previous is not None:
        repeat = [sys.executable, "analyze_node2_repeat.py", "--previous", str(previous),
                  "--current", str(ledger.output)]
        ledger.run("take-repeat-comparison", repeat,
                   ledger.output / "take-repeat-comparison.json")
    ledger.run("tests-final", [sys.executable, "-m", "pytest", "-q", "tests", "test_simulation.py",
                              "--import-mode=importlib"])
    provenance = {}
    for name in ("run_node2_benchmarks.py", "analyze_node2_results.py", "analyze_node2_repeat.py",
                 "run_k8s_experiment.py", "tests/test_node2_benchmarks.py"):
        provenance[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    write_json(ledger.output / "node2-source-sha256.json", provenance)


def finalize(ledger: Ledger, previous: Path | None = None) -> None:
    if not any(row["name"].endswith("-create") and row["exit_code"] == 0 for row in ledger.rows):
        raise RuntimeError("No run-owned cluster creation is recorded; refusing cleanup")
    ledger.run("tests-release", [sys.executable, "-m", "pytest", "-q", "tests", "test_simulation.py",
                                "--import-mode=importlib"])
    clusters = capture(["kind", "get", "clusters"]).splitlines()
    observation = {"recorded_at": utc(), "clusters": clusters}
    if "ts-cluster" in clusters:
        observation["nodes"] = json.loads(capture(["kubectl", "get", "nodes", "-o", "json"]))
        names = capture(["docker", "ps", "--filter", "label=io.x-k8s.kind.cluster=ts-cluster",
                         "--format", "{{.Names}}"]).splitlines()
        inspected = json.loads(capture(["docker", "inspect", *names]))
        observation["containers"] = [{"name": row["Name"], "image_id": row["Image"],
                                      "limits": {key: row["HostConfig"][key] for key in
                                                 ("NanoCpus", "CpuShares", "Memory", "MemorySwap")}}
                                     for row in inspected]
    if sys.platform == "darwin":
        power_log = capture(["pmset", "-g", "log"])
        # Retain only event timestamp and class, excluding device identifiers.
        observation["sleep_wake_events"] = [
            {"timestamp": match.group(1), "event": match.group(2)}
            for line in power_log.splitlines()
            if (match := re.match(r"(\d{4}-\d{2}-\d{2} \d\d:\d\d:\d\d \+\d{4}) (Sleep|Wake|DarkWake)\s", line))]
        storage = capture(["system_profiler", "SPNVMeDataType"])
        observation["storage"] = [line.strip() for line in storage.splitlines()
                                  if any(key in line for key in ("Capacity:", "Model:", "TRIM Support:"))]
    write_json(ledger.output / "final-observation.json", observation)
    # This run began with no Kind clusters. Release the cluster created by it.
    if "ts-cluster" in clusters:
        ledger.run("cleanup-kind", ["kind", "delete", "cluster", "--name", "ts-cluster"])
    ledger.run("verify-baselines-unchanged", ["git", "diff", "--exit-code", "--", "results/sim",
               "results/kind-validation", *[f"results/{name}.json" for name in
               ("mechanism-studies", "legacy-weight-search", "legacy-factor-ablation",
                "legacy-factor-stress", "contextual-policy-search")]])
    ledger.run("node2-final-documents", [sys.executable, "analyze_node2_results.py", "--baseline", "results",
               "--current", str(ledger.output)])
    if previous is not None:
        ledger.run("take-repeat-final-documents", [sys.executable, "analyze_node2_repeat.py",
                   "--previous", str(previous), "--current", str(ledger.output)])
    write_json(ledger.output / "node2-source-sha256.json", {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in ("run_node2_benchmarks.py", "analyze_node2_results.py", "analyze_node2_repeat.py",
                     "run_k8s_experiment.py", "tests/test_node2_benchmarks.py")})
    write_json(ledger.output / "artifact-sha256.json", {
        str(path.relative_to(ledger.output)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(ledger.output.rglob("*")) if path.is_file()
        and path.name not in ("artifact-sha256.json", "environment-finalize-after.json")})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("inventory", "tests", "local", "kubernetes",
                                           "resume-kubernetes", "analysis", "finalize"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profiles", nargs="+", choices=("balanced", "homogeneous", "edge"),
                        default=["balanced", "homogeneous", "edge"])
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    previous = args.previous.resolve() if args.previous else None
    protected = {ROOT / "results", ROOT / "results/ryzen-HS", ROOT / "results/node2-m2"}
    if output in protected and output != ROOT / "results/node2-m2-take2":
        parser.error("A separate result directory is required")
    if previous is not None and previous == output:
        parser.error("--previous and --output must differ")
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / f"environment-{args.stage}.json", snapshot())
    if not (output / "hardware.json").exists():
        write_json(output / "hardware.json", snapshot())
    ledger = Ledger(output)
    if args.stage == "tests":
        ledger.run("tests", [sys.executable, "-m", "pytest", "-q", "tests", "test_simulation.py",
                            "--import-mode=importlib"])
    elif args.stage == "local":
        local(ledger)
    elif args.stage == "kubernetes":
        kubernetes(ledger, args.profiles)
    elif args.stage == "resume-kubernetes":
        resume_kubernetes(ledger, args.profiles)
    elif args.stage == "analysis":
        analysis(ledger, previous)
    elif args.stage == "finalize":
        finalize(ledger, previous)
    write_json(output / f"environment-{args.stage}-after.json", snapshot())
    print(f"Completed {args.stage}: {output}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())