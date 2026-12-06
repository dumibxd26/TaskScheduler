"""Compare repeated M2 benchmark runs and quantify repeat-to-repeat variability."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path

from analyze_kind_validation import critical_response, spearman
from analyze_node2_results import numeric_caps
from compare_pc_results import (METRICS, PHASES, PROFILES, STUDIES, compare_records,
                                compare_values, live_rows, load_json, markdown_table,
                                size_label)


def analyze(previous: Path, current: Path) -> dict:
    report = {
        "previous": str(previous), "current": str(current),
        "matrices": {}, "studies": {}, "worker_caps_match": {},
        "live": [], "rank_agreement": [], "preemption_tradeoffs": [],
        "resume_history": {},
    }
    for phase in PHASES:
        for prefix, filename in (("closed", "records.jsonl"),
                                 ("workload", "workload-records.jsonl")):
            name = f"{prefix}-{phase}"
            report["matrices"][name] = compare_records(
                previous / "sim" / name / filename,
                current / "sim" / name / filename)
    for study in STUDIES:
        report["studies"][study] = compare_values(
            load_json(previous / f"{study}.json"),
            load_json(current / f"{study}.json"))
    report["local_complete_equivalent"] = (
        all(row["complete_equivalent"] for row in report["matrices"].values())
        and all(row["outside_tolerance"] == 0 for row in report["studies"].values()))
    previous_hardware = load_json(previous / "hardware.json")
    current_hardware = load_json(current / "hardware.json")
    previous_docker = previous_hardware["docker"]
    current_docker = current_hardware["docker"]
    report["global_host_match"] = all(previous_docker[key] == current_docker[key] for key in
                                      ("ServerVersion", "Architecture", "NCPU", "MemTotal",
                                       "KernelVersion", "CgroupVersion", "Driver",
                                       "OperatingSystem"))
    if not report["global_host_match"]:
        raise ValueError("Global Docker environment differs between M2 takes")
    for profile in PROFILES:
        before = load_json(previous / "kind-validation" / f"{profile}-cluster.json")
        after = load_json(current / "kind-validation" / f"{profile}-cluster.json")
        report["worker_caps_match"][profile] = (
            numeric_caps(before) == numeric_caps(after)
            and before["speeds"] == after["speeds"]
            and {row["node"]: (row["delay_ms"], row["rate_mbit"])
                 for row in before["network"]}
            == {row["node"]: (row["delay_ms"], row["rate_mbit"])
                for row in after["network"]})
        if not report["worker_caps_match"][profile]:
            raise ValueError(f"{profile}: worker cap, speed or network differs between takes")
        previous_live = load_json(previous / "kind-validation" / f"{profile}.json")
        current_live = load_json(current / "kind-validation" / f"{profile}.json")
        profile_rows = live_rows(previous_live, current_live)
        for row in profile_rows:
            before_trials = sorted((trial for trial in previous_live["trials"]
                                    if trial["batch"] == row["batch"]
                                    and trial["policy"] == row["policy"]),
                                   key=lambda trial: trial["repetition"])
            after_trials = sorted((trial for trial in current_live["trials"]
                                   if trial["batch"] == row["batch"]
                                   and trial["policy"] == row["policy"]),
                                  key=lambda trial: trial["repetition"])
            metric = row["metric"]
            before_values = [critical_response(trial) if metric == "critical_response_seconds"
                             else trial[metric] for trial in before_trials]
            after_values = [critical_response(trial) if metric == "critical_response_seconds"
                            else trial[metric] for trial in after_trials]
            before_values = [value for value in before_values if value is not None]
            after_values = [value for value in after_values if value is not None]
            before_mean = statistics.fmean(before_values)
            after_mean = statistics.fmean(after_values)
            union = max(*row["old_range"], *row["new_range"]) - min(*row["old_range"], *row["new_range"])
            overlap = max(0.0, min(row["old_range"][1], row["new_range"][1])
                          - max(row["old_range"][0], row["new_range"][0]))
            ratios = [value for value in row["paired_ratios"] if value is not None]
            row.update({
                "previous_cv": statistics.pstdev(before_values) / before_mean if before_mean else None,
                "current_cv": statistics.pstdev(after_values) / after_mean if after_mean else None,
                "paired_ratio_mean": statistics.fmean(ratios),
                "paired_ratio_geomean": math.prod(ratios) ** (1 / len(ratios)),
                "range_overlap_fraction": 1.0 if union == 0 else overlap / union,
            })
        report["live"].extend(profile_rows)
        report["resume_history"][profile] = current_live.get("resume_history", [])
        for batch in ("dag", "priority"):
            for metric in METRICS:
                rows = [row for row in report["live"] if row["profile"] == profile
                        and row["batch"] == batch and row["metric"] == metric]
                if not rows:
                    continue
                before_best = min(row["old_median"] for row in rows)
                after_best = min(row["new_median"] for row in rows)
                report["rank_agreement"].append({
                    "profile": profile, "batch": batch, "metric": metric,
                    "spearman": spearman([row["old_median"] for row in rows],
                                          [row["new_median"] for row in rows]),
                    "previous_best": [row["policy"] for row in rows
                                      if row["old_median"] <= before_best * 1.02],
                    "current_best": [row["policy"] for row in rows
                                     if row["new_median"] <= after_best * 1.02],
                })
        before_live = load_json(previous / "kind-validation" / f"{profile}.json")
        after_live = load_json(current / "kind-validation" / f"{profile}.json")
        for policy in ("adaptive", "adaptive-no-preempt"):
            before_trials = [trial for trial in before_live["trials"]
                             if trial["batch"] == "priority" and trial["policy"] == policy]
            after_trials = [trial for trial in after_live["trials"]
                            if trial["batch"] == "priority" and trial["policy"] == policy]
            report["preemption_tradeoffs"].append({
                "profile": profile, "policy": policy,
                "previous_preemptions": sum(trial["preemptions"] for trial in before_trials),
                "current_preemptions": sum(trial["preemptions"] for trial in after_trials),
                "previous_critical_median": statistics.median(
                    critical_response(trial) for trial in before_trials),
                "current_critical_median": statistics.median(
                    critical_response(trial) for trial in after_trials),
            })
    report["difference_bins"] = {metric: {
        label: sum(size_label(row["delta_percent"]) == label for row in report["live"]
                   if row["metric"] == metric)
        for label in ("small (<=5%)", "moderate (5-15%)", "large (>15%)")}
        for metric in METRICS}
    makespans = [row for row in report["live"] if row["metric"] == "makespan_seconds"]
    report["makespan_variability"] = {
        "median_delta_percent": statistics.median(row["delta_percent"] for row in makespans),
        "median_absolute_delta_percent": statistics.median(abs(row["delta_percent"])
                                                            for row in makespans),
        "maximum_absolute_delta_percent": max(abs(row["delta_percent"]) for row in makespans),
        "median_previous_cv": statistics.median(row["previous_cv"] for row in makespans),
        "median_current_cv": statistics.median(row["current_cv"] for row in makespans),
        "median_range_overlap_fraction": statistics.median(
            row["range_overlap_fraction"] for row in makespans),
        "faster_in_current_take": sum(row["delta_percent"] < 0 for row in makespans),
        "slower_in_current_take": sum(row["delta_percent"] > 0 for row in makespans),
    }
    return report


def fmt(value, digits=2):
    return "n/a" if value is None else f"{value:.{digits}f}"


def write_report(previous: Path, current: Path, report: dict) -> None:
    (current / "take-repeat-comparison.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = [row for row in report["live"] if row["metric"] == "makespan_seconds"]
    lines = [
        "# Node2 M2 take-to-take repeatability", "",
        f"Previous take: `{previous}`. Current take: `{current}`.", "",
        "## Answer", "",
        f"The local model is {'equivalent within 1e-9' if report['local_complete_equivalent'] else 'not equivalent'} "
        f"across the repeated run. The current live matrix is **not expected to be exactly repeatable**: "
        f"the median makespan change from take one to take two is {report['makespan_variability']['median_delta_percent']:+.2f}%, "
        f"the median absolute policy-cell change is {report['makespan_variability']['median_absolute_delta_percent']:.2f}%, "
        f"and the largest absolute change is {report['makespan_variability']['maximum_absolute_delta_percent']:.2f}%.", "",
        "## Resource and protocol match", "",
        f"Global Docker/host match: **{'passed' if report['global_host_match'] else 'failed'}**. "
        f"Worker cap/speed/network match: **{sum(report['worker_caps_match'].values())}/{len(PROFILES)} profiles**. "
        "Both runs use the same profiles, schedules, seed 2026, three repetitions, fresh host-local calibration, "
        "six 500m task slots, and per-worker Docker/network limits. This checks repeatability on the same host, "
        "not cross-computer equivalence.", "",
        *(["## Interruption confound", ""] + [
            f"- {profile}: " + "; ".join(
                f"resumed at {event['resumed_at']} after {event['completed_trials_before_resume']} completed trials"
                for event in events)
            for profile, events in report["resume_history"].items() if events] + [
                "A take-two profile with resume history spans infrastructure sessions. Completed trials were not rerun; "
                "the saved warm calibration and exact seeded order were retained. This prevents treating the result as an uninterrupted "
                "same-session repeat, even though worker caps, speeds and network shaping were verified identical.", ""]
           if any(report["resume_history"].values()) else []),
        "## Local repeatability", "", *markdown_table(
            ["Suite", "Previous / current", "Exact", "Equivalent", "Max numeric delta"], [
                [name, f"{row['old_records']} / {row['new_records']}", row["exact_records"],
                 row["equivalent_records"], fmt(row["max_absolute_numeric_difference"], 10)]
                for name, row in report["matrices"].items()]),
        *markdown_table(["Study", "Scalar fields", "Exact differences", "Outside tolerance", "Max delta"], [
            [name, row["scalar_values"], row["exact_differences"], row["outside_tolerance"],
             fmt(row["max_absolute_numeric_difference"], 10)] for name, row in report["studies"].items()]),
        "## Live makespan variability", "", *markdown_table(
            ["Profile", "Batch", "Policy", "Take 1 s", "Take 2 s", "Change", "Size"], [
                [row["profile"], row["batch"], row["policy"], fmt(row["old_median"]),
                 fmt(row["new_median"]), f"{row['delta_percent']:+.2f}%", row["difference_size"]]
                for row in rows]),
        f"Within-take makespan median CV is {100 * report['makespan_variability']['median_previous_cv']:.2f}% "
        f"for take one and {100 * report['makespan_variability']['median_current_cv']:.2f}% for take two; "
        f"the median range-overlap fraction is {report['makespan_variability']['median_range_overlap_fraction']:.2f}. "
        f"Take two was faster in {report['makespan_variability']['faster_in_current_take']}/54 makespan cells and slower in "
        f"{report['makespan_variability']['slower_in_current_take']}/54. These are descriptive n=3 measures, not uncertainty intervals.", "",
        "## Largest makespan drifts", "", *markdown_table(
            ["Profile / batch", "Policy", "Change", "Take 1 CV", "Take 2 CV", "Range overlap", "Geometric ratio"], [
                [f"{row['profile']} / {row['batch']}", row["policy"], f"{row['delta_percent']:+.2f}%",
                 f"{100 * row['previous_cv']:.2f}%", f"{100 * row['current_cv']:.2f}%",
                 fmt(row["range_overlap_fraction"]), fmt(row["paired_ratio_geomean"], 3)]
                for row in sorted(rows, key=lambda item: abs(item["delta_percent"]), reverse=True)[:12]]),
        "## Difference bins", "", *markdown_table(
            ["Metric", "Small ≤5%", "Moderate >5–15%", "Large >15%"], [
                [metric, *bins.values()] for metric, bins in report["difference_bins"].items()]),
        "## Policy-rank stability", "", *markdown_table(
            ["Profile", "Batch", "Metric", "Spearman", "Take 1 best within 2%", "Take 2 best within 2%"], [
                [row["profile"], row["batch"], row["metric"], fmt(row["spearman"]),
                 ", ".join(row["previous_best"]), ", ".join(row["current_best"])]
                for row in report["rank_agreement"]]),
        "## Preemption repeatability", "", *markdown_table(
            ["Profile", "Policy", "Take 1 preemptions", "Take 2 preemptions",
             "Take 1 critical s", "Take 2 critical s"], [
                [row["profile"], row["policy"], row["previous_preemptions"],
                 row["current_preemptions"], fmt(row["previous_critical_median"]),
                 fmt(row["current_critical_median"])] for row in report["preemption_tradeoffs"]]),
        "## Interpretation", "",
        "Identical or tolerance-equivalent local simulation records support deterministic model reproducibility. "
        "Live variability is descriptive evidence from two runs with n=3 per policy cell, not a confidence interval. "
        "Pairing is by repetition within the identical seeded schedule; independent host conditions are assumed, not tested. "
        "CV and range overlap describe trial-to-trial dispersion and do not estimate between-session population variance. "
        "Rank reversals and large repeat changes are warnings that a single live winner is unstable on this host. "
        "Differences cannot be selectively rerun, filtered or retuned for this report; the first complete integrity-passing matrix from each take is retained.", "",
    ]
    (current / "TAKE_REPEATABILITY.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    args = parser.parse_args()
    if args.previous.resolve() == args.current.resolve():
        parser.error("--previous and --current must differ")
    report = analyze(args.previous, args.current)
    write_report(args.previous, args.current, report)
    print(json.dumps(report["makespan_variability"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
