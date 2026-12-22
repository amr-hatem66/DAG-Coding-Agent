"""LangGraph-powered Multi-Agent Orchestrator coordinating Planner, custom DAGScheduler, Recovery, and Integrator."""

from __future__ import annotations

import asyncio
import operator
import time
import uuid
from typing import Annotated, Any, Awaitable, Callable, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from src.agents.backend_worker import BackendWorker
from src.agents.base import BaseSubagent
from src.agents.database_worker import DatabaseWorker
from src.agents.frontend_worker import FrontendWorker
from src.agents.planner import PlannerAgent
from src.agents.qa_worker import QAWorker
from src.config import Settings, get_settings
from src.dag.visualizer import DAGVisualizer
from src.db.repository import SQLServerExecutionRepository
from src.db.sqlserver import SQLServerManager
from src.engine.integrator import IntegrationComponent
from src.engine.recovery import RecoveryController
from src.engine.scheduler import DAGScheduler
from src.engine.state_manager import StateManager
from src.models.dag import (
    AgentRole,
    DAGPlan,
    ExecutionSummary,
    FailureReport,
    MergeReport,
    RequestAnalysis,
    TaskStatus,
)
from src.models.state import ExecutionState, RunStatus


DAGDisplayCallback = Callable[[DAGPlan, ExecutionState], Awaitable[None] | None]


class OrchestratorGraphState(TypedDict, total=False):
    """JSON-serializable shared LangGraph state for multi-agent orchestration, messaging, and recovery."""

    run_id: str
    user_request: str
    workspace_path: str
    options: dict[str, Any]
    started_monotonic: float
    current_dag_version: int
    succeeded: bool
    failure_report_data: dict[str, Any] | None
    attempt_counter: int
    replan_created: bool
    agent_messages: Annotated[list[dict[str, Any]], operator.add]


