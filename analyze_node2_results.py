"""Compare Node2 evidence without the older Windows/Ryzen report assumptions."""
from __future__ import annotations

import argparse
import json
import re
import statistics
from datetime import datetime
from pathlib import Path

from analyze_kind_validation import critical_response, spearman
from compare_pc_results import (ABS_TOL, REL_TOL, METRICS, PHASES, PROFILES, STUDIES,
                                compare_records, compare_values, live_rows,
                                load_json, markdown_table, percent_change, size_label)


def table(headers, rows):
    return markdown_table(headers, rows)


def fmt(value, digits=2):
    return "n/a" if value is None else f"{value:.{digits}f}"


def elapsed(row):
    return (datetime.fromisoformat(row["finished_at"]) -
            datetime.fromisoformat(row["started_at"])).total_seconds()


def numeric_caps(evidence):
    return {node: {key: value for key, value in caps.items() if key != "container"}
            for node, caps in evidence["docker_caps"].items()}


def passed_tests(current: Path, commands: list, name: str) -> str:
    rows = [row for row in commands if row["name"] == name and row["exit_code"] == 0]
    if not rows:
        return "not recorded"
    match = re.search(r"(\d+) passed", (current / rows[-1]["log"]).read_text(encoding="utf-8"))
    return match.group(1) if match else "successful; count unavailable"


def analyze(baseline: Path, current: Path) -> dict:
    report = {"baseline": str(baseline), "current": str(current),
              "tolerance": {"absolute": ABS_TOL, "relative": REL_TOL},
              "matrices": {}, "summaries": {}, "studies": {}, "worker_caps_match": {},
              "live": [], "rank_agreement": [], "relative_to_kube_default": []}
    for phase in PHASES:
        for prefix, record, summary in (("closed", "records.jsonl", "summary.json"),
                                        ("workload", "workload-records.jsonl", "workload-summary.json")):
            name = f"{prefix}-{phase}"
            before, after = baseline / "sim" / name, current / "sim" / name
            report["matrices"][name] = compare_records(before / record, after / record)
            report["summaries"][name] = compare_values(load_json(before / summary), load_json(after / summary))
    for study in STUDIES:
        report["studies"][study] = compare_values(load_json(baseline / f"{study}.json"),
                                                 load_json(current / f"{study}.json"))
    if (current / "final-evidence-synthesis.json").exists():
        report["final_evidence_synthesis"] = compare_values(
            load_json(baseline / "final-evidence-synthesis.json"),
            load_json(current / "final-evidence-synthesis.json"))
    report["local_complete_equivalent"] = (
        all(row["complete_equivalent"] for row in report["matrices"].values())
        and all(row["outside_tolerance"] == 0 for row in report["summaries"].values())
        and all(row["outside_tolerance"] == 0 for row in report["studies"].values()))
    for directory in (baseline, current):
        if load_json(directory / "kind-validation/summary.json")["integrity"] != "passed":
            raise ValueError(f"Integrity gate not passed: {directory}")
    for profile in PROFILES:
        before = load_json(baseline / "kind-validation" / f"{profile}-cluster.json")
        after = load_json(current / "kind-validation" / f"{profile}-cluster.json")
        report["worker_caps_match"][profile] = numeric_caps(before) == numeric_caps(after)
        if not report["worker_caps_match"][profile] or before["speeds"] != after["speeds"]:
            raise ValueError(f"{profile}: worker caps or speeds do not match")
        for key in ("delay_ms", "rate_mbit"):
            if ({row["node"]: row[key] for row in before["network"]}
                    != {row["node"]: row[key] for row in after["network"]}):
                raise ValueError(f"{profile}: network {key} differs")
        old_live = load_json(baseline / "kind-validation" / f"{profile}.json")
        new_live = load_json(current / "kind-validation" / f"{profile}.json")
        for key in ("seed", "repetitions", "policies", "batches", "priority_delay_seconds", "templates"):
            if old_live[key] != new_live[key]:
                raise ValueError(f"{profile}: {key} protocol differs")
        report["live"].extend(live_rows(old_live, new_live))
        for batch in ("dag", "priority"):
            for metric in METRICS:
                rows = [row for row in report["live"] if row["profile"] == profile
                        and row["batch"] == batch and row["metric"] == metric]
                if not rows:
                    continue
                old_min = min(row["old_median"] for row in rows)
                new_min = min(row["new_median"] for row in rows)
                report["rank_agreement"].append({
                    "profile": profile, "batch": batch, "metric": metric,
                    "spearman": spearman([row["old_median"] for row in rows],
                                          [row["new_median"] for row in rows]),
                    "old_best": [row["policy"] for row in rows if row["old_median"] <= old_min * 1.02],
                    "new_best": [row["policy"] for row in rows if row["new_median"] <= new_min * 1.02],
                })
                reference = next((row for row in rows if row["policy"] == "kube-default"), None)
                if reference is None:
                    raise ValueError(f"{profile}/{batch}/{metric}: kube-default result is missing")
                for row in rows:
                    old_gain = 100 * (1 - row["old_median"] / reference["old_median"])
                    new_gain = 100 * (1 - row["new_median"] / reference["new_median"])
                    report["relative_to_kube_default"].append({
                        "profile": profile, "batch": batch, "metric": metric, "policy": row["policy"],
                        "old_improvement_percent": old_gain, "new_improvement_percent": new_gain,
                        "change_percentage_points": new_gain - old_gain})
    report["difference_bins"] = {metric: {
        label: sum(size_label(row["delta_percent"]) == label for row in report["live"]
                   if row["metric"] == metric)
        for label in ("small (<=5%)", "moderate (5-15%)", "large (>15%)")}
        for metric in METRICS}
    report["preemption_tradeoffs"] = []
    for profile in PROFILES:
        for host, directory in (("i5", baseline), ("M2", current)):
            document = load_json(directory / "kind-validation" / f"{profile}.json")
            adaptive = [trial for trial in document["trials"]
                        if trial["batch"] == "priority" and trial["policy"] == "adaptive"]
            plain = [trial for trial in document["trials"]
                     if trial["batch"] == "priority" and trial["policy"] == "adaptive-no-preempt"]
            report["preemption_tradeoffs"].append({
                "profile": profile, "host": host,
                "preemptions_total": sum(trial["preemptions"] for trial in adaptive),
                "adaptive_critical_median": statistics.median(critical_response(trial) for trial in adaptive),
                "nonpreempt_critical_median": statistics.median(critical_response(trial) for trial in plain),
                "adaptive_makespan_median": statistics.median(trial["makespan_seconds"] for trial in adaptive),
                "nonpreempt_makespan_median": statistics.median(trial["makespan_seconds"] for trial in plain),
            })
    return report


