"""Regression tests for the corrected live policies and preemption planner."""

import pytest

from engine import BIND_OK, BIND_RETRY, SchedulerEngine
from models.cluster import ClusterScenario, Node
from models.enums import NodeType, PriorityClass, TaskClass, TaskState, WorkflowClass
from models.profile_store import ProfileStore
from models.workload import (
    TaskInstance,
    TaskTemplate,
    WorkflowInstance,
    WorkflowTemplate,
)
from services.dag_metrics import compute_live_upward_ranks
from services.policy import (
    AdaptivePolicy,
    CalibrationPolicy,
    EFTPolicy,
    HEFTPolicy,
    KubeDefaultPolicy,
    LegacyEightFactorPolicy,
    SchedulerState,
    build_policy,
)
from services.preemption import PreemptionPlanner
from services.queue_manager import QueueManager, TaskEntry
from services.scheduler import PlacementAlgorithm, WorkflowSchedulerRunner
from services.transfer_prediction import TransferPredictor
from services.workflow_manager import ReadinessResolver
from services.workflow_policy import WorkflowRoundRobinPolicy
from services.forecast import Outcome, replay
from services.fwps import ForecastPolicy


def node(node_id, cpu=2.0, node_type=NodeType.GENERAL):
    return Node(node_id=node_id, node_type=node_type, total_cpu=cpu,
                total_memory=4096, free_cpu=cpu, free_memory=4096)


def build_state(store, nodes, specs, now=1000.0):
    """``specs``: (pod, workflow, template, priority, rank, gang, gang_size, t)."""
    queue = QueueManager()
    templates = {}
    entries = []
    for pod, wf_id, tmpl_id, priority, rank, gang, gang_size, enqueue in specs:
        workflow = queue.admitted_workflows.get(wf_id)
        if workflow is None:
            workflow = WorkflowInstance(
                workflow_instance_id=wf_id, workflow_template_id=wf_id,
                workflow_class=WorkflowClass.BATCH, priority=priority,
                preemptable=True, task_instances={}, arrival_time=0.0)
            queue.admitted_workflows[wf_id] = workflow
            templates[wf_id] = WorkflowTemplate(
                workflow_template_id=wf_id, name=wf_id,
                workflow_class=WorkflowClass.BATCH, default_priority=priority,
                default_preemptable=True, tasks={})
        template = TaskTemplate(
            task_template_id=tmpl_id, name=tmpl_id,
            task_class=TaskClass.CPU_BOUND, cpu_request=1.0,
            memory_request=128, image_name="img",
            compatible_node_types=[NodeType.GENERAL, NodeType.CPU_OPT],
            gang_group_id=gang)
        templates[wf_id].tasks[tmpl_id] = template
        task = TaskInstance(task_instance_id=pod, workflow_instance_id=wf_id,
                            task_template_id=tmpl_id, upward_rank=rank,
                            gang_size=gang_size)
        workflow.task_instances[pod] = task
        entries.append(TaskEntry(
            task=task, workflow=workflow, task_template_id=tmpl_id,
            original_priority=priority, effective_priority=priority,
            enqueue_time=enqueue))
    entries.sort(key=lambda entry: (-entry.effective_priority.value,
                                    entry.enqueue_time))
    return SchedulerState(
        cluster=ClusterScenario("t", "t", "", nodes=nodes),
        queue=queue, profile_store=store, workflow_templates=templates,
        now=now, sorted_tasks=entries)


def warm(store, template, node_id, runtime, startup=1.0, samples=3):
    for _ in range(samples):
        store.record_observation(template, node_id, NodeType.GENERAL,
                                 actual_runtime=runtime, actual_startup=startup)


