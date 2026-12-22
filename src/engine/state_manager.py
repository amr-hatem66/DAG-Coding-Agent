"""Execution state manager and real-time event pub/sub for live UI and CLI tracking."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from src.db.repository import SQLServerExecutionRepository
from src.models.dag import DAGPlan, TaskNode, TaskStatus, utc_now
from src.models.state import ExecutionEvent, ExecutionState, RecoveryAttempt, RunStatus


EventListener = Callable[[ExecutionEvent], Awaitable[None] | None]


class StateManager:
    """Tracks live ExecutionState for all runs, notifies subscribers, and syncs to SQL Server."""

    def __init__(self, repository: SQLServerExecutionRepository | None = None) -> None:
        self._runs: dict[str, ExecutionState] = {}
        self._listeners: dict[str, list[EventListener]] = {}
        self._global_listeners: list[EventListener] = []
        self.repository = repository or SQLServerExecutionRepository()

    def create_run(self, run_id: str, user_request: str, workspace_path: str) -> ExecutionState:
        state = ExecutionState(
            run_id=run_id,
            user_request=user_request,
            workspace_path=workspace_path,
            status=RunStatus.PLANNING,
        )
        self._runs[run_id] = state
        self.repository.save_run_state(state)
        return state

    def get_run(self, run_id: str) -> ExecutionState | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[ExecutionState]:
        return sorted(self._runs.values(), key=lambda s: s.created_at, reverse=True)

    def subscribe(self, run_id: str, listener: EventListener) -> None:
        self._listeners.setdefault(run_id, []).append(listener)

    def unsubscribe(self, run_id: str, listener: EventListener) -> None:
        listeners = self._listeners.get(run_id, [])
        if listener in listeners:
            listeners.remove(listener)

    def subscribe_global(self, listener: EventListener) -> None:
        self._global_listeners.append(listener)

    async def emit(
        self,
        run_id: str,
        event_type: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> ExecutionEvent:
        event = ExecutionEvent(
            event_type=event_type,
            run_id=run_id,
            message=message,
            payload=payload or {},
        )
        state = self._runs.get(run_id)
        if state is not None:
            state.events.append(event)
            state.updated_at = utc_now()

        for listener in [*self._listeners.get(run_id, []), *self._global_listeners]:
            res = listener(event)
            if asyncio.iscoroutine(res):
                await res
        return event

    async def set_run_status(self, run_id: str, status: RunStatus, message: str = "") -> None:
        state = self._runs[run_id]
        state.status = status
        state.updated_at = utc_now()
        self.repository.save_run_state(state)
        await self.emit(
            run_id,
            "run_status",
            message or f"Run status changed to {status.value}",
            {"status": status.value},
        )

    async def register_dag(self, run_id: str, dag: DAGPlan) -> None:
        state = self._runs[run_id]
        state.dag_versions.append(dag)
        state.current_dag_version = dag.version
        state.updated_at = utc_now()
        self.repository.save_run_state(state)
        self.repository.save_dag_version(dag)

    async def update_task_status(
        self,
        run_id: str,
        dag: DAGPlan,
        node: TaskNode,
        new_status: TaskStatus,
        message: str = "",
    ) -> None:
        node.status = new_status
        state = self._runs[run_id]
        state.updated_at = utc_now()
        await self.emit(
            run_id,
            "task_status",
            message or f"Task {node.task_id} ({node.assigned_agent.value}) -> {new_status.value}",
            {
                "dag_version": dag.version,
                "task_id": node.task_id,
                "assigned_agent": node.assigned_agent.value,
                "status": new_status.value,
                "duration_ms": node.duration_ms,
                "error_message": node.error_message,
                "retry_count": node.retry_count,
            },
        )

    async def record_recovery(self, run_id: str, attempt: RecoveryAttempt) -> None:
        state = self._runs[run_id]
        state.recovery_attempts.append(attempt)
        state.updated_at = utc_now()
        self.repository.save_recovery_attempt(run_id, attempt)
        await self.emit(
            run_id,
            "recovery",
            f"Recovery #{attempt.attempt_number}: {attempt.action} for {attempt.failed_task_id}",
            attempt.model_dump(mode="json"),
        )