class DAGOrchestrator:
    """
    LangGraph-based Multi-Agent Orchestrator.

    Architecture:
    - LangGraph StateGraph manages orchestration workflow, shared state,
      inter-agent communication (`agent_messages`), checkpointing, and recovery routing.
    - NetworkX (via DAGBuilder/DAGValidator) guarantees strictly acyclic project-task DAGs.
    - Custom DAGScheduler executes independent project tasks in parallel and manages
      task-level dependencies and output propagation.
    - IntegrationComponent (non-agent) merges outputs and verifies cross-layer compatibility.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        state_manager: StateManager | None = None,
        db_manager: SQLServerManager | None = None,
        workers: dict[AgentRole, BaseSubagent] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.db_manager = db_manager or SQLServerManager(self.settings)
        self.repository = SQLServerExecutionRepository(self.db_manager)
        self.state_manager = state_manager or StateManager(self.repository)
        self.planner = PlannerAgent()
        self.workers: dict[AgentRole, BaseSubagent] = workers or {
            AgentRole.FRONTEND: FrontendWorker(),
            AgentRole.BACKEND: BackendWorker(),
            AgentRole.DATABASE: DatabaseWorker(db_manager=self.db_manager),
            AgentRole.QA: QAWorker(),
        }
        self.scheduler = DAGScheduler(
            workers=self.workers,
            state_manager=self.state_manager,
            max_parallel_tasks=self.settings.max_parallel_tasks,
            max_task_retries=self.settings.max_task_retries,
        )
        self.integrator = IntegrationComponent()
        self.recovery = RecoveryController(
            planner=self.planner,
            max_replan_versions=self.settings.max_replan_versions,
        )
        self._display_callbacks: dict[str, DAGDisplayCallback] = {}
        self._checkpointer = MemorySaver()
        self.graph = self._build_langgraph()

    def _build_langgraph(self):
        """Construct and compile the LangGraph orchestration StateGraph."""
        builder = StateGraph(OrchestratorGraphState)

        builder.add_node("planner", self._node_planner)
        builder.add_node("display_dag", self._node_display_dag)
        builder.add_node("execute_dag", self._node_execute_dag)
        builder.add_node("recovery", self._node_recovery)
        builder.add_node("integrate", self._node_integrate)
        builder.add_node("summarize", self._node_summarize)

        builder.add_edge(START, "planner")
        builder.add_edge("planner", "display_dag")
        builder.add_edge("display_dag", "execute_dag")
        builder.add_conditional_edges(
            "execute_dag",
            self._route_after_execution,
            {
                "integrate": "integrate",
                "recovery": "recovery",
            },
        )
        builder.add_conditional_edges(
            "recovery",
            self._route_after_recovery,
            {
                "display_dag": "display_dag",
                "integrate": "integrate",
            },
        )
        builder.add_edge("integrate", "summarize")
        builder.add_edge("summarize", END)

        return builder.compile(checkpointer=self._checkpointer)

    async def _node_planner(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        user_request = gstate["user_request"]
        ws = gstate["workspace_path"]
        opts = gstate.get("options", {})

        await self.state_manager.emit(
            run_id,
            "planning_started",
            f"Planner Agent analyzing request and inspecting workspace '{ws}'...",
        )
        analysis, dag = self.planner.create_dag(
            run_id=run_id,
            user_request=user_request,
            workspace_path=ws,
            options=opts,
        )
        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None
        exec_state.analysis = analysis
        await self.state_manager.register_dag(run_id, dag)

        return {
            "current_dag_version": dag.version,
            "attempt_counter": 0,
            "replan_created": False,
            "agent_messages": [
                {
                    "sender": "PlannerAgent",
                    "recipient": "DAGScheduler",
                    "type": "dag_plan_created",
                    "dag_version": dag.version,
                    "task_count": len(dag.nodes),
                    "agents": dag.active_agents(),
                }
            ],
        }

    async def _node_display_dag(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        opts = gstate.get("options", {})
        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None and exec_state.current_dag is not None
        current_dag = exec_state.current_dag

        if current_dag.version == 1:
            await self.state_manager.set_run_status(
                run_id,
                RunStatus.DAG_READY,
                f"DAG v{current_dag.version} generated and validated ({len(current_dag.nodes)} tasks, {len(current_dag.edges)} edges).",
            )
        await self.state_manager.emit(
            run_id,
            "dag_ready",
            f"Displaying DAG v{current_dag.version} before automatic execution.",
            {"dag": DAGVisualizer.to_ui_layout(current_dag)},
        )

        cb = self._display_callbacks.get(run_id)
        if cb is not None:
            cb_res = cb(current_dag, exec_state)
            if asyncio.iscoroutine(cb_res):
                await cb_res

        exec_state.dag_displayed_before_execution = True

        display_pause = float(opts.get("pre_execution_pause_sec", 0.05))
        if display_pause > 0:
            await asyncio.sleep(display_pause)

        return {
            "agent_messages": [
                {
                    "sender": "Orchestrator",
                    "recipient": "UserUI",
                    "type": "dag_displayed",
                    "dag_version": current_dag.version,
                }
            ]
        }

    async def _node_execute_dag(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None and exec_state.current_dag is not None
        current_dag = exec_state.current_dag
        ws = gstate["workspace_path"]

        await self.state_manager.set_run_status(
            run_id,
            RunStatus.RUNNING,
            f"Executing DAG v{current_dag.version} automatically via parallel DAGScheduler...",
        )
        succeeded, failure_report = await self.scheduler.execute(current_dag, ws)

        msg: dict[str, Any] = {
            "sender": "DAGScheduler",
            "recipient": "IntegrationComponent" if succeeded else "RecoveryController",
            "type": "dag_execution_result",
            "dag_version": current_dag.version,
            "succeeded": succeeded,
        }
        if failure_report is not None:
            msg["failed_task_id"] = failure_report.failed_task_id
            msg["error_type"] = failure_report.error_type

        return {
            "succeeded": succeeded,
            "failure_report_data": failure_report.model_dump(mode="json") if failure_report else None,
            "agent_messages": [msg],
        }

    @staticmethod
    def _route_after_execution(gstate: OrchestratorGraphState) -> str:
        if gstate.get("succeeded") or gstate.get("failure_report_data") is None:
            return "integrate"
        return "recovery"

    async def _node_recovery(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None and exec_state.current_dag is not None and exec_state.analysis is not None
        current_dag = exec_state.current_dag
        analysis = exec_state.analysis
        failure_data = gstate.get("failure_report_data")
        assert failure_data is not None
        failure_report = FailureReport.model_validate(failure_data)

        attempt_counter = gstate.get("attempt_counter", 0) + 1
        await self.state_manager.set_run_status(
            run_id,
            RunStatus.RECOVERING,
            f"Task {failure_report.failed_task_id} failed; Recovery Controller analyzing cause...",
        )
        new_dag, recovery_attempt = self.recovery.recover(
            failed_dag=current_dag,
            analysis=analysis,
            failure_report=failure_report,
            attempt_number=attempt_counter,
        )
        await self.state_manager.record_recovery(run_id, recovery_attempt)

        if new_dag is None:
            return {
                "attempt_counter": attempt_counter,
                "replan_created": False,
                "agent_messages": [
                    {
                        "sender": "RecoveryController",
                        "recipient": "Orchestrator",
                        "type": "recovery_aborted",
                        "failed_task_id": failure_report.failed_task_id,
                    }
                ],
            }

        await self.state_manager.register_dag(run_id, new_dag)
        return {
            "current_dag_version": new_dag.version,
            "failure_report_data": None,
            "attempt_counter": attempt_counter,
            "replan_created": True,
            "agent_messages": [
                {
                    "sender": "RecoveryController",
                    "recipient": "PlannerAgent",
                    "type": "replan_completed",
                    "from_version": current_dag.version,
                    "to_version": new_dag.version,
                    "failed_task_id": failure_report.failed_task_id,
                }
            ],
        }

    @staticmethod
    def _route_after_recovery(gstate: OrchestratorGraphState) -> str:
        return "display_dag" if gstate.get("replan_created") else "integrate"

    async def _node_integrate(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        ws = gstate["workspace_path"]
        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None and exec_state.current_dag is not None
        current_dag = exec_state.current_dag

        await self.state_manager.set_run_status(
            run_id,
            RunStatus.INTEGRATING,
            "Integration Component merging worker outputs and verifying compatibility...",
        )
        merge_report = self.integrator.integrate(current_dag, ws)
        exec_state.merge_report = merge_report
        await self.state_manager.emit(
            run_id,
            "integration_complete",
            merge_report.summary,
            merge_report.model_dump(mode="json"),
        )
        return {
            "agent_messages": [
                {
                    "sender": "IntegrationComponent",
                    "recipient": "Orchestrator",
                    "type": "integration_complete",
                    "files_written": len(merge_report.files_written),
                    "compatible": merge_report.compatible,
                }
            ],
        }

    async def _node_summarize(self, gstate: OrchestratorGraphState) -> dict[str, Any]:
        run_id = gstate["run_id"]
        user_request = gstate["user_request"]
        succeeded = bool(gstate.get("succeeded", False))
        t0 = gstate.get("started_monotonic", time.perf_counter())

        exec_state = self.state_manager.get_run(run_id)
        assert exec_state is not None and exec_state.current_dag is not None and exec_state.merge_report is not None
        current_dag = exec_state.current_dag
        merge_report = exec_state.merge_report

        qa_passed = True
        qa_details: dict[str, Any] = {"executed": False}
        for node in current_dag.nodes:
            if node.assigned_agent == AgentRole.QA and node.execution_result is not None:
                qa_passed = bool(node.execution_result.success)
                qa_details = {
                    "executed": True,
                    "summary": node.execution_result.summary,
                    "metrics": node.execution_result.metrics,
                    "bugs_found": node.execution_result.artifacts.get("bugs_found", []),
                }

        completed_count = sum(1 for n in current_dag.nodes if n.status == TaskStatus.COMPLETED)
        failed_count = sum(1 for n in current_dag.nodes if n.status == TaskStatus.FAILED)
        blocked_count = sum(1 for n in current_dag.nodes if n.status == TaskStatus.BLOCKED)
        final_status = RunStatus.COMPLETED if (succeeded and qa_passed) else RunStatus.FAILED

        duration_ms = int((time.perf_counter() - t0) * 1000)
        db_status = self.db_manager.settings.safe_sqlserver_summary()
        if self.repository.last_error:
            db_status["last_persistence_error"] = self.repository.last_error

        summary = ExecutionSummary(
            run_id=run_id,
            status=final_status.value,
            user_request=user_request,
            final_dag_version=current_dag.version,
            total_dag_versions=len(exec_state.dag_versions),
            agents_used=current_dag.active_agents(),
            tasks_completed=completed_count,
            tasks_failed=failed_count,
            tasks_blocked=blocked_count,
            total_tasks=len(current_dag.nodes),
            recovery_attempts=len(exec_state.recovery_attempts),
            files_generated=merge_report.files_written,
            merge_report=merge_report,
            qa_passed=qa_passed,
            qa_details=qa_details,
            database_status=db_status,
            duration_ms=duration_ms,
            highlights=[
                f"Orchestrated via LangGraph StateGraph; validated DAG v{current_dag.version} via NetworkX.",
                f"Subagents used ({len(current_dag.active_agents())}): {', '.join(current_dag.active_agents())}.",
                f"Tasks completed: {completed_count}/{len(current_dag.nodes)} (failed: {failed_count}, blocked: {blocked_count}).",
                f"Integrated {len(merge_report.files_written)} file(s) with {len(merge_report.conflicts)} conflict(s) safely handled.",
                f"Recovery / replan attempts: {len(exec_state.recovery_attempts)}.",
            ],
        )
        exec_state.summary = summary
        await self.state_manager.set_run_status(
            run_id,
            final_status,
            f"Run {final_status.value} in {duration_ms}ms.",
        )
        await self.state_manager.emit(
            run_id,
            "run_completed",
            f"Execution finished with status {final_status.value}.",
            summary.model_dump(mode="json"),
        )
        return {
            "agent_messages": [
                {
                    "sender": "Orchestrator",
                    "recipient": "User",
                    "type": "run_completed",
                    "status": final_status.value,
                }
            ]
        }

    async def run(
        self,
        user_request: str,
        workspace_path: str | None = None,
        run_id: str | None = None,
        options: dict[str, Any] | None = None,
        on_dag_ready: DAGDisplayCallback | None = None,
    ) -> ExecutionState:
        """Execute the full Dynamic DAG Multi-Agent workflow via the compiled LangGraph graph."""
        rid = run_id or f"run-{uuid.uuid4().hex[:10]}"
        ws = workspace_path or self.settings.target_workspace
        opts = options or {}

        self.state_manager.create_run(rid, user_request, ws)
        if on_dag_ready is not None:
            self._display_callbacks[rid] = on_dag_ready

        initial_state: OrchestratorGraphState = {
            "run_id": rid,
            "user_request": user_request,
            "workspace_path": ws,
            "options": opts,
            "started_monotonic": time.perf_counter(),
            "agent_messages": [],
        }
        try:
            await self.graph.ainvoke(
                initial_state,
                config={"configurable": {"thread_id": rid}},
            )
        finally:
            self._display_callbacks.pop(rid, None)

        final_state = self.state_manager.get_run(rid)
        assert final_state is not None
        return final_state