def test_workflow_rounds_keep_policy_order_local_and_reserve_shared_capacity(monkeypatch):
    monkeypatch.setenv("TS_WORKFLOW_POLICIES", '{"a":"eft","b":"heft"}')
    policy = build_policy("workflow-rr")
    state = build_state(ProfileStore(), [node("only", cpu=4)], [
        ("a1", "a", "t", PriorityClass.BATCH, 1, None, None, 1),
        ("a2", "a", "t", PriorityClass.BATCH, 99, None, None, 2),
        ("b1", "b", "t", PriorityClass.BATCH, 1, None, None, 3),
        ("b2", "b", "t", PriorityClass.BATCH, 100, None, None, 4),
        ("urgent", "c", "t", PriorityClass.CRITICAL, 0, None, None, 5),
    ])
    actions = policy.decide(state)

    assert [(a.task_instance_id, a.prediction["workflow_policy"]) for a in actions.place] == [
        ("urgent", "heft-ra-cap"), ("a1", "eft"), ("b2", "heft"), ("a2", "eft")]
    assert [h.task_instance_id for h in actions.hold] == ["b1"]
    assert not actions.preempt
    assert state.cluster.nodes[0].free_cpu == 0


def test_round_robin_rotates_only_after_successful_binds_across_ticks():
    store = ProfileStore()
    worker = node("worker", cpu=1)
    state = build_state(store, [worker], [
        (pod, pod[0], "t", PriorityClass.BATCH, 1, None, None, index)
        for index, pod in enumerate(("a1", "a2", "b1", "b2"))])
    state.queue.task_entries = state.sorted_tasks
    policy = WorkflowRoundRobinPolicy({"a": "adaptive-no-preempt", "b": "eft"})
    outcomes = iter([BIND_RETRY, BIND_OK, BIND_OK, BIND_OK])
    engine = SchedulerEngine(
        state.queue, ReadinessResolver(), WorkflowSchedulerRunner(store, PlacementAlgorithm(store)),
        state.workflow_templates, policy=policy, resolve_dependencies=False,
        bind_task=lambda pod, node: next(outcomes))

    order = []
    for _ in range(4):
        action, = engine.run_tick(state.cluster).place
        order.append(action.task_instance_id)
        worker.unregister_task(action.task_instance_id)
    assert order == ["a1", "a1", "b1", "a2"]


def test_round_robin_backfills_blocked_gang_and_shares_egress_across_policies():
    store = ProfileStore()
    warm(store, "leaf", "worker", runtime=2)
    state = build_state(store, [node("worker", cpu=2)], [
        *[(f"g{i}", "g", f"g{i}", PriorityClass.CRITICAL, 1, "gang", 3, i)
          for i in range(3)],
        ("first", "a", "leaf", PriorityClass.BATCH, 1, None, None, 4),
        ("second", "b", "leaf", PriorityClass.BATCH, 1, None, None, 5)])
    state.cluster.bandwidth_matrix = {("source", "worker"): 10}
    for entry in state.sorted_tasks:
        entry.task.input_bytes_by_node = {"source": 100}
    actions = WorkflowRoundRobinPolicy({"a": "eft"}).decide(state)
    assert [h.reason for h in actions.hold] == ["gang_not_schedulable"] * 3
    assert [a.task_instance_id for a in actions.place] == ["first", "second"]
    assert actions.place[1].prediction["shared_transfer_s"] == 20


def test_workflow_arbitration_rejects_preemptive_or_invalid_assignments(monkeypatch):
    for value in ('{"wf":"adaptive"}', '{"*":"unknown"}', '[]'):
        monkeypatch.setenv("TS_WORKFLOW_POLICIES", value)
        with pytest.raises(ValueError):
            build_policy("workflow-rr")


def _forecast_workload():
    store = ProfileStore()
    for key, duration in [("short", 1), ("long", 10)]:
        warm(store, key, "worker", runtime=duration, startup=0)
    state = build_state(store, [node("worker", cpu=1)], [
        ("short", "w", "short", PriorityClass.BATCH, 1, None, None, 1),
        ("long", "w", "long", PriorityClass.BATCH, 10, None, None, 2),
        ("other", "other", "short", PriorityClass.BATCH, 1, None, None, 3)])
    state.queue.task_entries = state.sorted_tasks
    return state


def test_replay_has_no_live_side_effects_and_accounts_for_interference():
    state = _forecast_workload()
    a = replay(state, WorkflowRoundRobinPolicy({"w": "eft"}))
    b = replay(state, WorkflowRoundRobinPolicy({"w": "heft"}))
    assert a.finishes == {"other": 2, "w": 12}
    assert b.finishes == {"other": 11, "w": 12}
    assert a.score("global", "w") < b.score("global", "w")
    assert state.cluster.nodes[0].free_cpu == 1
    assert all(not entry.task.assigned_node_id for entry in state.sorted_tasks)


