"""
Comprehensive test suite covering all 9 required scenarios plus LangGraph, NetworkX,
IntegrationComponent conflict preservation, dynamic DAG differentiation, and FastAPI endpoints.
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

import networkx as nx
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.config import Settings
from src.dag.builder import DAGBuilder
from src.dag.validator import DAGValidationError, DAGValidator
from src.db.sqlserver import (
    SQLServerConfigError,
    SQLServerConnectionError,
    SQLServerManager,
)
from src.engine.orchestrator import DAGOrchestrator
from src.models.dag import AgentRole, TaskNode, TaskStatus
from src.models.state import RunStatus


class TestDynamicDAGMultiAgentSystem(unittest.TestCase):
    """Validates every architectural requirement and all 9 mandatory test scenarios."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)
        self.settings = Settings(
            MSSQL_SERVER="",
            MSSQL_DATABASE="",
            MSSQL_USER="",
            MSSQL_PASSWORD="",
            TARGET_WORKSPACE=str(self.workspace),
            MAX_PARALLEL_TASKS=4,
            MAX_REPLAN_VERSIONS=3,
            MAX_TASK_RETRIES=1,
        )
        self.orchestrator = DAGOrchestrator(settings=self.settings)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    # Scenario 1: A simple task requiring only one Subagent
    # ------------------------------------------------------------------
    def test_01_single_subagent_task(self) -> None:
        displayed_before_exec: list[bool] = []

        def on_dag_ready(dag, _state):
            # All nodes must still be Pending when DAG is displayed before execution
            all_pending = all(n.status == TaskStatus.PENDING for n in dag.nodes)
            displayed_before_exec.append(all_pending)

        state = asyncio.run(
            self.orchestrator.run(
                user_request="Create a simple responsive pricing card UI component only",
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.01, "pre_execution_pause_sec": 0.0},
                on_dag_ready=on_dag_ready,
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        self.assertTrue(state.dag_displayed_before_execution)
        self.assertEqual(displayed_before_exec, [True])
        assert state.summary is not None
        self.assertEqual(state.summary.agents_used, [AgentRole.FRONTEND.value])
        self.assertEqual(state.summary.total_tasks, 1)
        self.assertEqual(state.summary.tasks_completed, 1)

    # ------------------------------------------------------------------
    # Scenario 2: A task requiring multiple Subagents
    # ------------------------------------------------------------------
    def test_02_multiple_subagents_full_stack(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request=(
                    "Build a full-stack e-commerce dashboard with user authentication, "
                    "product and order REST API, Microsoft SQL Server database migrations, and QA tests"
                ),
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.01, "pre_execution_pause_sec": 0.0},
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        assert state.summary is not None
        self.assertEqual(
            set(state.summary.agents_used),
            {
                AgentRole.FRONTEND.value,
                AgentRole.BACKEND.value,
                AgentRole.DATABASE.value,
                AgentRole.QA.value,
            },
        )
        self.assertTrue(state.summary.qa_passed)
        self.assertGreaterEqual(len(state.summary.files_generated), 6)

        # Verify LangGraph checkpointer recorded shared state & inter-agent messages
        checkpoint = self.orchestrator.graph.get_state(
            {"configurable": {"thread_id": state.run_id}}
        )
        messages = checkpoint.values.get("agent_messages", [])
        self.assertGreaterEqual(len(messages), 4)
        self.assertEqual(messages[0]["sender"], "PlannerAgent")

    # ------------------------------------------------------------------
    # Scenario 3: Independent tasks that should run in parallel
    # ------------------------------------------------------------------
    def test_03_independent_tasks_run_in_parallel(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request=(
                    "Build a full-stack inventory dashboard with product REST API and "
                    "Microsoft SQL Server database schema"
                ),
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.12, "pre_execution_pause_sec": 0.0},
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        dag = state.current_dag
        assert dag is not None

        # Wave 0 must contain independent tasks (T_DB_SCHEMA and T_FE_UI)
        wave0 = dag.execution_levels[0]
        self.assertGreaterEqual(len(wave0), 2)
        self.assertIn("T_DB_SCHEMA", wave0)
        self.assertIn("T_FE_UI", wave0)

        n1 = dag.get_node("T_DB_SCHEMA")
        n2 = dag.get_node("T_FE_UI")
        assert n1 and n2 and n1.started_at and n1.completed_at and n2.started_at and n2.completed_at

        # True wall-clock overlap: both started before the other finished
        self.assertLess(n1.started_at, n2.completed_at)
        self.assertLess(n2.started_at, n1.completed_at)

    # ------------------------------------------------------------------
    # Scenario 4: Tasks with sequential dependencies
    # ------------------------------------------------------------------
    def test_04_sequential_dependencies_order(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request=(
                    "Create a Microsoft SQL Server database schema with stored procedures "
                    "and a backend REST API for customer orders with QA tests"
                ),
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.03, "pre_execution_pause_sec": 0.0},
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        dag = state.current_dag
        assert dag is not None

        # Verify every edge strictly obeys source.completed_at <= target.started_at
        for edge in dag.edges:
            src = dag.get_node(edge.source)
            dst = dag.get_node(edge.target)
            assert src and dst and src.completed_at and dst.started_at
            self.assertLessEqual(
                src.completed_at,
                dst.started_at,
                f"Dependency violated: {edge.source} completed after {edge.target} started",
            )

        # Verify NetworkX DiGraph reflects exact edges and acyclicity
        nx_graph = DAGBuilder.to_networkx(dag)
        self.assertTrue(nx.is_directed_acyclic_graph(nx_graph))
        self.assertEqual(nx_graph.number_of_nodes(), len(dag.nodes))
        self.assertEqual(nx_graph.number_of_edges(), len(dag.edges))

    # ------------------------------------------------------------------
    # Scenario 5: An invalid DAG containing a cycle
    # ------------------------------------------------------------------
    def test_05_invalid_cyclic_dag_rejected(self) -> None:
        cyclic_nodes = [
            TaskNode(
                task_id="T1",
                title="Task 1",
                description="Depends on T3",
                assigned_agent=AgentRole.BACKEND,
                dependencies=["T3"],
            ),
            TaskNode(
                task_id="T2",
                title="Task 2",
                description="Depends on T1",
                assigned_agent=AgentRole.FRONTEND,
                dependencies=["T1"],
            ),
            TaskNode(
                task_id="T3",
                title="Task 3",
                description="Depends on T2",
                assigned_agent=AgentRole.QA,
                dependencies=["T2"],
            ),
        ]

        with self.assertRaises(DAGValidationError) as ctx:
            DAGBuilder.build(
                run_id="cycle-test",
                request_summary="Invalid cyclic plan",
                nodes=cyclic_nodes,
            )

        self.assertIn("Circular dependency detected", str(ctx.exception))
        self.assertGreaterEqual(len(ctx.exception.cycle_path), 3)

    # ------------------------------------------------------------------
    # Scenario 6: A task failure requiring recovery and a new DAG (V2)
    # ------------------------------------------------------------------
    def test_06_task_failure_recovery_and_dag_v2(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request="Build a stateless task manager REST API without database and add QA tests",
                workspace_path=str(self.workspace),
                options={
                    "simulated_delay_sec": 0.01,
                    "pre_execution_pause_sec": 0.0,
                    "inject_failures": {
                        "T_BE_API": {
                            "error_type": "SpecificationMismatchError",
                            "message": "Contract mismatch in backend handler",
                            "recoverable": True,
                        }
                    },
                },
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        self.assertEqual(len(state.dag_versions), 2)
        self.assertEqual(state.current_dag_version, 2)
        self.assertEqual(len(state.recovery_attempts), 1)
        self.assertEqual(state.recovery_attempts[0].action, "replan")
        self.assertEqual(state.recovery_attempts[0].failed_dag_version, 1)
        self.assertEqual(state.recovery_attempts[0].new_dag_version, 2)

        # V1 had failed task + blocked downstream QA task
        dag_v1 = state.dag_versions[0]
        self.assertEqual(dag_v1.get_node("T_BE_API").status, TaskStatus.FAILED)
        self.assertEqual(dag_v1.get_node("T_QA_VERIFY").status, TaskStatus.BLOCKED)

        # V2 is strictly acyclic (NO backward edges!) and completed 100%
        dag_v2 = state.dag_versions[1]
        self.assertTrue(nx.is_directed_acyclic_graph(DAGBuilder.to_networkx(dag_v2)))
        self.assertIn("T_FIX_V2_T_BE_API", [n.task_id for n in dag_v2.nodes])
        self.assertTrue(all(n.status == TaskStatus.COMPLETED for n in dag_v2.nodes))

    # ------------------------------------------------------------------
    # Scenario 7: A request requiring no database changes
    # ------------------------------------------------------------------
    def test_07_request_requiring_no_database(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request="Build a stateless currency converter REST API without database and a dashboard UI",
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.01, "pre_execution_pause_sec": 0.0},
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        assert state.current_dag is not None and state.summary is not None
        self.assertFalse(state.current_dag.requires_database)
        self.assertNotIn(AgentRole.DATABASE.value, state.summary.agents_used)
        self.assertFalse(any(f.endswith(".sql") for f in state.summary.files_generated))

    # ------------------------------------------------------------------
    # Scenario 8: Request requiring SQL Server database creation & schema changes
    # ------------------------------------------------------------------
    def test_08_sql_server_schema_and_migrations(self) -> None:
        state = asyncio.run(
            self.orchestrator.run(
                user_request=(
                    "Design a Microsoft SQL Server database schema with tables, relationships, "
                    "indexes, and stored procedures for hospital patient appointments"
                ),
                workspace_path=str(self.workspace),
                options={"simulated_delay_sec": 0.01, "pre_execution_pause_sec": 0.0},
            )
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        assert state.current_dag is not None and state.summary is not None
        self.assertTrue(state.current_dag.requires_database)
        self.assertIn(AgentRole.DATABASE.value, state.summary.agents_used)

        sql_files = [f for f in state.summary.files_generated if f.endswith(".sql")]
        self.assertGreaterEqual(len(sql_files), 2)

        schema_content = (self.workspace / sql_files[0]).read_text(encoding="utf-8")
        self.assertIn("IDENTITY(1,1)", schema_content)
        self.assertIn("NVARCHAR", schema_content)
        self.assertIn("DATETIME2", schema_content)
        self.assertNotIn("sqlite", schema_content.lower())

        # Verify generated SQLAlchemy session uses mssql+pyodbc and env vars (no hardcoded creds)
        session_files = [f for f in state.summary.files_generated if f.endswith("_session.py")]
        self.assertEqual(len(session_files), 1)
        session_src = (self.workspace / session_files[0]).read_text(encoding="utf-8")
        self.assertIn("mssql+pyodbc", session_src)
        self.assertIn("MSSQL_PASSWORD", session_src)
        self.assertIn("MSSQL_SERVER", session_src)

    # ------------------------------------------------------------------
    # Scenario 9: SQL Server connection failure and error handling
    # ------------------------------------------------------------------
    def test_09_sql_server_connection_failure_handling(self) -> None:
        # Case A: Missing configuration -> SQLServerConfigError
        unconfigured = SQLServerManager(self.settings)
        status = unconfigured.test_connection()
        self.assertFalse(status["connected"])
        self.assertEqual(status["error_type"], "SQLServerConfigError")
        with self.assertRaises(SQLServerConfigError):
            unconfigured.ensure_connected()

        # Case B: Invalid/unreachable SQL Server host -> SQLServerConnectionError with redacted password
        bad_secret = "SuperSecret!Pass123"
        bad_settings = Settings(
            MSSQL_SERVER="127.0.0.1",
            MSSQL_PORT=19999,
            MSSQL_DATABASE="NonExistentDB",
            MSSQL_USER="sa",
            MSSQL_PASSWORD=bad_secret,
            MSSQL_CONNECTION_TIMEOUT=1,
        )
        bad_manager = SQLServerManager(bad_settings)
        diag = bad_manager.test_connection()
        self.assertFalse(diag["connected"])
        self.assertEqual(diag["error_type"], "SQLServerConnectionError")
        self.assertNotIn(bad_secret, str(diag["error"]))

        with self.assertRaises(SQLServerConnectionError) as ctx:
            bad_manager.ensure_connected()
        self.assertNotIn(bad_secret, str(ctx.exception))

    # ------------------------------------------------------------------
    # Additional verification: Different requests generate different DAGs
    # ------------------------------------------------------------------
    def test_10_different_requests_generate_different_dags(self) -> None:
        _, dag_ui = self.orchestrator.planner.create_dag(
            run_id="diff-1",
            user_request="Create a simple responsive landing page only",
            workspace_path=str(self.workspace),
        )
        _, dag_api = self.orchestrator.planner.create_dag(
            run_id="diff-2",
            user_request="Build a stateless invoice calculator REST API without database",
            workspace_path=str(self.workspace),
        )
        _, dag_full = self.orchestrator.planner.create_dag(
            run_id="diff-3",
            user_request="Build a full-stack LMS portal with login authentication, courses API, and SQL Server database",
            workspace_path=str(self.workspace),
        )

        ids_ui = [n.task_id for n in dag_ui.nodes]
        ids_api = [n.task_id for n in dag_api.nodes]
        ids_full = [n.task_id for n in dag_full.nodes]

        self.assertNotEqual(ids_ui, ids_api)
        self.assertNotEqual(ids_api, ids_full)
        self.assertNotEqual(ids_ui, ids_full)
        self.assertLess(len(ids_ui), len(ids_full))

    # ------------------------------------------------------------------
    # Additional verification: FastAPI REST endpoints & Integration conflict preservation
    # ------------------------------------------------------------------
    def test_11_fastapi_endpoints_and_existing_file_preservation(self) -> None:
        # Pre-populate an existing file to verify IntegrationComponent preserves it
        existing_dir = self.workspace / "frontend"
        existing_dir.mkdir(parents=True, exist_ok=True)
        existing_file = existing_dir / "pricing_card_component.html"
        existing_file.write_text("<!-- existing working code -->", encoding="utf-8")

        app = create_app(self.orchestrator)
        client = TestClient(app)

        health_resp = client.get("/api/health")
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.json()["status"], "ok")

        run_resp = client.post(
            "/api/runs",
            json={
                "user_request": "Create a simple pricing card UI component only",
                "workspace_path": str(self.workspace),
                "simulated_delay_sec": 0.01,
                "run_sync": True,
            },
        )
        self.assertEqual(run_resp.status_code, 200)
        body = run_resp.json()
        self.assertEqual(body["status"], "Completed")
        self.assertGreaterEqual(len(body["dag_layouts"]), 1)

        # Confirm backup of pre-existing file was preserved safely
        self.assertTrue((existing_dir / "pricing_card_component.html.bak").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
