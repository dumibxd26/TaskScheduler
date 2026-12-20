import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import Mock

from models.cluster import ClusterScenario
from services.transfer_prediction import TransferPredictor


def _probe():
    path = Path(__file__).parents[1] / "images" / "bw-probe" / "probe.py"
    spec = importlib.util.spec_from_file_location("probe", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


def test_directed_initial_calibration_reuses_full_probe_and_is_not_repeated(monkeypatch):
    probe = _probe()
    peers = [{"name": "a", "ip": "192.0.2.1"}]
    calls = []

    def measure(ip, size=None):
        calls.append(size)
        mib = (size or probe.PROBE_BYTES) / probe.MIB
        return mib / (1 + mib / 10)

    monkeypatch.setattr(probe, "_measure_bw", measure)
    calibration = {}
    probe._probe_round(peers, probe._probe_sizes(""), calibration)
    assert calls == [None] and not calibration
    for _ in range(2):
        results = probe._probe_round(peers, probe._probe_sizes("1,8,100"), calibration)
    assert calls == [None, probe.MIB, 8 * probe.MIB, None, None]
    core = Mock()
    probe._annotate_self(core, results, calibration)
    annotations = core.patch_node.call_args.kwargs["body"]["metadata"]["annotations"]
    model = TransferPredictor("on")
    model.set_calibration({("a", "b"): json.loads(annotations["ts.io/bw-calibration"])["a"]})
    plan = model.begin(ClusterScenario("t", "", ""), 0)
    assert plan.estimate("pod", "b", {"a": 20 * probe.MIB}, 0) == 3


def test_range_probe_rejects_truncated_or_ignored_range(monkeypatch):
    probe = _probe()
    for status, body in [(206, b"123"), (200, b"1234"), (206, b"1234")]:
        response = io.BytesIO(body)
        response.status = status
        open_url = Mock(return_value=response)
        monkeypatch.setattr(probe.urllib.request, "urlopen", open_url)
        rate = probe._measure_bw("192.0.2.1", 4)
        assert open_url.call_args.args[0].get_header("Range") == "bytes=0-3"
        assert (rate > 0) == (status == 206 and len(body) == 4)
