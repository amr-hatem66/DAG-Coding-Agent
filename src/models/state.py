"""Execution state, recovery tracking, and real-time event models."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field

from src.models.dag import DAGPlan, ExecutionSummary, MergeReport, RequestAnalysis


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(str, Enum):
    PENDING = "Pending"
    PLANNING = "Planning"
    DAG_READY = "DAGReady"
    RUNNING = "Running"
    INTEGRATING = "Integrating"
    RECOVERING = "Recovering"
    COMPLETED = "Completed"
    FAILED = "Failed"


class RecoveryAttempt(BaseModel):
    """Audit record of a retry or DAG replanning action."""

    attempt_number: int
    failed_dag_version: int
    new_dag_version: int | None = None
    failed_task_id: str
    error_type: str
    error_message: str
    root_cause: str
    action: str  # "retry" or "replan" or "abort"
    timestamp: datetime = Field(default_factory=utc_now)


class ExecutionEvent(BaseModel):
    """Structured event emitted during planning, execution, recovery, and merge."""

    event_type: str
    run_id: str
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


class ExecutionState(BaseModel):
    """Complete live and historical state for a single orchestration run."""

    run_id: str
    user_request: str
    workspace_path: str
    status: RunStatus = RunStatus.PENDING
    analysis: RequestAnalysis | None = None
    dag_versions: list[DAGPlan] = Field(default_factory=list)
    current_dag_version: int = 0
    recovery_attempts: list[RecoveryAttempt] = Field(default_factory=list)
    merge_report: MergeReport | None = None
    summary: ExecutionSummary | None = None
    events: list[ExecutionEvent] = Field(default_factory=list)
    dag_displayed_before_execution: bool = False
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @property
    def current_dag(self) -> DAGPlan | None:
        if not self.dag_versions:
            return None
        return self.dag_versions[-1]