@pytest.mark.parametrize("shadow,first", [(True, "long"), (False, "short")])
def test_selector_can_recommend_without_acting(shadow, first):
    state = _forecast_workload()
    policy = ForecastPolicy(shadow=shadow, budget_ms=2000)
    actions = policy.decide(state)
    assert policy.decisions["w"]["recommended"] == "eft"
    assert actions.place[0].task_instance_id == first
    assert not actions.preempt


def test_running_work_and_future_children_in_replay():
    store = ProfileStore()
    warm(store, "parent", "a", 5, startup=0)
    warm(store, "child", "b", 2, startup=0)
    state = build_state(store, [node("a", 1), node("b", 1, NodeType.CPU_OPT)], [
        ("p", "workflow", "parent", PriorityClass.BATCH, 5, None, None, 0)])
    state.cluster.bandwidth_matrix["a", "b"] = 10
    task = state.sorted_tasks.pop().task
    task.state, task.start_time, task.assigned_node_id = TaskState.RUNNING, state.now - 3, "a"
    state.cluster.nodes[0].register_task("parent", "p", 5, 1, 128)
    state.queue.admitted_workflows["workflow"].dag = {
        "tasks": {"p": "parent", "c": "child"}, "edges": [["p", "c", "DATA", 100]],
        "resources": {"child": {"cpuRequest": "1", "memoryRequest": "128Mi",
                                 "taskClass": "CPU_BOUND", "image": "img",
                                 "compatibleNodeTypes": ["CPU_OPT"]}}}
    outcome = replay(state, WorkflowRoundRobinPolicy())
    assert outcome.finishes["workflow"] == pytest.approx(14, abs=0.001)
    assert outcome.transferred == 100
    assert task.state == TaskState.RUNNING


def test_objectives_distinguish_total_tail_slowdown_and_deadlines():
    outcome = Outcome({"old": 10, "new": 5}, 123, {"old": 2, "new": 0},
                      {"old": 4, "new": 2}, {"old": 11})
    assert [outcome.score(key, "new") for key in (
        "self", "global", "makespan", "fairness", "balanced", "network", "deadline"
    )] == [5, 15, 10, 3, 6.25, 123, 1]


def test_reforecast_on_priority_edit_and_fallback_under_budget():
    state = _forecast_workload()
    policy = ForecastPolicy(reforecast=True, budget_ms=1e-9)
    policy.decide(state)
    assert "budget exhausted" in policy.decisions["w"]["reason"]
    assert policy.policy_for("w") == "heft-ra-cap"
    state = _forecast_workload()
    state.queue.set_priority("w", PriorityClass.CRITICAL)
    from dataclasses import replace
    policy.decide(replace(state, now=state.now + 11))
    assert policy.decisions["w"]["trigger"] == "priority"


def test_shortest_path_and_weighted_fair_arbitration():
    for mode in ("shortest-path", "weighted-fair"):
        state = _forecast_workload()
        state.queue.admitted_workflows["w"].vruntime = 1
        actions = WorkflowRoundRobinPolicy(arbitration=mode).decide(state)
        assert actions.place[0].task_instance_id == "other"


def test_tows_waits_for_local_capacity_but_not_indefinitely():
    store = ProfileStore()
    for n in ("busy", "idle"):
        warm(store, "t", n, 2, startup=0)
    state = build_state(store, [node("busy", 1), node("idle", 1)], [
        ("p", "w", "t", PriorityClass.BATCH, 3, None, None, 999)])
    busy = state.cluster.nodes[0]
    busy.register_task("t", "other", 5, 1)
    busy.active_tasks["other"].start_time = state.now
    state.cluster.bandwidth_matrix["busy", "idle"] = 10
    state.sorted_tasks[0].task.input_bytes_by_node = {"busy": 100}
    assert build_policy("tows").decide(state).hold[0].reason == "wait_for_local_input"
    state.sorted_tasks[0].enqueue_time -= 35
    assert build_policy("tows").decide(state).place[0].node_id == "idle"


