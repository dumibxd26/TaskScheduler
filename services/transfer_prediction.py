"""Directed transfer estimates for live placement and shadow measurement.

Time in a plan is scheduler time. Receiver timestamps are used only to
identify overlapping observations on the same directed link.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import dataclass
from statistics import median
from typing import Iterable

from models.cluster import ClusterScenario
from models.profile import estimate_recent


Link = tuple[str, str]
MODES = ("off", "shadow", "on")
WINDOW = 20
PROBE_WEIGHT = 3
PROGRESS_TTL_S = 3.0


@dataclass(frozen=True)
class Pull:
    target: str
    remaining: dict[str, float]
    delay: float = 0.0
    setup: float = 0.0


@dataclass(frozen=True)
class Progress:
    at: float
    received: dict[str, int]
    elapsed: float
    rate: float


class TransferPlan:
    """One serial input queue per Pod, sharing sender egress and receiver ingress."""

    def __init__(self, rates: dict[Link, float], default_rate: float,
                 setup: dict[Link, float] | None = None):
        self.rates = rates
        self.default_rate = default_rate
        self.setup = setup or {}
        self.pulls: dict[str, Pull] = {}

    def copy(self) -> TransferPlan:
        plan = TransferPlan(self.rates, self.default_rate, self.setup)
        plan.pulls = self.pulls.copy()
        return plan

    def bandwidth(self, source: str, target: str) -> float:
        rate = self.rates.get((source, target), self.default_rate)
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError(f"Invalid bandwidth from {source} to {target}: {rate}")
        return rate

    def add(self, pod: str, target: str, inputs: dict[str, int], delay: float = 0.0):
        remote = {node: size for node, size in inputs.items()
                  if node != target and size > 0}
        if remote:
            setup = self.setup.get((next(iter(remote)), target), 0.0)
            self.pulls[pod] = Pull(target, remote, delay, setup)

    def estimate(self, pod: str, target: str, inputs: dict[str, int], delay: float) -> float:
        if not any(src != target and size > 0 for src, size in inputs.items()):
            return 0.0
        candidate = self.copy()
        candidate.add(pod, target, inputs, delay)
        return candidate.advance(math.inf)[pod]

    def durations(self) -> dict[str, float]:
        """Transfer-only seconds. A later reservation can also delay earlier ones."""
        return self.copy().advance(math.inf)

    def advance(self, seconds: float) -> dict[str, float]:
        elapsed = 0.0
        finishes = {}
        delays = {pod: pull.delay for pod, pull in self.pulls.items()}
        while self.pulls and elapsed < seconds:
            active = {pod: (next(iter(p.remaining)), p.target)
                      for pod, p in self.pulls.items() if p.delay <= 0 and p.setup <= 0}
            sending = Counter(src for src, _ in active.values())
            receiving = Counter(dst for _, dst in active.values())
            speeds = {
                pod: self.bandwidth(src, dst) / max(sending[src], receiving[dst])
                for pod, (src, dst) in active.items()
            }
            # Reallocate capacity exactly at each start or file completion.
            events = {
                pod: p.delay if p.delay > 0 else p.setup if p.setup > 0 else
                p.remaining[active[pod][0]] / speeds[pod]
                for pod, p in self.pulls.items()
            }
            step = min(seconds - elapsed, min(events.values()))
            elapsed += step
            for pod, event in events.items():
                pull = self.pulls[pod]
                if pull.delay > 0:
                    self.pulls[pod] = Pull(pull.target, pull.remaining, pull.delay - step,
                                           pull.setup)
                    continue
                if pull.setup > 0:
                    self.pulls[pod] = Pull(pull.target, pull.remaining, setup=pull.setup - step)
                    continue
                src = active[pod][0]
                left = pull.remaining.copy()
                if step >= event:
                    del left[src]
                else:
                    left[src] = max(0.0, left[src] - speeds[pod] * step)
                if left:
                    setup = (self.setup.get((next(iter(left)), pull.target), 0.0)
                             if src not in left else 0.0)
                    self.pulls[pod] = Pull(pull.target, left, setup=setup)
                else:
                    del self.pulls[pod]
                    finishes[pod] = max(0.0, elapsed - delays[pod])
        return finishes


def _positive(value) -> bool:
    return (type(value) is int and 0 < value < 2 ** 63
            or type(value) is float and math.isfinite(value) and value > 0)


def _valid_sample(start, duration, size) -> bool:
    return (type(size) is int and all(_positive(x) for x in (start, duration, size))
            and start < start + duration < math.inf and math.isfinite(size / duration))


def _calibrate(points: list) -> tuple[float, float] | None:
    """Robust fit of seconds = setup + bytes / rate from bounded Range probes."""
    if not isinstance(points, (list, tuple)):
        return None
    pairs = sorted((p[0], p[1]) for p in points[:WINDOW]
                   if isinstance(p, (list, tuple)) and len(p) == 2
                   and type(p[0]) is int and _positive(p[0]) and _positive(p[1]))
    slopes = [(t2 - t1) / (b2 - b1) for i, (b1, t1) in enumerate(pairs)
              for b2, t2 in pairs[i + 1:] if b2 > b1]
    if not slopes:
        return None
    slope = median(slopes)
    if slope <= 0 or not math.isfinite(slope):
        return None
    setup = median(t - b * slope for b, t in pairs)
    if setup < 0:
        setup = 0.0
        slope = median(t / b for b, t in pairs)
    if slope <= 0 or not _positive(1.0 / slope) or not math.isfinite(setup):
        return None
    return 1.0 / slope, setup


def _busy_rates(samples: Iterable[tuple[float, float, int]], setup: float = 0.0) -> list[float]:
    """Count overlapping downloads as one busy period, not independent slow links."""
    rates = []
    start = end = size = 0.0
    for at, duration, count in sorted(samples):
        finish = at + duration
        if at + setup < finish:
            at += setup
        if at >= end:
            if size:
                rates.append(size / (end - start))
            start, size = at, 0
        end = max(end, finish)
        size += count
    if size:
        rates.append(size / (end - start))
    return rates


class TransferPredictor:
    """Owned by the scheduler under its state lock. Only successful binds commit."""

    def __init__(self, mode: str):
        if mode not in ("shadow", "on"):
            raise ValueError(f"Invalid transfer predictor mode: {mode!r}")
        self.mode = mode
        self.history: dict[Link, deque[tuple[float, float, int]]] = {}
        self.calibration: dict[Link, tuple[float, float]] = {}
        self.tracked: dict[str, Pull] = {}
        self.progress: dict[str, Progress] = {}
        self.plan: TransferPlan | None = None
        self._updated: float | None = None

    def set_calibration(self, measurements: dict[Link, list]):
        """Replace the directed probe snapshot; never blend snapshots repeatedly."""
        self.calibration = {
            link: fit for link, points in measurements.items()
            if link[0] != link[1] and (fit := _calibrate(points)) is not None
        }

    def export_history(self) -> dict:
        """Persist completed measurements only, not reservations or live progress."""
        return {"version": 1, "links": [
            {"source": src, "target": dst, "samples": [list(s) for s in samples]}
            for (src, dst), samples in sorted(self.history.items())
        ]}

    def load_history(self, data) -> None:
        """Restore a snapshot idempotently; ignore malformed or future records."""
        if (not isinstance(data, dict) or data.get("version") != 1
                or not isinstance(data.get("links"), list)):
            return
        history = {}
        for record in data["links"]:
            if not isinstance(record, dict):
                continue
            src, dst, samples = record.get("source"), record.get("target"), record.get("samples")
            if (not all(isinstance(n, str) and n for n in (src, dst))
                    or src == dst or not isinstance(samples, list)):
                continue
            valid = deque((tuple(s) for s in samples[-WINDOW:]
                           if isinstance(s, (list, tuple)) and len(s) == 3 and _valid_sample(*s)),
                          maxlen=WINDOW)
            if valid:
                history[src, dst] = valid
        self.history = history

    def _estimate(self, link: Link):
        setup = self.calibration.get(link, (0.0, 0.0))[1]
        return estimate_recent(_busy_rates(self.history.get(link, ()), setup), 0.0)

    def diagnostics(self, source: str, target: str) -> dict:
        link = source, target
        estimate = self._estimate(link)
        return {
            "calibrated": link in self.calibration,
            "setup_s": self.calibration.get(link, (0.0, 0.0))[1],
            "busy_periods": estimate.samples, "confidence": estimate.confidence,
            "uncertainty_bytes_s": estimate.uncertainty, "drift": estimate.drifting,
        }

    def _advance(self, now: float):
        if self._updated is not None and self.plan is not None:
            self.plan.advance(max(0.0, now - self._updated))
        self._updated = now

    def begin(self, cluster: ClusterScenario, now: float) -> TransferPlan:
        self._advance(now)
        rates = dict(cluster.bandwidth_matrix)
        setup = {}
        for link, (rate, offset) in self.calibration.items():
            rates[link] = rate
            setup[link] = offset
        for link in self.history:
            estimate = self._estimate(link)
            learned = estimate.value
            if link in rates and not estimate.drifting:
                learned = ((PROBE_WEIGHT * rates[link] + estimate.samples * learned)
                           / (PROBE_WEIGHT + estimate.samples))
            rates[link] = learned
        fallback = min(cluster.bandwidth_matrix.values(), default=cluster.default_bandwidth_bytes_per_s)
        plan = TransferPlan(rates, fallback, setup)
        if self.plan is not None:
            plan.pulls = self.plan.pulls.copy()
        # A partial measurement is a per-copy rate, not a link capacity.
        # Use live aggregate throughput only with fresh readings for all peers.
        groups: dict[Link, list[str]] = {}
        for pod, pull in plan.pulls.items():
            if not pull.delay and not pull.setup:
                groups.setdefault((next(iter(pull.remaining)), pull.target), []).append(pod)
        senders = Counter(src for src, _ in groups)
        receivers = Counter(dst for _, dst in groups)
        for link, peers in groups.items():
            if senders[link[0]] > 1 or receivers[link[1]] > 1:
                continue  # cross-link sharing would discount observed rates twice
            if all(pod in self.progress and now - self.progress[pod].at <= PROGRESS_TTL_S
                   and len(self.tracked[pod].remaining) == 1 for pod in peers):
                rates[link] = sum(self.progress[pod].rate for pod in peers)
        self.plan = plan
        return plan.copy()

    def bind(self, pod: str, target: str, inputs: dict[str, int], delay: float):
        assert self.plan is not None
        self.plan.add(pod, target, inputs, delay)
        if pod in self.plan.pulls:
            self.tracked[pod] = self.plan.pulls[pod]

    def update(self, pod: str, received: dict[str, int], elapsed: float, now: float) -> bool:
        """Replace extrapolation with cumulative byte counts, never log-poll deltas."""
        original = self.tracked[pod]
        if (not isinstance(received, dict) or not received
                or not math.isfinite(elapsed) or elapsed <= 0
                or any(src not in original.remaining or type(size) is not int
                       or not 0 < size <= original.remaining[src]
                       for src, size in received.items())):
            raise ValueError(f"Invalid transfer progress for {pod}")
        total = sum(received.values())
        previous = self.progress.get(pod)
        rate = total / (elapsed - original.setup if elapsed > original.setup else elapsed)
        if previous is not None:
            if (elapsed <= previous.elapsed or total <= sum(previous.received.values())
                    or any(received.get(src, 0) < size
                           for src, size in previous.received.items())):
                return False
            rate = (total - sum(previous.received.values())) / (elapsed - previous.elapsed)
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError(f"Invalid throughput for {pod}")
        self._advance(now)
        assert self.plan is not None
        left = {src: size - received.get(src, 0) for src, size in original.remaining.items()
                if size > received.get(src, 0)}
        if left:
            src = next(iter(left))
            setup = 0.0 if src in received else self.plan.setup.get((src, original.target), 0.0)
            self.plan.pulls[pod] = Pull(original.target, left, setup=setup)
            self.progress[pod] = Progress(now, received, elapsed, rate)
            return True
        self.discard(pod)
        return False

    def discard(self, pod: str):
        self.tracked.pop(pod, None)
        self.progress.pop(pod, None)
        if self.plan is not None:
            self.plan.pulls.pop(pod, None)

    def observe(self, inputs: dict[str, int], target: str, metrics: dict):
        """Learn only unambiguous successful remote copies with matching byte counts."""
        remote = [(node, count) for node, count in inputs.items()
                  if node != target and count > 0]
        if len(remote) != 1:
            return
        source, expected = remote[0]
        size = metrics.get("remote_bytes", metrics.get("io_bytes_read"))
        start = metrics.get("transfer_started_at_epoch", metrics.get("started_at_epoch"))
        duration = metrics.get("transfer_seconds")
        if size != expected or not _valid_sample(start, duration, expected):
            return
        samples = self.history.setdefault((source, target), deque(maxlen=WINDOW))
        samples.append((start, duration, expected))