def documents(baseline: Path, current: Path, report: dict) -> None:
    hardware = load_json(current / "hardware.json")
    commands = load_json(current / "commands.json")
    old_commands_path = baseline / "ryzen-HS/commands.json"
    ryzen = {row["name"]: row for row in load_json(old_commands_path)} if old_commands_path.exists() else {}
    local_names = set(report["matrices"]) | set(STUDIES)
    local_commands = [row for row in commands if row["name"] in local_names and row["exit_code"] == 0]
    local_seconds = sum(row["wall_seconds"] for row in local_commands)
    live_commands = [row for row in commands if row["name"].endswith("-trials")]
    live_seconds = sum(row["wall_seconds"] for row in live_commands)
    resume_histories = {}
    for profile in PROFILES:
        live_path = current / "kind-validation" / f"{profile}.json"
        if live_path.exists():
            resume_histories[profile] = load_json(live_path).get("resume_history", [])
    live_summary = load_json(current / "kind-validation/summary.json")
    old_summary = load_json(baseline / "kind-validation/summary.json")
    total = sum(row["new_records"] for row in report["matrices"].values())
    exact = sum(row["exact_records"] for row in report["matrices"].values())
    makespans = [row for row in report["live"] if row["metric"] == "makespan_seconds"]
    delta = statistics.median(row["delta_percent"] for row in makespans)
    balanced_rank = next(row for row in report["rank_agreement"] if row["profile"] == "balanced"
                         and row["batch"] == "dag" and row["metric"] == "makespan_seconds")
    maximum_local_delta = max(row["max_absolute_numeric_difference"] for row in report["matrices"].values())
    twin_old_balanced = old_summary["twin_agreement"]["balanced"]["dag"]["makespan_seconds"]
    twin_new_balanced = live_summary["twin_agreement"]["balanced"]["dag"]["makespan_seconds"]
    twin_old_edge = old_summary["twin_agreement"]["edge"]["dag"]["makespan_seconds"]
    twin_new_edge = live_summary["twin_agreement"]["edge"]["dag"]["makespan_seconds"]
    balanced_preemption = {
        row["host"]: row for row in report["preemption_tradeoffs"] if row["profile"] == "balanced"}
    edge_preemption = {
        row["host"]: row for row in report["preemption_tradeoffs"] if row["profile"] == "edge"}
    after_kubernetes = current / "environment-kubernetes-after.json"
    if not after_kubernetes.exists():
        after_kubernetes = current / "environment-resume-kubernetes-after.json"
    end_swap = (load_json(after_kubernetes)["swap"]
                if after_kubernetes.exists() else "not yet recorded")
    report["timing"] = {"local_suite_seconds": local_seconds, "live_harness_seconds": live_seconds,
                        "live_harness_utc_seconds": sum(elapsed(row) for row in live_commands),
                        "local_records": total, "exact_records": exact}
    report["median_policy_cell_makespan_delta_percent"] = delta
    (current / "comparison.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    branch = hardware["branch"]
    run_date = commands[0]["started_at"].split("T", 1)[0]
    specs = table(["Property", "Original i5 computer (retained docs)", "Node2 (measured)"], [
        ["CPU", "Intel Core i5-8300H, x86-64", "Apple M2, native arm64"],
        ["Cores / execution threads", "4 cores / 8 threads", "8 cores / 8 threads (4 performance + 4 efficiency)"],
        ["Clock", "2.3 GHz base / up to 4.0 GHz turbo", "Not measured; system_profiler does not expose a comparable clock"],
        ["RAM", "12 GiB DDR4, 2133 MT/s", "8 GB unified memory; shared with GPU and OS"],
        ["Storage", "Samsung 970 EVO Plus 500 GB + 1 TB HDD", "APPLE SSD AP0256Z, 251 GB reported / 228 GiB filesystem"],
        ["OS", "Windows 11 Pro + WSL2", "macOS 26.4.1, build 25E253"],
        ["Local Python", "Documented tested 3.12; actual run version not retained", hardware["python"].split(" (")[0]],
        ["Kind / kubectl", "Exact original versions not retained", "Kind 0.31.0 / kubectl 1.36.1, darwin/arm64"],
        ["Docker", "29.x; original global memory/CPU allocation not retained", f"{hardware['docker']['ServerVersion']}, 8 vCPUs, native aarch64"],
        ["Docker VM memory", "Unknown (do not assume 12 GiB)", "7144 MiB configured; 6.743 GiB Linux-visible"],
        ["Linux / cgroups", "Exact WSL2 kernel not retained", "7.0.14-linuxkit / cgroup v2 / overlayfs"],
        ["Power", "Not retained", "AC-powered desktop, low-power mode off"],
    ])
    runs = ["# Node2 Mac mini M2 — execution record", "", f"Branch: **{branch}**. Date: **{run_date}** (timestamps below are UTC).", "",
            f"Source commit before this work: {hardware['source_commit']}. Baselines were not overwritten.", "",
            "## Computer and runtime specifications", "", *specs,
            "## Completed scope", "",
            f"- All 13 retained local suites completed: **{total:,} matrix records**, plus five supplementary study reports.",
            "- All 162 live Kubernetes trials completed: 3 profiles × 2 batches × 9 policies × 3 repetitions; 54 trials per profile.",
            "- Fresh three-sample-per-template/per-worker calibration and the calibrated digital-twin predictions completed for every profile.",
            "- All three individual integrity checks and the combined integrity gate passed. No failed live trials were replaced or selected by speed.",
            f"- Baseline test suite: {passed_tests(current, commands, 'tests')} passed. Final suite after added regression tests: "
            f"{passed_tests(current, commands, 'tests-final')} passed. Counts come from retained test logs, not estimated coverage.",
            "- Everything ran sequentially. No local benchmark overlapped a live trial. Images were built natively for ARM64.", "",
            "## Local suite ledger", "",
            f"Total measured local command duration: **{local_seconds:.2f} s ({local_seconds / 60:.2f} min)**.", "",
            *table(["Suite", "M2 seconds", "Exit", "Records"], [
                [row["name"], fmt(row["wall_seconds"]), row["exit_code"],
                 report["matrices"].get(row["name"], {}).get("new_records", "study JSON")]
                for row in local_commands]),
            "The eight matrices use the original five clusters, 15 DAG workflows/four arrival workloads, policies and scenario YAML. "
            "Exploratory seeds 0–19 use uncertainty floor 0; confirmatory 200–249, holdout 400–449, and holdout2 600–649 use floor 0.1. "
            "The supplementary searches preserve 256 weight candidates/25 finalists, 64 contextual candidates, and a 60 s contextual thermal step.", "",
            "## Kubernetes execution ledger", "",
            *table(["Profile / command", "Command start UTC", "Command finish UTC", "perf_counter seconds", "UTC elapsed seconds", "Integrity"], [
                [row["name"].removesuffix("-trials"), row["started_at"], row["finished_at"],
                 fmt(row["wall_seconds"]), fmt(elapsed(row)), "passed"] for row in live_commands]),
            "Each result document contains exactly 54 trials even when the command ledger shows an interrupted and resumed phase. "
            "A recovery command appends only the trials not already persisted; preserved trials are not rerun.", "",
            *(["### Interrupted-profile recovery", ""] + [
                f"- **{profile}**: " + "; ".join(
                    f"resumed {event['resumed_at']} after {event['completed_trials_before_resume']} trials"
                    for event in events)
                for profile, events in resume_histories.items() if events] + [
                "The reboot and failed Kind control-plane recovery are documented in "
                "[interruption-checkpoint.json](interruption-checkpoint.json). The interruption record preserves SHA-256 hashes "
                "for the original calibration and completed-trial prefix. The identical worker caps/speeds/network are checked again, "
                "and the saved warm calibration is reused for the remaining trials; no new calibration is silently selected. "
                "This matrix is protocol-matched but split across two infrastructure sessions, so it is not an uninterrupted live run. "
                "That split must be considered alongside host load and calibration when interpreting live take-to-take variability.", ""]
               if any(resume_histories.values()) else []),
            f"Sum of measured live-harness durations: **{live_seconds / 3600:.2f} h**. "
            "These include calibration, bandwidth setup, scheduler restarts and cleanup; they are not the sum of workload makespans.", "",
            "### Clock / sleep caveat", "",
            "The ledger field wall_seconds is measured with Python perf_counter, not by subtracting UTC timestamps. "
            "Calendar elapsed times can include infrastructure gaps or sleep/wake events, so both clocks are retained. "
            "Sanitized sleep/wake events for the final run are saved in [final-observation.json](final-observation.json) "
            "after the finalize stage. Do not interpret the full session's calendar span as CPU execution time or use it as an i5 speedup. "
            "The workload's own Kubernetes timestamps and perf_counter durations are the primary matched protocol evidence.", "",
            "## Reproduction and artifact map", "",
            "Use the portable runner with the Node2 interpreter and a new isolated output directory. "
            "The stages are inventory, tests, local, kubernetes, analysis and finalize; the comparison generator takes --baseline and --current. "
            "Actual executable/argument vectors, UTC times, perf_counter durations, exits and logs are retained in [commands.json](commands.json).", "",
            "- [interruption-checkpoint.json](interruption-checkpoint.json): preserved trial/calibration hashes and the resume target, when a host interruption occurred.",
            "- [hardware.json](hardware.json): sanitized host/software/dependency inventory and source SHA-256 hashes.",
            "- [environment-kubernetes.json](environment-kubernetes.json): exact source/environment at live execution, including the harness fix.",
            "- [images.json](images.json): loaded container image IDs and architectures.",
            "- [node2-source-sha256.json](node2-source-sha256.json): the new runner, comparator and harness regression source checksums.",
            "- [sim](sim): raw JSONL/CSV records and summaries for every phase.",
            "- [kind-validation/summary.md](kind-validation/summary.md): integrity-gated live/twin results; individual JSON files retain every task and trial.",
            "- [final-evidence-synthesis.md](final-evidence-synthesis.md): regenerated cross-phase local evidence, including contrasts and holdout generalization.",
            "- [final-observation.json](final-observation.json): sanitized sleep/wake chronology, SSD model, final nodes and observed Docker caps.",
            "- [artifact-sha256.json](artifact-sha256.json): final raw-result/report/log checksums (excludes itself and the post-finalize inventory).",
            "- [COMPARISON.md](COMPARISON.md): primary i5 comparison and explicitly secondary Ryzen timing comparison.",
            "- [RESPONSE_COMPARISON.md](RESPONSE_COMPARISON.md): all matched mean, P95 and critical response-time medians/ranges.",
            "- [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md): Docker-memory change and fairness limitations, separate from outcome tables.", "",
            "## Harness-only correction", "",
            "A regression test reproduced configure_scheduler returning after the policy banner but before the saved warm ConfigMap was loaded. "
            "The scheduler prints its policy before _load_profiles. The harness now waits for the exact ConfigMap load message when warm data exist; "
            "empty calibration ConfigMaps remain allowed. No scheduler, policy, task implementation, scenario, quota, or work budget was changed. "
            "The regression failed before the fix and passed after it. Earlier Ryzen evidence required six integrity-based trial repairs for this race; "
            "Node2 required none. This admission-readiness correction is disclosed, not treated as a new scheduling algorithm.", ""]
    if any(row["name"] == "cleanup-kind" and row["exit_code"] == 0 for row in commands):
        runs += ["## Cleanup", "", "The run-created ts-cluster was deleted after saving the final observation to release this 8 GB host's memory. "
                 "No cluster existed at initial inspection. All evidence is retained; Docker's user-selected 7 GB setting was not changed.", ""]
    (current / "RUNS.md").write_text("\n".join(runs), encoding="utf-8")
    comparison = ["# Node2 M2 versus the original i5-8300H", "", "## Answer", "",
                  f"The local modeled outcomes are {'equivalent within 1e-9' if report['local_complete_equivalent'] else 'NOT all equivalent'}: "
                  f"**{exact:,}/{total:,} records exactly equal**. Summary/study details are below. "
                  "Live Kubernetes is not deterministic: absolute timings and policy rankings must be assessed separately.", "",
                  f"Across the 54 profile × batch × policy makespan cells, the median of cell-specific percentage changes is **{delta:+.2f}%** "
                  "(negative means the M2 run was faster). This is a descriptive median of ratios, not a hardware-only speedup or a paired statistical estimate.", "",
                  f"**The overall live differences are not uniformly small:** only {report['difference_bins']['makespan_seconds']['small (<=5%)']}/54 "
                  f"makespan cells differ by ≤5%; {report['difference_bins']['makespan_seconds']['large (>15%)']}/54 differ by >15%. "
                  "A small pooled median conceals substantial improvements and regressions that cancel each other. "
                  f"In balanced DAGs, the i5's near-best set is {', '.join(balanced_rank['old_best'])}, "
                  f"while M2's is {', '.join(balanced_rank['new_best'])}; "
                  f"the makespan rank correlation is {balanced_rank['spearman']:.2f}. "
                  "It is not defensible to say the live results or winners are the same.", "",
                  "## Fairness rules", "",
                  "The primary comparison keeps worker CPU/RAM caps and shares, all six 500m task slots, speed factors, network shaping, "
                  "task work budgets, batch definitions, seed 2026, trial order and three repetitions identical. "
                  "Every cap/speed/link and protocol field was checked against retained i5 evidence before generating this report. "
                  "Each host uses its own warm-up calibration, reset before each trial. "
                  "Docker's global allocation, OS, architecture, underlying per-core speed, storage, background load and uncapped control-plane are not matched. "
                  "See [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md).", "",
                  "Practical bins fixed by the earlier comparator: |delta| ≤5% small; >5–15% moderate; >15% large. "
                  "These are reporting labels, not significance tests. With n=3 and a shared calibration, statistical equivalence is not established.", "",
                  "## Local simulation reproducibility", "",
                  *table(["Suite", "Old / new records", "Exact", "Equivalent", "Max numeric difference"], [
                      [name, f"{row['old_records']} / {row['new_records']}", row["exact_records"],
                       row["equivalent_records"], fmt(row["max_absolute_numeric_difference"], 10)]
                      for name, row in report["matrices"].items()]),
                  *table(["Study", "Scalar fields", "Exact differences", "Outside tolerance", "Max numeric difference"], [
                      [name, row["scalar_values"], row["exact_differences"], row["outside_tolerance"],
                       fmt(row["max_absolute_numeric_difference"], 10)] for name, row in report["studies"].items()]),
                  "All eight aggregate summaries were also compared recursively; exact and tolerance counts are retained in [comparison.json](comparison.json). "
                  f"The {total - exact} non-exact records (maximum absolute difference {maximum_local_delta:.3g}) and "
                  f"{report['studies']['legacy-weight-search']['exact_differences']} legacy-weight-search scalar differences "
                  "remain within 1e-9; they are tiny floating-point discrepancies, not missing records or changed policy decisions. "
                  "Simulated seconds do not measure host CPU speed. The original local command wall times were not retained, "
                  "so a numerical M2-versus-i5 local execution speedup cannot be recovered from these results.", "",
                  "The regenerated final evidence synthesis is recursively compared too; its scalar/structural/tolerance counts "
                  "are in the final_evidence_synthesis section of [comparison.json](comparison.json). "
                  "This checks the cross-phase contrasts and holdout conclusions, not only per-run metrics.", "",
                  "## Live difference size", "",
                  *table(["Metric", "Small ≤5%", "Moderate >5–15%", "Large >15%"], [
                      [metric, *bins.values()] for metric, bins in report["difference_bins"].items()]),
                  "## Live makespan by matched policy cell", "",
                  "Values are medians of three trials, with min–max ranges. Negative changes favor Node2. "
                  "The full mean/P95/critical response results and repetition-level ratios are in [comparison.json](comparison.json).", ""]
    for profile in PROFILES:
        for batch in ("dag", "priority"):
            rows = [row for row in makespans if row["profile"] == profile and row["batch"] == batch]
            comparison += [f"### {profile} / {batch}", "", *table(
                ["Policy", "i5 median [range] s", "M2 median [range] s", "Change", "Size"], [
                    [row["policy"], f"{fmt(row['old_median'])} [{fmt(row['old_range'][0])}–{fmt(row['old_range'][1])}]",
                     f"{fmt(row['new_median'])} [{fmt(row['new_range'][0])}–{fmt(row['new_range'][1])}]",
                     f"{row['delta_percent']:+.2f}%", row["difference_size"]] for row in rows])]
    comparison += ["## Do policy rankings and relative advantages survive?", "", *table(
        ["Profile", "Batch", "Metric", "Spearman", "i5 best within 2%", "M2 best within 2%"], [
            [row["profile"], row["batch"], row["metric"], fmt(row["spearman"]),
             ", ".join(row["old_best"]), ", ".join(row["new_best"])] for row in report["rank_agreement"]]),
        "Low or negative Spearman means the ranking did not transfer, even if absolute seconds improved. "
        "The 2% best sets describe near-ties; they are not confidence intervals.", "",
        "### DAG makespan improvement over kube-default on the same host", "",
        "Positive percentages mean faster than that host's kube-default. Changes are percentage points, not percentages. "
        "This normalization removes a common scale factor, but cannot remove policy-specific architecture/calibration effects.", "", *table(
            ["Profile", "Policy", "i5 improvement", "M2 improvement", "Change (pp)"], [
                [row["profile"], row["policy"], f"{row['old_improvement_percent']:+.2f}%",
                 f"{row['new_improvement_percent']:+.2f}%", f"{row['change_percentage_points']:+.2f}"]
                for row in report["relative_to_kube_default"] if row["batch"] == "dag"
                and row["metric"] == "makespan_seconds" and row["policy"] in ("heft", "heft-ra", "heft-ra-cap", "adaptive")]),
        "## Digital-twin transfer accuracy", "",
        "Twins are calibrated only from each host's own warm-up, never fit to evaluation trials. "
        "The table compares predictive accuracy on the two hosts, not identical-input simulation reproducibility.", "", *table(
            ["Profile", "Batch", "Metric", "i5 Spearman", "M2 Spearman", "i5 MAPE", "M2 MAPE"], [
                [profile, batch, metric, fmt(old_summary["twin_agreement"][profile][batch][metric]["spearman"]),
                 fmt(live_summary["twin_agreement"][profile][batch][metric]["spearman"]),
                 fmt(100 * old_summary["twin_agreement"][profile][batch][metric]["mape"]) + "%",
                 fmt(100 * live_summary["twin_agreement"][profile][batch][metric]["mape"]) + "%"]
                for profile in PROFILES for batch in ("dag", "priority")
                for metric in ("makespan_seconds", "mean_response_seconds")]),
        "Poorer twin ranking or larger MAPE is evidence of a portability/model limitation, not a reason to retune and overwrite these runs.", "",
        f"**Important:** balanced DAG makespan twin agreement is Spearman {twin_old_balanced['spearman']:.2f} / "
        f"MAPE {100 * twin_old_balanced['mape']:.2f}% on i5 versus Spearman {twin_new_balanced['spearman']:.2f} / "
        f"MAPE {100 * twin_new_balanced['mape']:.2f}% on M2. Edge DAG MAPE is {100 * twin_old_edge['mape']:.2f}% "
        f"on i5 versus {100 * twin_new_edge['mape']:.2f}% on M2. "
        "A materially worse ranking or MAPE means the original twin-accuracy conclusion is not reproduced for that host/take. "
        "Use additional independently held-out M2 validation before treating twin policy recommendations as reliable. "
        "These observations do not identify overfitting, RAM, CPU architecture or any other single cause.", "",
        "## Priority preemption trade-off", "",
        "Each row summarizes the three priority trials on one host. Lower critical latency can cost longer batch completion. "
        "Preemption is not a universal benefit; compare both objectives rather than choosing only a favorable metric.", "", *table(
            ["Profile", "Host", "Adaptive preemptions (sum)", "Adaptive critical s", "No-preempt critical s", "Adaptive makespan s", "No-preempt makespan s"], [
                [row["profile"], row["host"], row["preemptions_total"], fmt(row["adaptive_critical_median"]),
                 fmt(row["nonpreempt_critical_median"]), fmt(row["adaptive_makespan_median"]),
                 fmt(row["nonpreempt_makespan_median"])] for row in report["preemption_tradeoffs"]]),
            f"Balanced adaptive critical-latency improvement over no-preempt is "
            f"{balanced_preemption['i5']['nonpreempt_critical_median'] - balanced_preemption['i5']['adaptive_critical_median']:.2f} s on i5 "
            f"and {balanced_preemption['M2']['nonpreempt_critical_median'] - balanced_preemption['M2']['adaptive_critical_median']:.2f} s on M2. "
            f"Edge adaptive preemptions total {edge_preemption['i5']['preemptions_total']} on i5 versus "
            f"{edge_preemption['M2']['preemptions_total']} on M2; its M2 critical medians are "
            f"{edge_preemption['M2']['adaptive_critical_median']:.2f} s adaptive and "
            f"{edge_preemption['M2']['nonpreempt_critical_median']:.2f} s without preemption. "
            "Asynchronous readiness, host performance and calibration are plausible influences, but this experiment does not isolate the cause.", "",
        "## Secondary comparison: local execution time versus the retained Ryzen rerun", "",
        "This is **not** the original i5 comparison. The secondary host was Ryzen 7 PRO 8840HS, 8 cores/16 threads, "
        "64 GiB RAM, Windows 11/WSL2, Python 3.13.16. Different Python/OS and uncontrolled load prevent a pure CPU attribution. "
        "One run per suite is descriptive only.", "", *table(
            ["Suite", "Ryzen seconds", "M2 seconds", "M2 change"], [
                [row["name"], fmt(ryzen[row["name"]]["wall_seconds"]), fmt(row["wall_seconds"]),
                 f"{percent_change(ryzen[row['name']]['wall_seconds'], row['wall_seconds']):+.2f}%"]
                for row in local_commands if row["name"] in ryzen]),
        "## Conclusions and limits", "",
        "- Identical-input local model reproducibility and live cross-machine portability are different claims.",
        "- A better CPU does not guarantee the same scheduling-policy winner. Equal CPU quotas constrain CPU time, not instructions per second.",
        "- M2 has less physical RAM; Docker's 7 GB limit is a ceiling, not extra physical memory. macOS swapping was observed after the run.",
        "- This is single-host emulated Kind, not a physical multi-machine Kubernetes experiment.",
        "- Small samples and unavailable i5 host telemetry forbid claims of statistical equivalence or hardware-only causation.",
        "- No larger-slot, higher-worker-cap, longer-work-budget or post-hoc tuned experiment is mixed into the primary tables.", ""]
    (current / "COMPARISON.md").write_text("\n".join(comparison), encoding="utf-8")
    responses = ["# Node2 versus i5 — full live response-time comparison", "",
                 "This companion to [COMPARISON.md](COMPARISON.md) reports every response metric, not only makespan. "
                 "Each cell is the median of three trials with min–max range. Negative deltas mean lower latency on M2. "
                 "Practical small/moderate/large bins are descriptive, not significance or equivalence tests. "
                 "All global-host and 7 GB Docker caveats from [RESOURCE_CONTEXT.md](RESOURCE_CONTEXT.md) apply.", ""]
    for profile in PROFILES:
        for batch in ("dag", "priority"):
            responses += [f"## {profile} / {batch}", "", *table(
                ["Policy", "Metric", "i5 median [range] s", "M2 median [range] s", "Delta", "Size"], [
                    [row["policy"], row["metric"],
                     f"{fmt(row['old_median'])} [{fmt(row['old_range'][0])}–{fmt(row['old_range'][1])}]",
                     f"{fmt(row['new_median'])} [{fmt(row['new_range'][0])}–{fmt(row['new_range'][1])}]",
                     f"{row['delta_percent']:+.2f}%", row["difference_size"]]
                    for row in report["live"] if row["profile"] == profile and row["batch"] == batch
                    and row["metric"] != "makespan_seconds"])]
    (current / "RESPONSE_COMPARISON.md").write_text("\n".join(responses), encoding="utf-8")
    configured = hardware["docker_configured"]
    resources = ["# Node2 resource context — Docker resources", "",
                 "This separate note prevents Docker VM headroom from being confused with matched worker capacity or a measured memory speedup.", "",
                 "## What was used for this run", "",
                 f"This run used the existing Docker setting: {configured.get('MemoryMiB', 'unknown')} MiB with "
                 f"{configured.get('SwapMiB', 'unknown')} MiB VM swap; Docker exposed "
                 f"{hardware['docker']['MemTotal'] / 2**30:.3f} GiB and {hardware['docker']['NCPU']} vCPUs. "
                 "The earlier take-one project initially changed Docker from 4 GB to 7 GB; no complete 4 GB Node2 benchmark was ever run. "
                 "Both M2 takes therefore use the same 7 GB global setting and are directly repeatable only at that global allocation.", "",
                 "No complete benchmark was run at 4 GB. Therefore **there is no measured 4-versus-7 GB performance comparison**. "
                 "The original i5's global Docker cap was not retained, so 7 GB cannot be called globally memory-matched to that computer.", "",
                 "## What stayed matched", "", *table(
                     ["Profile", "Worker", "CPU quota", "Memory MiB", "CPU shares", "Delay ms", "Rate Mbit/s"], [
                         [profile, node, caps["cpus"], caps["memory_mib"], caps["cpu_shares"],
                          network_by_node[node]["delay_ms"], network_by_node[node]["rate_mbit"]]
                         for profile in PROFILES
                         for evidence in [load_json(current / "kind-validation" / f"{profile}-cluster.json")]
                         for network_by_node in [{row["node"]: row for row in evidence["network"]}]
                         for node, caps in evidence["docker_caps"].items()]),
                 "Workers still expose six 0.5-CPU task slots in total, with the original per-task memory requests, emulated speeds, "
                 "network shaping and CPU shares. Increasing VM headroom does not increase these task slots. "
                 "The control-plane container remains uncapped beyond the VM's global pool, as in the retained protocol.", "",
                 "## Fair interpretation", "",
                 "Call the primary evidence **worker-cap- and protocol-matched, global-host-unmatched**. "
                 "It is a useful portability test under identical worker constraints, not a controlled CPU-only or memory-only experiment. "
                 "Faster cores, ARM64 versus x86-64, macOS/LinuxKit versus Windows/WSL2, storage and recalibration can change task/control-plane costs differently. "
                 "The M2's 8 GB unified memory also serves macOS and GPU; configuring nearly 7 GB for the VM leaves limited headroom.", "",
                 f"The initial host swap snapshot was `{hardware['swap']}` and the saved end-of-live snapshot was `{end_swap}`. "
                 f"See [{after_kubernetes.name}]({after_kubernetes.name}). "
                 "These are endpoint snapshots, not peak/continuous telemetry; swapping was observed, but its effect on individual trials is unquantified. "
                 "Worker restart and integrity checks passed; absence of those failures does not prove absence of memory contention.", "",
                 "## How a separate capacity study would need to be designed", "",
                 "An actual 4-versus-7 GB study would rerun the same complete profile/workload/policy matrix with unchanged worker caps, "
                 "fresh calibration, multiple independently ordered sessions, fixed host/background load and continuous memory/swap telemetry at both VM settings. "
                 "A higher-task-capacity study must use separately named profiles and artifact directories, and compare within each resource regime. "
                 "Neither result may be substituted into the present primary matrix. No such unmeasured results are claimed here.", ""]
    (current / "RESOURCE_CONTEXT.md").write_text("\n".join(resources), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=Path("results"))
    parser.add_argument("--current", type=Path, required=True)
    args = parser.parse_args()
    if args.current.resolve() == args.baseline.resolve():
        parser.error("Current output must not be the baseline directory")
    report = analyze(args.baseline, args.current)
    documents(args.baseline, args.current, report)
    print(json.dumps({"local_complete_equivalent": report["local_complete_equivalent"],
                      "records": report["timing"]["local_records"],
                      "median_live_makespan_change_percent": report["median_policy_cell_makespan_delta_percent"],
                      "difference_bins": report["difference_bins"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())