"""
Bandwidth collector — scheduler-side aggregator for the bandwidth matrix.

Polls the bandwidth-probe DaemonSet's exported metrics (or reads inline
observations from initContainer transfer durations) and builds
``ClusterScenario.bandwidth_matrix``.

Until Phase 1 ships the probe DaemonSet, this module provides a no-op
collector that returns the uniform default. The matrix is progressively
refined by real transfer observations (see ``refine_from_transfer``).

See ProblemSpecification.md §2.5 and ImplementationArchitecture.md Part VII.
"""

from __future__ import annotations

import statistics
import threading
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from models.cluster import ClusterScenario


# EMA weight for blending a new observation into the matrix.
_REFINE_ALPHA = 0.1


class BandwidthCollector:
    """Thread-safe bandwidth matrix manager."""

    def __init__(self, default_bw: float = 100.0 * 1024 * 1024):
        self._matrix: Dict[Tuple[str, str], float] = {}
        self._default_bw = default_bw
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Bulk update from probe results (Phase 2 DaemonSet)
    # ------------------------------------------------------------------
    def update_from_probe(self, probed: Dict[Tuple[str, str], float]):
        """Replace entries with fresh probe data (called periodically)."""
        with self._lock:
            self._matrix.update(probed)

    # ------------------------------------------------------------------
    # Online refinement from a real initContainer transfer
    # ------------------------------------------------------------------
    def refine_from_transfer(self, producer_node: str, consumer_node: str,
                             bytes_transferred: int,
                             duration_s: float):
        """Blend an observed transfer into the matrix via EMA."""
        if duration_s <= 0 or bytes_transferred <= 0:
            return
        observed_bw = bytes_transferred / duration_s
        key = (producer_node, consumer_node)
        with self._lock:
            old = self._matrix.get(key, self._default_bw)
            self._matrix[key] = (
                (1.0 - _REFINE_ALPHA) * old + _REFINE_ALPHA * observed_bw
            )

    # ------------------------------------------------------------------
    # Read path
    # ------------------------------------------------------------------
    def get_matrix(self) -> Dict[Tuple[str, str], float]:
        """Return a snapshot of the current matrix (safe to pass around)."""
        with self._lock:
            return dict(self._matrix)

    def apply_to_cluster(self, cluster: ClusterScenario):
        """Copy the current matrix into the cluster's bandwidth_matrix."""
        with self._lock:
            cluster.bandwidth_matrix = dict(self._matrix)


Link = Tuple[str, str]


class TransferModel:
    """Per-link capacity from probes, refined by completed task transfers.

    An observation is normalized to link capacity (``bytes x sharing /
    seconds``), the same meaning as a probe rate, so policies that multiply
    by concurrent pulls do not count the contention twice. The estimate is
    the probe blended with the median of the most recent observations in
    seconds-per-byte, trusting observations more as their count grows.
    """

    def __init__(self, window: int = 20, prior_weight: float = 3.0):
        self.window = window
        self.prior_weight = prior_weight
        self._probe: Dict[Link, float] = {}
        self._observed: Dict[Link, Deque[float]] = {}

    def set_probe(self, matrix: Dict[Link, float]) -> None:
        self._probe = dict(matrix)

    def observe(self, producer: str, consumer: str, size_bytes: float,
                seconds: float, sharing: int = 1) -> Optional[float]:
        if producer == consumer or size_bytes <= 0 or seconds <= 0:
            return None
        capacity = size_bytes * max(1, sharing) / seconds
        self._observed.setdefault(
            (producer, consumer), deque(maxlen=self.window)).append(capacity)
        return capacity

    def observations(self, producer: str, consumer: str) -> int:
        return len(self._observed.get((producer, consumer), ()))

    def estimate(self, producer: str, consumer: str,
                 fallback: Optional[float] = None) -> Optional[float]:
        probe = self._probe.get((producer, consumer), fallback)
        samples = self._observed.get((producer, consumer))
        if not samples:
            return probe
        median = statistics.median(samples)
        if probe is None:
            return median
        weight = len(samples) / (len(samples) + self.prior_weight)
        return 1.0 / ((1.0 - weight) / probe + weight / median)

    def apply(self, cluster: ClusterScenario) -> None:
        """Rebuild the cluster matrix from the probe snapshot plus observations."""
        matrix = dict(self._probe)
        for producer, consumer in self._observed:
            fallback = (min(self._probe.values()) if self._probe
                        else cluster.default_bandwidth_bytes_per_s)
            matrix[(producer, consumer)] = self.estimate(
                producer, consumer, fallback)
        cluster.bandwidth_matrix = matrix