def test_background_aging_respects_explicit_demotion_and_never_grants_critical(monkeypatch):
    state = build_state(ProfileStore(), [node("worker")], [
        ("old", "a", "leaf", PriorityClass.BEST_EFFORT, 0, None, None, 10)])
    queue = state.queue
    queue.task_entries = state.sorted_tasks
    monkeypatch.setattr("services.queue_manager.time.time", lambda: 300)
    assert queue.get_sorted_tasks()[0].effective_priority == PriorityClass.BEST_EFFORT
    assert queue.get_sorted_tasks(age_background=True)[0].effective_priority == PriorityClass.REAL_TIME_HIGH
    queue.set_priority("a", PriorityClass.CRITICAL)
    queue.set_priority("a", PriorityClass.BATCH)
    entry, = queue.get_sorted_tasks(age_background=True)
    assert entry.enqueue_time == 10
    assert entry.effective_priority == PriorityClass.BATCH
    monkeypatch.setattr("services.queue_manager.time.time", lambda: 360)
    assert queue.get_sorted_tasks(age_background=True)[0].effective_priority == PriorityClass.REAL_TIME_MEDIUM


def test_reprioritization_also_reorders_workflows_before_admission():
    state = build_state(ProfileStore(), [node("worker")], [
        ("earlier", "a", "leaf", PriorityClass.BATCH, 0, None, None, 0),
        ("later", "b", "leaf", PriorityClass.BEST_EFFORT, 0, None, None, 1)])
    queue = QueueManager()
    for workflow in state.queue.admitted_workflows.values():
        queue.submit_workflow(workflow)
    queue.set_priority("b", PriorityClass.CRITICAL)
    assert queue.admit_next_workflow().workflow_instance_id == "b"


def test_no_policy_overcommits_for_critical_tasks():
    full = node("full", cpu=1.0)
    full.register_task("other", "running", cpu_request=1.0)
    for name in ("legacy-v1", "adaptive-no-preempt", "eft", "heft",
                 "kube-default"):
        store = ProfileStore()
        runner = WorkflowSchedulerRunner(store, PlacementAlgorithm(store))
        policy = build_policy(name, runner=runner)
        state = build_state(store, [full], [
            ("urgent", "wf", "tmpl", PriorityClass.CRITICAL, 0, None, None, 1)])

        actions = policy.decide(state)

        assert actions.place == [], name
        assert full.free_cpu == 0.0, name


def test_heft_orders_by_controller_rank_and_eft_by_arrival():
    store = ProfileStore()
    for template in ("short", "long"):
        warm(store, template, "only", runtime=5.0)
    specs = [
        ("first", "wf", "short", PriorityClass.BATCH, 3.0, None, None, 1),
        ("critical-path", "wf", "long", PriorityClass.BATCH, 30.0, None, None, 2),
    ]

    heft = HEFTPolicy().decide(build_state(store, [node("only", cpu=1.0)], specs))
    eft = EFTPolicy().decide(build_state(store, [node("only", cpu=1.0)], specs))

    assert [action.task_instance_id for action in heft.place] == ["critical-path"]
    assert [action.task_instance_id for action in eft.place] == ["first"]


def test_eft_prefers_learned_fast_node():
    store = ProfileStore()
    warm(store, "tmpl", "slow", runtime=20.0)
    warm(store, "tmpl", "fast", runtime=5.0)
    state = build_state(store, [node("slow"), node("fast")], [
        ("pod", "wf", "tmpl", PriorityClass.BATCH, 0, None, None, 1)])

    actions = EFTPolicy().decide(state)

    assert actions.place[0].node_id == "fast"
    assert actions.place[0].score == 1000.0 + 1.0 + 5.0


def test_adaptive_places_complete_gang_in_priority_order_and_rolls_back():
    store = ProfileStore()
    nodes = [node("only", cpu=2.0)]
    specs = [
        ("urgent", "wf-high", "solo", PriorityClass.REAL_TIME_HIGH, 0, None, None, 2),
        ("g1", "wf-low", "g1", PriorityClass.BATCH, 0, "gang", 2, 1),
        ("g2", "wf-low", "g2", PriorityClass.BATCH, 0, "gang", 2, 1),
    ]

    actions = AdaptivePolicy().decide(build_state(store, nodes, specs))

    # The urgent task is placed first; the gang no longer fits as a whole and
    # its tentative member reservation is rolled back.
    assert [action.task_instance_id for action in actions.place] == ["urgent"]
    assert {hold.task_instance_id for hold in actions.hold} == {"g1", "g2"}
    assert nodes[0].free_cpu == 1.0


