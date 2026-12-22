"""Core structured models for tasks, DAGs, agent outputs, integration, and recovery."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AgentRole(str, Enum):
    """The four specialized coding subagents (Planner orchestrates; Integrator is a non-agent component)."""

    FRONTEND = "FrontendWorker"
    BACKEND = "BackendWorker"
    DATABASE = "DatabaseWorker"
    QA = "QAWorker"


class TaskStatus(str, Enum):
    """Lifecycle states of a task node in the DAG."""

    PENDING = "Pending"
    READY = "Ready"
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    BLOCKED = "Blocked"


class GeneratedFile(BaseModel):
    """A code or configuration artifact produced by a subagent."""

    path: str = Field(..., description="Relative file path inside the target workspace")
    content: str = Field(..., description="File content")
    language: str = Field(default="text", description="Language or format identifier")
    merge_strategy: str = Field(
        default="create_or_update",
        description="One of: create_or_update, append_section, preserve_existing",
    )
    description: str = Field(default="", description="Short explanation of the artifact")


class ExecutionResult(BaseModel):
    """Structured output returned by a subagent upon task completion or failure."""

    task_id: str
    agent: AgentRole
    success: bool
    summary: str
    files: list[GeneratedFile] = Field(default_factory=list)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    error_type: str | None = None
    recoverable: bool = True
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime = Field(default_factory=utc_now)
    duration_ms: int = 0


class TaskNode(BaseModel):
    """A single node in the dynamically generated Directed Acyclic Graph."""

    task_id: str
    title: str
    description: str
    assigned_agent: AgentRole
    dependencies: list[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    input_spec: dict[str, Any] = Field(default_factory=dict)
    expected_output: str = ""
    execution_result: ExecutionResult | None = None
    retry_count: int = 0
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error_message: str | None = None


class DAGEdge(BaseModel):
    """A directed dependency edge: source must complete before target starts."""

    source: str
    target: str


class RequestAnalysis(BaseModel):
    """Structured requirements analysis produced by the Planner Agent."""

    raw_request: str
    project_name: str
    summary: str
    domains: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    features: list[str] = Field(default_factory=list)
    needs_frontend: bool = False
    needs_backend: bool = False
    needs_database: bool = False
    needs_qa: bool = True
    needs_auth: bool = False
    existing_files: list[str] = Field(default_factory=list)
    existing_stack: list[str] = Field(default_factory=list)
    architecture_notes: list[str] = Field(default_factory=list)


class DAGPlan(BaseModel):
    """A validated, versioned Directed Acyclic Graph representing an execution plan."""

    dag_id: str
    run_id: str
    version: int = 1
    request_summary: str
    architecture_notes: list[str] = Field(default_factory=list)
    requires_database: bool = False
    nodes: list[TaskNode] = Field(default_factory=list)
    edges: list[DAGEdge] = Field(default_factory=list)
    topological_order: list[str] = Field(default_factory=list)
    execution_levels: list[list[str]] = Field(default_factory=list)
    replan_reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)

    def get_node(self, task_id: str) -> TaskNode | None:
        for node in self.nodes:
            if node.task_id == task_id:
                return node
        return None

    def active_agents(self) -> list[str]:
        seen: list[str] = []
        for node in self.nodes:
            val = node.assigned_agent.value
            if val not in seen:
                seen.append(val)
        return seen


class FailureReport(BaseModel):
    """Structured failure report sent from RecoveryController to PlannerAgent."""

    run_id: str
    dag_version: int
    failed_task_id: str
    assigned_agent: AgentRole
    error_type: str
    error_message: str
    root_cause: str
    retry_attempts: int
    completed_task_ids: list[str] = Field(default_factory=list)
    blocked_task_ids: list[str] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


class MergeConflict(BaseModel):
    """Details of a file conflict detected and resolved by the IntegrationComponent."""

    path: str
    sources: list[str]
    resolution: str
    preserved_existing: bool = False


class MergeReport(BaseModel):
    """Output of the IntegrationComponent (non-agent merge & compatibility verifier)."""

    workspace_path: str
    files_written: list[str] = Field(default_factory=list)
    files_preserved: list[str] = Field(default_factory=list)
    conflicts: list[MergeConflict] = Field(default_factory=list)
    compatibility_checks: list[dict[str, Any]] = Field(default_factory=list)
    compatible: bool = True
    summary: str = ""


class ExecutionSummary(BaseModel):
    """Final report returned to the user after DAG execution, merge, and verification."""

    run_id: str
    status: str
    user_request: str
    final_dag_version: int
    total_dag_versions: int
    agents_used: list[str] = Field(default_factory=list)
    tasks_completed: int = 0
    tasks_failed: int = 0
    tasks_blocked: int = 0
    total_tasks: int = 0
    recovery_attempts: int = 0
    files_generated: list[str] = Field(default_factory=list)
    merge_report: MergeReport | None = None
    qa_passed: bool = True
    qa_details: dict[str, Any] = Field(default_factory=dict)
    database_status: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0
    highlights: list[str] = Field(default_factory=list)
