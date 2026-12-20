from models.cluster import Node
from models.enums import NodeType
from models.profile_store import ProfileStore
from services.ect import _get_expected_runtime, _get_startup, prediction_diagnostics, remaining_seconds


def test_load_thermal_and_image_context_roundtrip_is_opt_in():
    store = ProfileStore()
    node = Node("n", NodeType.GENERAL, 4, 1024, 1, 256, cpu_temperature=95)
    for i in range(3):
        for cpu, mem, temp, seconds in [(0, 0, 45, 1), (0.75, 0, 45, 4),
                                       (0.75, 0.75, 45, 8), (0.75, 0.75, 95, 16)]:
            store.record_observation("task", "n", node.node_type, seconds, 1 if i else 9,
                                     cpu, mem, temperature_at_start=temp,
                                     image_name="app:v1", image_warm=bool(i))
    assert _get_startup(store, "task", node, "app:v1") == 1
    node.cpu_temperature = None
    assert _get_expected_runtime(store, "task", node) == 6
    contextual = ProfileStore(contextual_predictions=True)
    contextual.load_json(store.to_json())
    assert _get_expected_runtime(contextual, "task", node) == 12
    node.cpu_temperature = 95
    assert _get_expected_runtime(contextual, "task", node) == 16
    node.free_memory = 1024
    details = prediction_diagnostics(contextual, "task", node, "app:v1")
    assert details["runtime_s"] == 4 and details["runtime_bucket"] == "high/low"
    assert details["startup_s"] == 9 and details["image_warm"] is False
    node.warm_images.add("app:v1")
    assert _get_startup(contextual, "task", node, "app:v1") == 1
    assert prediction_diagnostics(contextual, "task", node, "app:v2")["image_samples"] == 0


def test_remaining_conditions_on_unfinished_tasks_and_recent_runtime_shift():
    store = ProfileStore(contextual_predictions=True)
    node = Node("n", NodeType.GENERAL, 4, 1024, 4, 1024)
    cold = prediction_diagnostics(store, "task", node)
    assert cold["runtime_confidence"] == 0 and cold["runtime_uncertainty_s"] is None
    for runtime in [2, 2, 2, 2, 10]:
        store.record_observation("task", "n", node.node_type, runtime, 1)
    assert _get_expected_runtime(store, "task", node) == 2
    assert remaining_seconds(store, "task", node, 5, startup_s=1, transfer_s=1) == 7
    for runtime in [11, 12]:
        store.record_observation("task", "n", node.node_type, runtime, 1)
    details = prediction_diagnostics(store, "task", node)
    assert details["runtime_s"] == 11 and details["runtime_drift"]
    assert details["runtime_uncertainty_s"] > 0
    assert remaining_seconds(store, "task", node, 15) == 0