def test_incomplete_gang_is_held_until_every_member_is_queued():
    store = ProfileStore()
    state = build_state(store, [node("only", cpu=4.0)], [
        ("g1", "wf", "g1", PriorityClass.BATCH, 0, "gang", 3, 1),
        ("g2", "wf", "g2", PriorityClass.BATCH, 0, "gang", 3, 1),
    ])

    actions = HEFTPolicy().decide(state)

    assert actions.place == []
    assert {hold.reason for hold in actions.hold} == {"gang_incomplete"}


def test_legacy_places_gangs_atomically():
    store = ProfileStore()
    runner = WorkflowSchedulerRunner(store, PlacementAlgorithm(store))
    nodes = [node("a", cpu=1.0), node("b", cpu=1.0)]
    state = build_state(store, nodes, [
        ("g1", "wf", "g1", PriorityClass.BATCH, 0, "gang", 2, 1),
        ("g2", "wf", "g2", PriorityClass.BATCH, 0, "gang", 2, 1),
    ])

    actions = LegacyEightFactorPolicy(runner).decide(state)

    assert {action.node_id for action in actions.place} == {"a", "b"}
    assert all(item.free_cpu == 0.0 for item in nodes)


def test_kube_default_spreads_by_least_allocated_and_ignores_history():
    store = ProfileStore()
    warm(store, "tmpl", "fast", runtime=1.0)
    warm(store, "tmpl", "slow", runtime=50.0)
    nodes = [node("fast", cpu=2.0), node("slow", cpu=2.0)]
    nodes[0].register_task("other", "busy", cpu_request=1.0)
    state = build_state(store, nodes, [
        ("pod", "wf", "tmpl", PriorityClass.BATCH, 0, None, None, 1)])

    actions = KubeDefaultPolicy(seed=1).decide(state)

    assert actions.place[0].node_id == "slow"


def test_calibration_policy_targets_least_sampled_node():
    store = ProfileStore()
    warm(store, "tmpl", "a", runtime=1.0, samples=2)
    warm(store, "tmpl", "b", runtime=1.0, samples=1)
    state = build_state(store, [node("a"), node("b"), node("c")], [
        ("pod", "wf", "tmpl", PriorityClass.BATCH, 0, None, None, 1)])

    actions = CalibrationPolicy().decide(state)

    assert actions.place[0].node_id == "c"


def test_live_upward_rank_follows_the_critical_path():
    store = ProfileStore()
    warm(store, "io", "n", runtime=4.0, startup=1.0)
    warm(store, "cpu", "n", runtime=10.0, startup=1.0)
    dag = {
        "tasks": {"ingest": "io", "a": "cpu", "b": "cpu", "join": "io"},
        "edges": [["ingest", "a", "DATA", 100.0], ["ingest", "b", "EXECUTION", 0],
                  ["a", "join", "DATA", 0], ["b", "join", "DATA", 0]],
    }

    ranks = compute_live_upward_ranks(dag, store, mean_bandwidth_bytes_s=100.0)

    assert ranks["join"] == 5.0
    assert ranks["a"] == 11.0 + 5.0
    assert ranks["ingest"] == 5.0 + 1.0 + 16.0


class RunningVictim:
    def __init__(self, task_instance_id, elapsed=60.0, remaining=None):
        self.task_instance_id = task_instance_id
        self.cpu_request = 1.0
        self.memory_request = 0.0
        self.elapsed = elapsed
        self.estimated_remaining = remaining


def _preemption_state(planner_nodes, victims_per_node):
    store = ProfileStore()
    specs = [("urgent", "wf-high", "big", PriorityClass.CRITICAL, 0, None, None, 1)]
    state = build_state(store, planner_nodes, specs)
    low = WorkflowInstance(
        workflow_instance_id="wf-low", workflow_template_id="wf-low",
        workflow_class=WorkflowClass.BATCH, priority=PriorityClass.BEST_EFFORT,
        preemptable=True, task_instances={})
    state.queue.admitted_workflows["wf-low"] = low
    template = state.workflow_templates["wf-high"].tasks["big"]
    template.cpu_request = 2.0
    for target, victims in zip(planner_nodes, victims_per_node):
        target.free_cpu = 0.0
        for victim in victims:
            target.active_tasks[victim.task_instance_id] = victim
            low.task_instances[victim.task_instance_id] = TaskInstance(
                task_instance_id=victim.task_instance_id,
                workflow_instance_id="wf-low", task_template_id="low")
    return state


