"""Base abstraction for the four specialized coding Subagents."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from typing import Any

from src.models.dag import AgentRole, ExecutionResult, TaskNode, utc_now


class BaseSubagent(ABC):
    """Common interface and execution wrapper for Frontend, Backend, Database, and QA workers."""

    role: AgentRole
    capabilities: tuple[str, ...] = ()

    async def run(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        """Execute a task with timing, structured error capture, and optional async work."""
        started_at = utc_now()
        t0 = time.perf_counter()

        # Optional delay for demonstrating/testing true parallel execution
        sim_delay = float(task.input_spec.get("simulated_delay_sec", 0.03))
        if sim_delay > 0:
            await asyncio.sleep(sim_delay)

        # Support controlled failure simulation for recovery & replanning testing
        sim_failure = task.input_spec.get("simulate_failure")
        if sim_failure and not task.input_spec.get("remediated", False):
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            err_type = (
                sim_failure.get("error_type", "RuntimeError")
                if isinstance(sim_failure, dict)
                else "RuntimeError"
            )
            err_msg = (
                sim_failure.get("message", "Simulated task execution failure")
                if isinstance(sim_failure, dict)
                else str(sim_failure)
            )
            recoverable = (
                bool(sim_failure.get("recoverable", True))
                if isinstance(sim_failure, dict)
                else True
            )
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=False,
                summary=f"Task {task.task_id} failed: {err_msg}",
                error=err_msg,
                error_type=err_type,
                recoverable=recoverable,
                started_at=started_at,
                completed_at=utc_now(),
                duration_ms=elapsed_ms,
            )

        try:
            result = await self.execute(task, upstream_results, workspace_path)
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            result.started_at = started_at
            result.completed_at = utc_now()
            result.duration_ms = elapsed_ms
            return result
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=False,
                summary=f"{self.role.value} encountered {type(exc).__name__}: {exc}",
                error=str(exc),
                error_type=type(exc).__name__,
                recoverable=True,
                started_at=started_at,
                completed_at=utc_now(),
                duration_ms=elapsed_ms,
            )

    @abstractmethod
    async def execute(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        """Implement domain-specific work and return a structured ExecutionResult."""
