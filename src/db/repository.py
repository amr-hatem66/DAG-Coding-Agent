"""Persistence repository for saving DAG runs, versions, tasks, and recovery logs to SQL Server."""

from __future__ import annotations

import json
import time
from typing import Any

from src.dag.visualizer import DAGVisualizer
from src.db.orm_models import (
    DAGEdgeORM,
    DAGTaskORM,
    DAGVersionORM,
    ExecutionRunORM,
    RecoveryLogORM,
)
from src.db.sqlserver import (
    SQLServerConfigError,
    SQLServerConnectionError,
    SQLServerManager,
    SQLServerQueryError,
)
from src.models.dag import DAGPlan
from src.models.state import ExecutionState, RecoveryAttempt


class SQLServerExecutionRepository:
    """Persists orchestration state to Microsoft SQL Server with safe error reporting."""

    def __init__(self, db_manager: SQLServerManager | None = None) -> None:
        self.db_manager = db_manager or SQLServerManager()
        self.last_error: str | None = None
        self._retry_after: float = 0.0

    def _is_circuit_open(self) -> bool:
        return time.monotonic() < self._retry_after

    def _trip_circuit(self, error: str, cooldown_sec: float = 60.0) -> None:
        self.last_error = error
        self._retry_after = time.monotonic() + cooldown_sec

    def health_check(self) -> dict[str, Any]:
        return self.db_manager.test_connection()

    def save_run_state(self, state: ExecutionState) -> dict[str, Any]:
        """Persist or update the run record in Microsoft SQL Server."""
        if not self.db_manager.settings.has_sqlserver_config:
            return {"persisted": False, "reason": "SQL Server not configured in environment."}
        if self._is_circuit_open():
            return {"persisted": False, "error": self.last_error}
        try:
            with self.db_manager.session_scope() as session:
                existing = session.get(ExecutionRunORM, state.run_id)
                summary_json = state.summary.model_dump_json() if state.summary else None
                requires_db = bool(state.current_dag.requires_database) if state.current_dag else False
                if existing is None:
                    session.add(
                        ExecutionRunORM(
                            run_id=state.run_id,
                            user_request=state.user_request,
                            workspace_path=state.workspace_path,
                            status=state.status.value,
                            current_dag_version=max(1, state.current_dag_version),
                            requires_database=requires_db,
                            summary_json=summary_json,
                        )
                    )
                else:
                    existing.status = state.status.value
                    existing.current_dag_version = max(1, state.current_dag_version)
                    existing.requires_database = requires_db
                    existing.summary_json = summary_json
            self.last_error = None
            return {"persisted": True, "database": self.db_manager.settings.mssql_database}
        except (SQLServerConfigError, SQLServerConnectionError, SQLServerQueryError) as exc:
            self._trip_circuit(str(exc))
            return {"persisted": False, "error": str(exc)}

    def save_dag_version(self, dag: DAGPlan) -> dict[str, Any]:
        """Persist a DAG version, its tasks, and its edges to SQL Server."""
        if not self.db_manager.settings.has_sqlserver_config:
            return {"persisted": False, "reason": "SQL Server not configured in environment."}
        if self._is_circuit_open():
            return {"persisted": False, "error": self.last_error}
        try:
            with self.db_manager.session_scope() as session:
                if session.get(DAGVersionORM, dag.dag_id) is None:
                    session.add(
                        DAGVersionORM(
                            dag_id=dag.dag_id,
                            run_id=dag.run_id,
                            version=dag.version,
                            reason=dag.replan_reason,
                            dag_json=dag.model_dump_json(),
                            mermaid_diagram=DAGVisualizer.to_mermaid(dag),
                            is_valid=True,
                        )
                    )
                    for node in dag.nodes:
                        session.add(
                            DAGTaskORM(
                                dag_id=dag.dag_id,
                                run_id=dag.run_id,
                                task_id=node.task_id,
                                title=node.title,
                                description=node.description,
                                assigned_agent=node.assigned_agent.value,
                                status=node.status.value,
                                input_spec_json=json.dumps(node.input_spec),
                                expected_output=node.expected_output,
                                execution_result_json=(
                                    node.execution_result.model_dump_json()
                                    if node.execution_result
                                    else None
                                ),
                                error_message=node.error_message,
                                retry_count=node.retry_count,
                                started_at=node.started_at,
                                completed_at=node.completed_at,
                                duration_ms=node.duration_ms,
                            )
                        )
                    for edge in dag.edges:
                        session.add(
                            DAGEdgeORM(
                                dag_id=dag.dag_id,
                                source_task_id=edge.source,
                                target_task_id=edge.target,
                            )
                        )
            self.last_error = None
            return {"persisted": True, "dag_id": dag.dag_id}
        except (SQLServerConfigError, SQLServerConnectionError, SQLServerQueryError) as exc:
            self._trip_circuit(str(exc))
            return {"persisted": False, "error": str(exc)}

    def save_recovery_attempt(self, run_id: str, attempt: RecoveryAttempt) -> dict[str, Any]:
        """Record a recovery or replanning attempt in dbo.recovery_logs."""
        if not self.db_manager.settings.has_sqlserver_config:
            return {"persisted": False, "reason": "SQL Server not configured in environment."}
        if self._is_circuit_open():
            return {"persisted": False, "error": self.last_error}
        try:
            with self.db_manager.session_scope() as session:
                session.add(
                    RecoveryLogORM(
                        run_id=run_id,
                        failed_dag_version=attempt.failed_dag_version,
                        new_dag_version=attempt.new_dag_version,
                        failed_task_id=attempt.failed_task_id,
                        error_type=attempt.error_type,
                        error_message=attempt.error_message,
                        action_taken=attempt.action,
                    )
                )
            self.last_error = None
            return {"persisted": True}
        except (SQLServerConfigError, SQLServerConnectionError, SQLServerQueryError) as exc:
            self._trip_circuit(str(exc))
            return {"persisted": False, "error": str(exc)}