def test_preemption_respects_remaining_node_budget():
    planner = PreemptionPlanner(max_per_node_per_min=1)
    state = _preemption_state(
        [node("a", cpu=2.0)], [[RunningVictim("v0"), RunningVictim("v1")]])

    victims = planner.find_victims(state.sorted_tasks[0], state)

    # Two victims are required but only one preemption is allowed per minute.
    assert victims is None


def test_preemption_does_not_reuse_planned_victims_within_a_tick():
    planner = PreemptionPlanner()
    planner.begin_tick()
    state = _preemption_state(
        [node("a", cpu=2.0)], [[RunningVictim("v0"), RunningVictim("v1")]])
    entry = state.sorted_tasks[0]

    first = planner.find_victims(entry, state)
    second = planner.find_victims(entry, state)

    assert {action.victim_task_instance_id for action in first} == {"v0", "v1"}
    assert second is None


def test_near_completion_threshold_is_configurable():
    planner = PreemptionPlanner(near_completion_s=60.0)

    assert planner._is_near_completion(RunningVictim("v", remaining=30.0))
    assert not PreemptionPlanner()._is_near_completion(
        RunningVictim("v", remaining=30.0))


@pytest.mark.parametrize("policy_name", ["heft-ra", "heft-ra-cap"])
def test_live_heft_ra_counts_each_committed_pull_once(policy_name):
    store = ProfileStore()
    warm(store, "leaf", "receiver", runtime=2.0)
    policy = build_policy(policy_name)
    specs = [(f"leaf-{i}", "wf", "leaf", PriorityClass.BATCH, 1, None, None, i)
             for i in range(4)]
    for now, entries, expected in [(1000.0, specs[:3], [1, 2, 3]),
                                   (1000.5, specs[3:], [4])]:
        state = build_state(store, [node("receiver", cpu=4)], entries, now=now)
        for entry in state.sorted_tasks:
            entry.task.input_bytes_by_node = {"source": 100 * 1024 * 1024}
        actions = policy.decide(state)
        assert [a.score - now - 3 for a in actions.place] == expected


def test_live_heft_ra_rolled_back_gang_leaves_no_transfer():
    store = ProfileStore()
    warm(store, "leaf", "receiver", runtime=2.0)
    state = build_state(store, [node("receiver", cpu=1)], [
        ("a", "wf", "a", PriorityClass.BATCH, 3, "gang", 2, 0),
        ("b", "wf", "b", PriorityClass.BATCH, 2, "gang", 2, 1),
        ("c", "wf", "leaf", PriorityClass.BATCH, 1, None, None, 2),
    ])
    for entry in state.sorted_tasks:
        entry.task.input_bytes_by_node = {"source": 100 * 1024 * 1024}
    actions = build_policy("heft-ra-cap").decide(state)
    assert [(a.task_instance_id, a.score) for a in actions.place] == [
        ("c", state.now + 1 + 2 + 1)]


@pytest.mark.parametrize("policy", ["eft", "heft", "heft-ra-cap", "adaptive-no-preempt"])
def test_predictor_can_avoid_a_busy_link_without_changing_shadow_placement(policy):
    def placements(mode):
        store = ProfileStore()
        warm(store, "leaf", "remote", runtime=1, startup=0)
        warm(store, "leaf", "local", runtime=16, startup=0)
        state = build_state(store, [node("local"), node("remote")], [
            ("leaf", "wf", "leaf", PriorityClass.BATCH, 1, None, None, 0)])
        state.queue.task_entries = state.sorted_tasks
        state.sorted_tasks[0].task.input_bytes_by_node = {"local": 100}
        state.cluster.bandwidth_matrix = {("local", "remote"): 10}
        predictor = TransferPredictor(mode)
        predictor.begin(state.cluster, state.now)
        predictor.bind("existing", "remote", {"local": 100}, 0)
        runner = WorkflowSchedulerRunner(store, PlacementAlgorithm(store))
        engine = SchedulerEngine(
            state.queue, ReadinessResolver(), runner, state.workflow_templates,
            policy=build_policy(policy), transfer_predictor=predictor,
            resolve_dependencies=False, clock=lambda: state.now)
        action, = engine.run_tick(state.cluster).place
        return action.node_id, action.transfer_seconds

    assert placements("shadow") == ("remote", 20)
    assert placements("on") == ("local", 0)


