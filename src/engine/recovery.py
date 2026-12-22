"""Recovery Controller: captures failures, diagnoses root causes, and triggers Planner replanning (DAG V2)."""

from __future__ import annotations

from src.agents.planner import PlannerAgent
from src.models.dag import DAGPlan, FailureReport, RequestAnalysis
from src.models.state import RecoveryAttempt


class RecoveryController:
    """
    Handles task execution failures without ever adding backward edges to an existing DAG.

    Workflow on failure:
    1. Receive structured FailureReport with error and execution context.
    2. Determine whether replanning is permitted (within max_replan_versions & recoverable).
    3. Send FailureReport to PlannerAgent.replan() to generate a new acyclic DAG version (V2, V3...).
    4. Record a structured RecoveryAttempt audit log.
    """

    def __init__(self, planner: PlannerAgent, max_replan_versions: int = 3) -> None:
        self.planner = planner
        self.max_replan_versions = max(1, max_replan_versions)

    def recover(
        self,
        failed_dag: DAGPlan,
        analysis: RequestAnalysis,
        failure_report: FailureReport,
        attempt_number: int,
    ) -> tuple[DAGPlan | None, RecoveryAttempt]:
        """Attempt recovery by asking PlannerAgent for a new DAG version."""
        is_recoverable = bool(failure_report.context.get("recoverable", True))
        can_replan = is_recoverable and failed_dag.version < self.max_replan_versions

        if not can_replan:
            reason = (
                "Non-recoverable failure"
                if not is_recoverable
                else f"Reached maximum DAG version limit ({self.max_replan_versions})"
            )
            attempt = RecoveryAttempt(
                attempt_number=attempt_number,
                failed_dag_version=failed_dag.version,
                new_dag_version=None,
                failed_task_id=failure_report.failed_task_id,
                error_type=failure_report.error_type,
                error_message=failure_report.error_message,
                root_cause=f"{failure_report.root_cause} ({reason})",
                action="abort",
            )
            return None, attempt

        new_dag = self.planner.replan(
            previous_dag=failed_dag,
            analysis=analysis,
            failure_report=failure_report,
        )

        attempt = RecoveryAttempt(
            attempt_number=attempt_number,
            failed_dag_version=failed_dag.version,
            new_dag_version=new_dag.version,
            failed_task_id=failure_report.failed_task_id,
            error_type=failure_report.error_type,
            error_message=failure_report.error_message,
            root_cause=failure_report.root_cause,
            action="replan",
        )
        return new_dag, attempt
