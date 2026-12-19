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


@dataclass(frozen=True)
class Progress:
    at: float
    received: dict[str, int]
    elapsed: float
    rate: float


class TransferPlan:
    """One serial input queue per Pod, sharing sender egress and receiver ingress."""

    def __init__(self, rates: dict[Link, float], default_rate: float):
        self.rates = rates
        self.default_rate = default_rate
        self.pulls: dict[str, Pull] = {}

    def copy(self) -> TransferPlan:
        plan = TransferPlan(self.rates, self.default_rate)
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
            self.pulls[pod] = Pull(target, remote, delay)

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
                      for pod, p in self.pulls.items() if p.delay <= 0}
            sending = Counter(src for src, _ in active.values())
            receiving = Counter(dst for _, dst in active.values())
            speeds = {
                pod: self.bandwidth(src, dst) / max(sending[src], receiving[dst])
                for pod, (src, dst) in active.items()
            }
            # Reallocate capacity exactly at each start or file completion.
            events = {
                pod: p.delay if p.delay > 0 else
                p.remaining[active[pod][0]] / speeds[pod]
                for pod, p in self.pulls.items()
            }
            step = min(seconds - elapsed, min(events.values()))
            elapsed += step
            for pod, event in events.items():
                pull = self.pulls[pod]
                if pull.delay > 0:
                    self.pulls[pod] = Pull(pull.target, pull.remaining, pull.delay - step)
                    continue
                src = active[pod][0]
                left = pull.remaining.copy()
                if step >= event:
                    del left[src]
                else:
                    left[src] = max(0.0, left[src] - speeds[pod] * step)
                if left:
                    self.pulls[pod] = Pull(pull.target, left)
                else:
                    del self.pulls[pod]
                    finishes[pod] = max(0.0, elapsed - delays[pod])
        return finishes


def _busy_rates(samples: Iterable[tuple[float, float, int]]) -> list[float]:
    """Count overlapping downloads as one busy period, not independent slow links."""
    rates = []
    start = end = size = 0.0
    for at, duration, count in sorted(samples):
        if at >= end:
            if size:
                rates.append(size / (end - start))
            start, size = at, 0
        end = max(end, at + duration)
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
        self.tracked: dict[str, Pull] = {}
        self.progress: dict[str, Progress] = {}
        self.plan: TransferPlan | None = None
        self._updated: float | None = None

    def _advance(self, now: float):
        if self._updated is not None and self.plan is not None:
            self.plan.advance(max(0.0, now - self._updated))
        self._updated = now

    def begin(self, cluster: ClusterScenario, now: float) -> TransferPlan:
        self._advance(now)
        rates = dict(cluster.bandwidth_matrix)
        for link, samples in self.history.items():
            periods = _busy_rates(samples)
            learned = median(periods)
            if link in rates:
                learned = ((PROBE_WEIGHT * rates[link] + len(periods) * learned)
                           / (PROBE_WEIGHT + len(periods)))
            rates[link] = learned
        fallback = min(cluster.bandwidth_matrix.values(), default=cluster.default_bandwidth_bytes_per_s)
        plan = TransferPlan(rates, fallback)
        if self.plan is not None:
            plan.pulls = self.plan.pulls.copy()
        # A partial measurement is a per-copy rate, not a link capacity.
        # Use live aggregate throughput only with fresh readings for all peers.
        groups: dict[Link, list[str]] = {}
        for pod, pull in plan.pulls.items():
            if not pull.delay:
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
        rate = total / elapsed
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
            self.plan.pulls[pod] = Pull(original.target, left)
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
        if (size != expected or not all(isinstance(x, (float, int))
                and math.isfinite(x) and x > 0 for x in (start, duration))
                or start + duration <= start):
            return
        samples = self.history.setdefault((source, target), deque(maxlen=WINDOW))
        samples.append((start, duration, expected))
