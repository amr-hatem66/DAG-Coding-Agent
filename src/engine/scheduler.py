"""Async DAG Scheduler / Execution Engine with true parallel execution and dependency passing."""

from __future__ import annotations

import asyncio
from typing import Any

from src.agents.base import BaseSubagent
from src.engine.state_manager import StateManager
from src.models.dag import (
    AgentRole,
    DAGPlan,
    ExecutionResult,
    FailureReport,
    TaskNode,
    TaskStatus,
)


class DAGScheduler:
    """
    Executes a validated DAGPlan:
    - Discovers ready tasks whose dependencies are all Completed.
    - Runs independent tasks concurrently via asyncio.
    - Passes upstream ExecutionResults to dependent downstream tasks.
    - Tracks all task lifecycle transitions: Pending -> Ready -> Running -> Completed/Failed/Blocked.
    - Retries transient failures safely or returns a FailureReport for RecoveryController replanning.
    """

    def __init__(
        self,
        workers: dict[AgentRole, BaseSubagent],
        state_manager: StateManager,
        max_parallel_tasks: int = 4,
        max_task_retries: int = 1,
    ) -> None:
        self.workers = workers
        self.state_manager = state_manager
        self.max_parallel_tasks = max(1, max_parallel_tasks)
        self.max_task_retries = max(0, max_task_retries)

    async def execute(
        self,
        dag: DAGPlan,
        workspace_path: str,
    ) -> tuple[bool, FailureReport | None]:
        """Execute all uncompleted nodes in the DAG and return (all_succeeded, failure_report)."""
        node_map: dict[str, TaskNode] = {n.task_id: n for n in dag.nodes}
        results: dict[str, ExecutionResult] = {}

        # Seed already-completed tasks (preserved across DAG V1 -> V2 replans)
        for node in dag.nodes:
            if node.status == TaskStatus.COMPLETED and node.execution_result is not None:
                results[node.task_id] = node.execution_result

        semaphore = asyncio.Semaphore(self.max_parallel_tasks)
        running_tasks: dict[asyncio.Task[ExecutionResult], str] = {}
        first_failure: FailureReport | None = None

        async def _run_node(task_node: TaskNode) -> ExecutionResult:
            async with semaphore:
                worker = self.workers.get(task_node.assigned_agent)
                if worker is None:
                    return ExecutionResult(
                        task_id=task_node.task_id,
                        agent=task_node.assigned_agent,
                        success=False,
                        summary=f"No worker registered for {task_node.assigned_agent.value}",
                        error=f"Missing worker for {task_node.assigned_agent.value}",
                        error_type="WorkerNotFoundError",
                        recoverable=False,
                    )
                await self.state_manager.update_task_status(
                    dag.run_id, dag, task_node, TaskStatus.RUNNING
                )
                # Pass all completed upstream results (including transitive ancestors)
                upstream_context = dict(results)
                return await worker.run(task_node, upstream_context, workspace_path)

        while True:
            # 1. Discover ready tasks if no fatal failure has halted scheduling
            if first_failure is None:
                ready_nodes = [
                    node
                    for node in dag.nodes
                    if node.status == TaskStatus.PENDING
                    and all(node_map[dep].status == TaskStatus.COMPLETED for dep in node.dependencies)
                ]
                for node in ready_nodes:
                    await self.state_manager.update_task_status(
                        dag.run_id, dag, node, TaskStatus.READY
                    )
                    coro = _run_node(node)
                    atask = asyncio.create_task(coro)
                    running_tasks[atask] = node.task_id

            if not running_tasks:
                break

            done, _ = await asyncio.wait(
                running_tasks.keys(),
                return_when=asyncio.FIRST_COMPLETED,
            )

            for finished in done:
                task_id = running_tasks.pop(finished)
                node = node_map[task_id]
                res = finished.result()

                node.started_at = res.started_at
                node.completed_at = res.completed_at
                node.duration_ms = res.duration_ms
                node.execution_result = res

                if res.success:
                    node.error_message = None
                    results[task_id] = res
                    await self.state_manager.update_task_status(
                        dag.run_id,
                        dag,
                        node,
                        TaskStatus.COMPLETED,
                        message=f"Completed {task_id}: {res.summary}",
                    )
                else:
                    # Retry transient errors only when explicitly marked transient
                    is_transient = (res.error_type or "") in {
                        "TimeoutError",
                        "TransientError",
                        "ConnectionResetError",
                    }
                    if is_transient and res.recoverable and node.retry_count < self.max_task_retries:
                        node.retry_count += 1
                        node.error_message = res.error
                        await self.state_manager.update_task_status(
                            dag.run_id,
                            dag,
                            node,
                            TaskStatus.PENDING,
                            message=f"Transient error on {task_id}; retrying ({node.retry_count}/{self.max_task_retries})",
                        )
                        continue

                    node.error_message = res.error or res.summary
                    await self.state_manager.update_task_status(
                        dag.run_id,
                        dag,
                        node,
                        TaskStatus.FAILED,
                        message=f"Failed {task_id}: {node.error_message}",
                    )

                    # Mark all transitive downstream dependents as Blocked
                    blocked_ids = self._mark_downstream_blocked(dag, node_map, task_id)
                    for bid in blocked_ids:
                        await self.state_manager.update_task_status(
                            dag.run_id,
                            dag,
                            node_map[bid],
                            TaskStatus.BLOCKED,
                            message=f"Blocked {bid} because upstream task {task_id} failed",
                        )

                    if first_failure is None:
                        completed_ids = [
                            n.task_id for n in dag.nodes if n.status == TaskStatus.COMPLETED
                        ]
                        first_failure = FailureReport(
                            run_id=dag.run_id,
                            dag_version=dag.version,
                            failed_task_id=task_id,
                            assigned_agent=node.assigned_agent,
                            error_type=res.error_type or "ExecutionError",
                            error_message=node.error_message or "Unknown error",
                            root_cause=self._classify_root_cause(res),
                            retry_attempts=node.retry_count,
                            completed_task_ids=completed_ids,
                            blocked_task_ids=blocked_ids,
                            context={
                                "input_spec": node.input_spec,
                                "recoverable": res.recoverable,
                            },
                        )

        all_completed = all(n.status == TaskStatus.COMPLETED for n in dag.nodes)
        return all_completed, first_failure

    @staticmethod
    def _mark_downstream_blocked(
        dag: DAGPlan,
        node_map: dict[str, TaskNode],
        failed_task_id: str,
    ) -> list[str]:
        """Find all tasks transitively depending on failed_task_id and mark them Blocked."""
        dependents: dict[str, list[str]] = {n.task_id: [] for n in dag.nodes}
        for edge in dag.edges:
            dependents[edge.source].append(edge.target)

        blocked: list[str] = []
        stack = list(dependents.get(failed_task_id, []))
        visited: set[str] = set()
        while stack:
            curr = stack.pop()
            if curr in visited:
                continue
            visited.add(curr)
            node = node_map[curr]
            if node.status in {TaskStatus.PENDING, TaskStatus.READY}:
                node.status = TaskStatus.BLOCKED
                blocked.append(curr)
            stack.extend(dependents.get(curr, []))
        return blocked

    @staticmethod
    def _classify_root_cause(res: ExecutionResult) -> str:
        et = (res.error_type or "").lower()
        msg = (res.error or "").lower()
        if "sqlserver" in et or "pyodbc" in msg or "sql server" in msg:
            return "Microsoft SQL Server connectivity or schema execution failure"
        if "syntax" in et or "qa" in et:
            return "Generated code validation or QA test failure"
        if "timeout" in et or "transient" in et:
            return "Transient execution timeout"
        return f"Subagent execution failure ({res.error_type or 'RuntimeError'})"
