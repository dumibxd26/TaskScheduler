import heapq
import time
from dataclasses import dataclass
from typing import List, Optional
from models.enums import PriorityClass, WorkflowState, TaskState
from models.workload import WorkflowInstance, TaskInstance

# Seconds per priority promotion while waiting for a resource.
AGING_TTL = 60.0


@dataclass
class TaskEntry:
    """Wrapper around a queued task, tracking priority and timing for aging."""
    task: TaskInstance
    workflow: WorkflowInstance
    task_template_id: str
    original_priority: PriorityClass
    effective_priority: PriorityClass
    enqueue_time: float
    priority_changed_at: Optional[float] = None


class QueueManager:
    def __init__(self):
        self.workflow_queue = []                    # min-heap for workflow admission
        self.task_entries: List[TaskEntry] = []     # flat list, re-sorted each tick
        self.admitted_workflows = {}                # active workflows

    # ------------------------------------------------------------------
    # Workflow admission
    # ------------------------------------------------------------------
    def _workflow_sort_key(self, priority: PriorityClass, arrival_time: float):
        """Higher priority value = more urgent → lower sort int for min-heap."""
        return (5 - priority.value, arrival_time)

    def submit_workflow(self, workflow: WorkflowInstance):
        """External API: add a workflow to the admission queue."""
        workflow.arrival_time = time.time()
        workflow.state = WorkflowState.QUEUED

        sort_key = self._workflow_sort_key(workflow.priority, workflow.arrival_time)
        heapq.heappush(self.workflow_queue,
                       (*sort_key, workflow.workflow_instance_id, workflow))
        print(f"[QUEUE] Submitted Workflow: {workflow.workflow_instance_id} "
              f"| Priority: {workflow.priority.name}")

    def admit_next_workflow(self) -> Optional[WorkflowInstance]:
        """Pop the highest-priority workflow from the admission queue."""
        if not self.workflow_queue:
            return None

        _, _, _, workflow = heapq.heappop(self.workflow_queue)
        workflow.state = WorkflowState.ADMITTED
        self.admitted_workflows[workflow.workflow_instance_id] = workflow
        print(f"[ADMISSION] Admitted Workflow: {workflow.workflow_instance_id}")
        return workflow

    def set_priority(self, workflow_id: str, priority: PriorityClass) -> None:
        """Change urgency without resetting FIFO order, CPU accounting or running work."""
        workflow = self.admitted_workflows.get(workflow_id)
        if workflow is None:
            for index, (_, arrival, name, queued) in enumerate(self.workflow_queue):
                if name == workflow_id:
                    queued.priority = priority
                    key = self._workflow_sort_key(priority, arrival)
                    self.workflow_queue[index] = (*key, name, queued)
                    heapq.heapify(self.workflow_queue)
                    return
            raise KeyError(workflow_id)
        if workflow.priority == priority:
            return
        workflow.priority = priority
        changed_at = time.time()
        for entry in self.task_entries:
            if entry.workflow is workflow:
                entry.original_priority = entry.effective_priority = priority
                entry.priority_changed_at = changed_at
        print(f"[PRIORITY] '{workflow_id}' applied={priority.name} at={changed_at:.3f}")

    # ------------------------------------------------------------------
    # Task queuing
    # ------------------------------------------------------------------
    def enqueue_ready_tasks(self, tasks: List[TaskInstance], workflow: WorkflowInstance):
        """Put DAG-ready tasks into the task queue, inheriting the workflow's priority."""
        now = time.time()
        for task in tasks:
            # Transition WAITING -> READY so the ReadinessResolver won't return
            # this task again next tick and create duplicate queue entries.
            task.state = TaskState.READY
            entry = TaskEntry(
                task=task,
                workflow=workflow,
                task_template_id=task.task_template_id,
                original_priority=workflow.priority,
                effective_priority=workflow.priority,
                enqueue_time=now,
            )
            self.task_entries.append(entry)

    # ------------------------------------------------------------------
    # Priority aging
    # ------------------------------------------------------------------
    def _apply_aging(self, age_background: bool = False, *, now=None, log=True):
        """Fixed baselines age only MEDIUM. No waiting task can age into CRITICAL."""
        now = time.time() if now is None else now
        for entry in self.task_entries:
            if not age_background and entry.original_priority != PriorityClass.REAL_TIME_MEDIUM:
                continue
            since = entry.priority_changed_at if entry.priority_changed_at is not None else entry.enqueue_time
            levels = int(max(0, now - since) // AGING_TTL)
            promoted = min(PriorityClass.REAL_TIME_HIGH.value, entry.original_priority.value + levels)
            if promoted > entry.effective_priority.value:
                previous = entry.effective_priority
                entry.effective_priority = PriorityClass(promoted)
                if log:
                    print(f"[AGING] '{entry.task.task_instance_id}' promoted "
                          f"{previous.name} -> {entry.effective_priority.name}")

    # ------------------------------------------------------------------
    # Dispatch helpers (used by the engine dispatch loop)
    # ------------------------------------------------------------------
    def get_sorted_tasks(self, *, age_background: bool = False) -> List[TaskEntry]:
        """Return tasks ordered by effective priority (highest first), then enqueue time."""
        self._apply_aging(age_background)
        return sorted(self.task_entries,
                       key=lambda e: (-e.effective_priority.value, e.enqueue_time))

    def remove_tasks(self, task_ids: set):
        """Remove dispatched tasks from the queue."""
        self.task_entries = [e for e in self.task_entries
                            if e.task.task_instance_id not in task_ids]

    # ------------------------------------------------------------------
    # Vruntime accounting (Phase 3 — CFS-style fairness)
    # ------------------------------------------------------------------
    def update_vruntime(self, cluster_scenario, tick_s: float = 1.0):
        """
        Advance vruntime for every admitted workflow proportional to its
        current CPU share.  Called once per tick by the engine.
        
        vruntime += tick_s * (cpu_used / total_cpu)
        
        Workflows that use more CPU advance faster and get deprioritised
        in the next scheduling round, achieving proportional fairness.
        """
        total_cpu = sum(n.total_cpu for n in cluster_scenario.nodes) or 1.0
        # Build a node lookup once to avoid O(N×M) scanning per task.
        nodes_by_id = {n.node_id: n for n in cluster_scenario.nodes}
        for wf in self.admitted_workflows.values():
            cpu_used = 0.0
            for task in wf.task_instances.values():
                if task.state != TaskState.RUNNING or not task.assigned_node_id:
                    continue
                node = nodes_by_id.get(task.assigned_node_id)
                if node is None:
                    continue
                rt = node.active_tasks.get(task.task_instance_id)
                if rt:
                    cpu_used += rt.cpu_request
            if cpu_used > 0:
                wf.vruntime += tick_s * (cpu_used / total_cpu)

    # ------------------------------------------------------------------
    # Legacy single-pop API (kept for k8s_main.py compatibility)
    # ------------------------------------------------------------------
    def get_next_task(self):
        """Pop the single highest-priority task. Legacy API."""
        if not self.task_entries:
            return None, None
        self._apply_aging()
        self.task_entries.sort(key=lambda e: (-e.effective_priority.value, e.enqueue_time))
        entry = self.task_entries.pop(0)
        return entry.task, entry.workflow