def test_forecast_reprices_first_pull_and_excludes_failed_gang_and_bind(capsys):
    from run_k8s_experiment import parse_scheduler_events

    store = ProfileStore()
    warm(store, "leaf", "worker", runtime=2, startup=0)
    state = build_state(store, [node("worker", cpu=3)], [
        ("pod-first", "wf", "leaf", PriorityClass.BATCH, 5, None, None, 1),
        *[(f"g{i}", "wf", f"g{i}", PriorityClass.BATCH, 4, "gang", 3, i)
          for i in range(3)],
        ("pod-second", "wf", "leaf", PriorityClass.BATCH, 3, None, None, 2),
        ("pod-failed", "wf", "leaf", PriorityClass.BATCH, 2, None, None, 3),
    ])
    state.queue.task_entries = state.sorted_tasks
    state.cluster.bandwidth_matrix = {("source", "worker"): 10}
    for entry in state.sorted_tasks:
        entry.task.input_bytes_by_node = {"source": 100}
    predictor = TransferPredictor("on")
    engine = SchedulerEngine(
        state.queue, ReadinessResolver(), WorkflowSchedulerRunner(store, PlacementAlgorithm(store)),
        state.workflow_templates, policy=build_policy("heft-ra-cap"),
        bind_task=lambda pod, node: BIND_RETRY if pod == "pod-failed" else BIND_OK,
        resolve_dependencies=False, clock=lambda: state.now, transfer_predictor=predictor)

    actions = engine.run_tick(state.cluster)
    assert actions.place[1].score == state.now + 20 + 2
    assert set(predictor.tracked) == {"pod-first", "pod-second"}
    records = parse_scheduler_events(capsys.readouterr().out, "pod-")["predictions"]
    assert [(p["pod"], p["shared_transfer_s"], p["transfer_s"]) for p in records] == [
        ("pod-first", 20, 10), ("pod-second", 20, 10)]


@pytest.mark.parametrize("child_template_known", [True, False])
def test_live_heft_ra_cap_does_not_count_on_taken_slots(child_template_known):
    # fast has two slots but a blocker holds one. The slot-blind lookahead
    # co-locates the source with all three leaves on fast; the capacity-aware
    # lookahead sees that two leaves would fetch remotely and run slowly. When
    # no leaf Pod has been seen yet, the producer's own size stands in.
    chosen = {}
    for name in ("heft-ra", "heft-ra-cap"):
        store = ProfileStore()
        for node_id, runtime in (("fast", 2.0), ("disk", 0.2), ("spare", 2.0)):
            warm(store, "src", node_id, runtime, startup=0.0)
        for node_id, runtime in (("fast", 3.0), ("disk", 12.0), ("spare", 12.0)):
            warm(store, "leaf", node_id, runtime, startup=0.0)
        fast, disk, spare = node("fast"), node("disk"), node("spare", cpu=1.0)
        fast.register_task("blocker", "blocker-pod", cpu_request=1.0)
        state = build_state(store, [fast, disk, spare], [
            ("source", "wf", "src", PriorityClass.BATCH, 10.0, None, None, 1)])
        if child_template_known:
            state.workflow_templates["wf"].tasks["leaf"] = TaskTemplate(
                task_template_id="leaf", name="leaf",
                task_class=TaskClass.CPU_BOUND, cpu_request=1.0,
                memory_request=128, image_name="img",
                compatible_node_types=[NodeType.GENERAL, NodeType.CPU_OPT])
        source = state.queue.admitted_workflows["wf"].task_instances["source"]
        source.children = [
            (f"leaf-{index}", "leaf", 200 * 1024 * 1024) for index in (1, 2, 3)]

        actions = build_policy(name).decide(state)

        assert len(actions.place) == 1, name
        chosen[name] = actions.place[0].node_id

    assert chosen == {"heft-ra": "fast", "heft-ra-cap": "disk"}
