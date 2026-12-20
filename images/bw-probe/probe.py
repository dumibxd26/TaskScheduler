"""
Publish directed peer-to-self download rates as ``ts.io/bw-from-<peer>``.
Optionally collect smaller Range requests on first contact with each peer
for a transfer setup + throughput estimate (``ts.io/bw-calibration``).
"""

from __future__ import annotations

import json
import os
import socket
import time
import urllib.request
from typing import Dict, List

from kubernetes import client, config
from kubernetes.client.rest import ApiException


NAMESPACE = os.environ.get("TS_NAMESPACE", "ts-system")
SELF_NODE = os.environ.get("TS_NODE_NAME", socket.gethostname())
INTERVAL_S = float(os.environ.get("TS_PROBE_INTERVAL_S", "600"))
# Probes from different nodes must not overlap, or concurrent downloads share
# a source's egress and every pair is under-measured. Each node waits
# index * STAGGER_S (index in the sorted node list) before its round.
STAGGER_S = float(os.environ.get("TS_PROBE_STAGGER_S", "0"))
PROBE_PORT = int(os.environ.get("TS_FILESERVER_PORT", "8080"))
PROBE_PATH = os.environ.get("TS_PROBE_PATH", "/_probe.bin")
PROBE_BYTES = int(os.environ.get("TS_PROBE_BYTES", str(100 * 1024 * 1024)))
TIMEOUT_S = float(os.environ.get("TS_PROBE_TIMEOUT_S", "60"))
MIB = 1024 * 1024


def _probe_sizes(raw: str) -> list[int]:
    """Extra initial sizes; always retain the regular full-file probe."""
    sizes = {int(s.strip()) * MIB for s in raw.split(",") if s.strip()}
    if len(sizes) > 8 or any(s <= 0 or s > PROBE_BYTES for s in sizes):
        raise ValueError("TS_PROBE_SIZES_MIB needs up to eight positive sizes within the probe file")
    return sorted(sizes - {PROBE_BYTES})


def _load_k8s():
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


def _list_peer_nodes(core: client.CoreV1Api) -> List[Dict[str, str]]:
    """Return [{name, internal_ip}, ...] for every node except self."""
    nodes = core.list_node().items
    out: List[Dict[str, str]] = []
    for n in nodes:
        if n.metadata.name == SELF_NODE:
            continue
        ip = None
        for addr in (n.status.addresses or []):
            if addr.type == "InternalIP":
                ip = addr.address
                break
        if ip is None:
            continue
        out.append({"name": n.metadata.name, "ip": ip})
    return out


def _measure_bw(peer_ip: str, size_bytes: int | None = None) -> float:
    """Fetch the probe file or a prefix and return MiB/s, or 0.0 on error."""
    url = f"http://{peer_ip}:{PROBE_PORT}{PROBE_PATH}"
    t0 = time.perf_counter()
    bytes_read = 0
    try:
        req = urllib.request.Request(url)
        if size_bytes is not None:
            req.add_header("Range", f"bytes=0-{size_bytes - 1}")
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            if size_bytes is not None and resp.status != 206:
                return 0.0
            while True:
                chunk = resp.read(1 << 20)  # 1 MiB
                if not chunk:
                    break
                bytes_read += len(chunk)
    except Exception as e:
        print(f"[BW] {peer_ip}: probe failed: {e}")
        return 0.0
    dt = time.perf_counter() - t0
    if dt <= 0 or bytes_read != (size_bytes or PROBE_BYTES):
        return 0.0
    return (bytes_read / MIB) / dt


def _annotate_self(core: client.CoreV1Api, results: Dict[str, float],
                   calibration: dict | None = None):
    """Publish peer-to-self download rates on the self Node."""
    annotations = {
        f"ts.io/bw-from-{peer}": f"{mbps:.2f}"
        for peer, mbps in results.items()
    }
    for peer in results:
        annotations[f"ts.io/bw-to-{peer}"] = None
    annotations["ts.io/bw-last-probed-at"] = str(int(time.time()))
    annotations["ts.io/bw-calibration"] = (
        json.dumps(calibration, separators=(",", ":")) if calibration else None)
    body = {"metadata": {"annotations": annotations}}
    try:
        core.patch_node(name=SELF_NODE, body=body)
    except ApiException as e:
        print(f"[BW] node annotation patch failed: {e.reason}")


def _probe_round(peers: list[dict], sizes: list[int], calibration: dict) -> dict[str, float]:
    results = {}
    for p in peers:
        peer, ip = p["name"], p["ip"]
        points = []
        if sizes and peer not in calibration:
            for size in sizes:
                rate = _measure_bw(ip, size)
                if rate > 0:
                    points.append([size, size / MIB / rate])
        mbps = _measure_bw(ip)
        if points and mbps > 0:
            calibration[peer] = points + [[PROBE_BYTES, PROBE_BYTES / MIB / mbps]]
        results[peer] = mbps
        print(f"[BW] {peer} -> {SELF_NODE}: {mbps:.2f} MiB/s")
    return results


def main():
    sizes = _probe_sizes(os.environ.get("TS_PROBE_SIZES_MIB", ""))
    calibration = {}
    print(f"[BW] ts-bw-probe started on node={SELF_NODE} interval={INTERVAL_S}s "
          f"stagger={STAGGER_S}s")
    _load_k8s()
    core = client.CoreV1Api()
    while True:
        try:
            if STAGGER_S > 0:
                # Wall-clock slots: all Kind nodes share one host clock, so
                # node i probes only during [i*S, (i+1)*S) of every n*S period.
                names = sorted(node.metadata.name for node in core.list_node().items)
                index = names.index(SELF_NODE) if SELF_NODE in names else 0
                period = len(names) * STAGGER_S
                now = time.time()
                start = now - (now % period) + index * STAGGER_S
                if start < now:
                    start += period
                print(f"[BW] waiting {start - now:.0f}s for this node's probe slot")
                time.sleep(start - now)
            peers = _list_peer_nodes(core)
            results = _probe_round(peers, sizes, calibration)
            if results:
                _annotate_self(core, results, calibration if sizes else None)
        except Exception as e:
            print(f"[BW] probe iteration failed: {e}")
        time.sleep(INTERVAL_S)


if __name__ == "__main__":
    main()
