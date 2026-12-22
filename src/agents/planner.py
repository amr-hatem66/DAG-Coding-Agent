"""Planner Agent: analyzes requests, inspects codebase, decomposes tasks, generates and replans DAGs."""

from __future__ import annotations

import re
from typing import Any

from src.agents.inspector import CodebaseInspector
from src.dag.builder import DAGBuilder
from src.models.dag import (
    AgentRole,
    DAGPlan,
    FailureReport,
    RequestAnalysis,
    TaskNode,
    TaskStatus,
)


class PlannerAgent:
    """
    Main orchestrating Planner Agent.

    Responsibilities:
    - Analyze user requests and inspect existing codebase.
    - Dynamically decompose work into independent and dependent tasks.
    - Assign each task to the most suitable Subagent (only those needed).
    - Build and validate acyclic DAGs via DAGBuilder.
    - Replan into a new DAG version (DAG V2+) when recovery requires it,
      never introducing backward edges or cycles.
    """

    FRONTEND_KEYWORDS = {
        "ui", "frontend", "front-end", "page", "landing", "dashboard", "form",
        "component", "navbar", "card", "modal", "button", "css", "html", "react",
        "view", "layout", "chart", "widget", "responsive", "theme", "portal",
        "website", "web app", "interface", "table", "sidebar",
    }
    BACKEND_KEYWORDS = {
        "api", "backend", "back-end", "endpoint", "rest", "service", "auth",
        "authentication", "authorization", "login", "jwt", "server", "route",
        "controller", "middleware", "logic", "crud", "webhook", "microservice",
        "fastapi", "flask", "python", "calculator", "converter", "processor",
    }
    DATABASE_KEYWORDS = {
        "database", "db", "sql", "sql server", "mssql", "schema", "table",
        "tables", "migration", "migrations", "stored procedure", "query",
        "queries", "orm", "sqlalchemy", "pyodbc", "persist", "persistence",
        "relational", "inventory", "catalog", "orders", "users table", "store data",
    }
    NO_DB_PHRASES = (
        "no database",
        "without database",
        "without a database",
        "no db",
        "stateless",
        "in-memory only",
        "static page",
        "static landing",
    )
    AUTH_KEYWORDS = {
        "auth", "authentication", "authorization", "login", "signup", "register",
        "jwt", "oauth", "rbac", "role", "password", "session",
    }
    QA_EXPLICIT_SKIP_PHRASES = (
        "skip tests",
        "no tests",
        "without tests",
    )
    DOMAIN_ENTITY_CANDIDATES = [
        "user", "product", "order", "customer", "invoice", "payment", "task",
        "project", "ticket", "employee", "student", "course", "patient",
        "appointment", "book", "article", "post", "comment", "inventory",
        "item", "category", "booking", "room", "vehicle", "shipment", "sensor",
        "transaction", "account", "report", "notification", "lead", "contact",
    ]

    def analyze_request(
        self,
        user_request: str,
        workspace_path: str,
    ) -> RequestAnalysis:
        """Analyze the user's request and inspect the existing repository."""
        inspection = CodebaseInspector.inspect(workspace_path)
        lower = user_request.lower()

        no_db_explicit = any(phrase in lower for phrase in self.NO_DB_PHRASES)

        needs_frontend = self._matches_any(lower, self.FRONTEND_KEYWORDS)
        needs_backend = self._matches_any(lower, self.BACKEND_KEYWORDS)
        needs_database = (not no_db_explicit) and self._matches_any(lower, self.DATABASE_KEYWORDS)
        needs_auth = self._matches_any(lower, self.AUTH_KEYWORDS)

        if needs_auth:
            needs_backend = True

        # Full-stack triggers
        if any(p in lower for p in ("full-stack", "full stack", "fullstack", "end-to-end app", "web application")):
            needs_frontend = True
            needs_backend = True
            if not no_db_explicit:
                needs_database = True

        # Fallback if request is generic software phrasing
        if not (needs_frontend or needs_backend or needs_database):
            needs_backend = True

        # Determine if QA is needed: skip for trivial single-component requests if explicitly simple
        # or if user asked for no tests; include for multi-agent or explicit test requests.
        skip_qa = any(p in lower for p in self.QA_EXPLICIT_SKIP_PHRASES)
        explicit_qa = any(w in lower for w in ("test", "qa", "verify", "validation", "bug"))
        active_impl_count = sum([needs_frontend, needs_backend, needs_database])
        is_simple_single = (
            active_impl_count == 1
            and not explicit_qa
            and any(w in lower for w in ("simple", "only", "single", "just a", "quick"))
        )
        needs_qa = (not skip_qa) and (explicit_qa or not is_simple_single)

        entities = self._extract_entities(lower)
        project_name = self._derive_project_name(user_request, entities)
        features = self._extract_features(lower, needs_frontend, needs_backend, needs_database, needs_auth)

        domains: list[str] = []
        if needs_frontend:
            domains.append("frontend")
        if needs_backend:
            domains.append("backend")
        if needs_database:
            domains.append("database_sqlserver")
        if needs_qa:
            domains.append("qa")

        notes = [
            f"Detected domains: {', '.join(domains)}",
            f"Primary entities: {', '.join(entities)}",
        ]
        if needs_database:
            notes.append("Database technology locked to Microsoft SQL Server (SQLAlchemy + pyodbc, env-var credentials).")
        else:
            notes.append("No database layer required for this request.")
        if inspection["has_existing_code"]:
            notes.append(
                f"Existing workspace inspected: {len(inspection['files'])} files found "
                f"(stack: {', '.join(inspection['detected_stack']) or 'generic'})."
            )

        return RequestAnalysis(
            raw_request=user_request,
            project_name=project_name,
            summary=self._summarize_request(user_request),
            domains=domains,
            entities=entities,
            features=features,
            needs_frontend=needs_frontend,
            needs_backend=needs_backend,
            needs_database=needs_database,
            needs_qa=needs_qa,
            needs_auth=needs_auth,
            existing_files=inspection["files"],
            existing_stack=inspection["detected_stack"],
            architecture_notes=notes,
        )

    def create_dag(
        self,
        run_id: str,
        user_request: str,
        workspace_path: str,
        options: dict[str, Any] | None = None,
    ) -> tuple[RequestAnalysis, DAGPlan]:
        """Analyze request, dynamically decompose tasks, and build a validated DAG V1."""
        opts = options or {}
        analysis = self.analyze_request(user_request, workspace_path)
        nodes = self._decompose_tasks(analysis, opts)
        dag = DAGBuilder.build(
            run_id=run_id,
            request_summary=analysis.summary,
            nodes=nodes,
            version=1,
            requires_database=analysis.needs_database,
            architecture_notes=analysis.architecture_notes,
        )
        return analysis, dag

    def replan(
        self,
        previous_dag: DAGPlan,
        analysis: RequestAnalysis,
        failure_report: FailureReport,
    ) -> DAGPlan:
        """
        Generate a brand-new acyclic DAG version (e.g. V2) in response to a FailureReport.

        Never adds backward edges to the failed DAG. Preserves completed tasks,
        inserts a remediation task for the failed component, and reschedules
        the failed and blocked downstream tasks in a strictly forward acyclic graph.
        """
        next_version = previous_dag.version + 1
        new_nodes: list[TaskNode] = []

        completed_ids = set(failure_report.completed_task_ids)
        failed_id = failure_report.failed_task_id
        remediation_id = f"T_FIX_V{next_version}_{failed_id}"

        # 1. Preserve completed tasks as already-completed nodes (no re-work)
        for node in previous_dag.nodes:
            if node.task_id in completed_ids:
                preserved = node.model_copy(deep=True)
                preserved.status = TaskStatus.COMPLETED
                new_nodes.append(preserved)

        # 2. Add a remediation / prerequisite fix task depending on the failed task's completed deps
        failed_node = previous_dag.get_node(failed_id)
        if failed_node is None:
            raise ValueError(f"Failed task '{failed_id}' not found in DAG v{previous_dag.version}.")

        remediation_deps = [d for d in failed_node.dependencies if d in completed_ids]
        remediation_node = TaskNode(
            task_id=remediation_id,
            title=f"Remediate {failed_node.title}",
            description=(
                f"Resolve failure from DAG v{previous_dag.version} on {failed_id} "
                f"({failure_report.error_type}: {failure_report.root_cause}) "
                f"and prepare corrected specification/configuration."
            ),
            assigned_agent=failed_node.assigned_agent,
            dependencies=remediation_deps,
            status=TaskStatus.PENDING,
            input_spec={
                **{k: v for k, v in failed_node.input_spec.items() if k != "simulate_failure"},
                "remediation_for": failed_id,
                "previous_error": failure_report.error_message,
                "root_cause": failure_report.root_cause,
                "remediated": True,
                "task_kind": "remediation",
            },
            expected_output=f"Verified fix and updated inputs enabling {failed_id} to succeed.",
        )
        new_nodes.append(remediation_node)

        # 3. Re-add failed task (now depending on remediation_id) and all remaining blocked/pending tasks
        for node in previous_dag.nodes:
            if node.task_id in completed_ids:
                continue
            updated_spec = {
                k: v for k, v in node.input_spec.items() if k != "simulate_failure"
            }
            updated_spec["remediated"] = True
            updated_spec["replan_version"] = next_version

            deps = list(node.dependencies)
            if node.task_id == failed_id:
                deps = list(dict.fromkeys([*remediation_deps, remediation_id]))

            rescheduled = TaskNode(
                task_id=node.task_id,
                title=f"{node.title} (v{next_version})",
                description=node.description,
                assigned_agent=node.assigned_agent,
                dependencies=deps,
                status=TaskStatus.PENDING,
                input_spec=updated_spec,
                expected_output=node.expected_output,
                retry_count=0,
            )
            new_nodes.append(rescheduled)

        reason = (
            f"Replanned after {failed_id} failed in DAG v{previous_dag.version} "
            f"with {failure_report.error_type}: {failure_report.error_message}"
        )
        notes = list(previous_dag.architecture_notes)
        notes.append(f"DAG v{next_version}: {reason}")

        return DAGBuilder.build(
            run_id=previous_dag.run_id,
            request_summary=previous_dag.request_summary,
            nodes=new_nodes,
            version=next_version,
            requires_database=previous_dag.requires_database,
            architecture_notes=notes,
            replan_reason=reason,
        )

    def _decompose_tasks(
        self,
        analysis: RequestAnalysis,
        options: dict[str, Any],
    ) -> list[TaskNode]:
        """Dynamically generate tasks and dependencies tailored to the analyzed request."""
        nodes: list[TaskNode] = []
        base_spec = {
            "project_name": analysis.project_name,
            "entities": analysis.entities,
            "features": analysis.features,
            "raw_request": analysis.raw_request,
            "existing_files": analysis.existing_files,
            "needs_auth": analysis.needs_auth,
            "simulated_delay_sec": options.get("simulated_delay_sec", 0.03),
        }
        inject_failures: dict[str, Any] = options.get("inject_failures", {})

        db_schema_id: str | None = None
        db_procs_id: str | None = None
        be_auth_id: str | None = None
        be_api_id: str | None = None
        fe_ui_id: str | None = None
        fe_integrate_id: str | None = None

        # --- Database Worker tasks (Microsoft SQL Server) ---
        if analysis.needs_database:
            db_schema_id = "T_DB_SCHEMA"
            nodes.append(
                TaskNode(
                    task_id=db_schema_id,
                    title=f"Design SQL Server Schema ({', '.join(analysis.entities[:3])})",
                    description=(
                        f"Create Microsoft SQL Server tables, relationships, constraints, indexes, "
                        f"and SQLAlchemy + pyodbc models for {', '.join(analysis.entities)}."
                    ),
                    assigned_agent=AgentRole.DATABASE,
                    dependencies=[],
                    input_spec={
                        **base_spec,
                        "task_kind": "schema_and_models",
                        "execute_live_db": bool(options.get("execute_live_db", False)),
                        "simulate_failure": inject_failures.get(db_schema_id),
                    },
                    expected_output="T-SQL migration script (001), SQLAlchemy mssql+pyodbc ORM models, and env-var session config.",
                )
            )

            lower = analysis.raw_request.lower()
            if any(k in lower for k in ("stored procedure", "migration", "report", "analytics", "full-stack", "full stack", "crud")):
                db_procs_id = "T_DB_PROCS"
                nodes.append(
                    TaskNode(
                        task_id=db_procs_id,
                        title="Create SQL Server Stored Procedures & Seed Queries",
                        description=(
                            f"Author transactional T-SQL stored procedures and parameterized queries "
                            f"for {analysis.project_name}."
                        ),
                        assigned_agent=AgentRole.DATABASE,
                        dependencies=[db_schema_id],
                        input_spec={
                            **base_spec,
                            "task_kind": "stored_procedures",
                            "simulate_failure": inject_failures.get(db_procs_id),
                        },
                        expected_output="T-SQL stored procedures migration (002) with TRY/CATCH transactions.",
                    )
                )

        # --- Backend Worker tasks ---
        if analysis.needs_backend:
            if analysis.needs_auth:
                be_auth_id = "T_BE_AUTH"
                auth_deps = [db_schema_id] if db_schema_id else []
                nodes.append(
                    TaskNode(
                        task_id=be_auth_id,
                        title="Implement Authentication & Authorization",
                        description=(
                            f"Build secure token/session authentication, password hashing, and role guards "
                            f"for {analysis.project_name}."
                        ),
                        assigned_agent=AgentRole.BACKEND,
                        dependencies=auth_deps,
                        input_spec={
                            **base_spec,
                            "task_kind": "auth_service",
                            "simulate_failure": inject_failures.get(be_auth_id),
                        },
                        expected_output="Backend auth module with login, registration, and route protection.",
                    )
                )

            be_api_id = "T_BE_API"
            api_deps: list[str] = []
            if db_schema_id:
                api_deps.append(db_schema_id)
            if db_procs_id:
                api_deps.append(db_procs_id)
            if be_auth_id:
                api_deps.append(be_auth_id)

            nodes.append(
                TaskNode(
                    task_id=be_api_id,
                    title=f"Build Backend API ({', '.join(analysis.entities[:3])})",
                    description=(
                        f"Implement FastAPI endpoints, Pydantic schemas, and business logic for "
                        f"{', '.join(analysis.entities)}"
                        + (" backed by Microsoft SQL Server." if analysis.needs_database else " (stateless, no DB).")
                    ),
                    assigned_agent=AgentRole.BACKEND,
                    dependencies=api_deps,
                    input_spec={
                        **base_spec,
                        "task_kind": "api_endpoints",
                        "requires_database": analysis.needs_database,
                        "simulate_failure": inject_failures.get(be_api_id),
                    },
                    expected_output="FastAPI router, Pydantic request/response models, and service layer.",
                )
            )

        # --- Frontend Worker tasks ---
        if analysis.needs_frontend:
            # Independent UI layout/components can run IN PARALLEL with Database/Backend!
            fe_ui_id = "T_FE_UI"
            ui_focus = self._frontend_focus_label(analysis.raw_request)
            nodes.append(
                TaskNode(
                    task_id=fe_ui_id,
                    title=f"Build Frontend {ui_focus}",
                    description=(
                        f"Create responsive UI components, styles, and layout for "
                        f"{analysis.project_name} ({ui_focus})."
                    ),
                    assigned_agent=AgentRole.FRONTEND,
                    dependencies=[],  # Independent: runs in parallel with DB / Backend Wave 0!
                    input_spec={
                        **base_spec,
                        "task_kind": "ui_components",
                        "ui_focus": ui_focus,
                        "simulate_failure": inject_failures.get(fe_ui_id),
                    },
                    expected_output="Responsive HTML/CSS/JS UI components and views.",
                )
            )

            # If backend exists, add a dependent Frontend-Backend integration task
            if be_api_id:
                fe_integrate_id = "T_FE_INTEGRATION"
                nodes.append(
                    TaskNode(
                        task_id=fe_integrate_id,
                        title="Connect Frontend to Backend API",
                        description=(
                            f"Wire {analysis.project_name} UI views and forms to the generated "
                            f"backend API endpoints with state and error handling."
                        ),
                        assigned_agent=AgentRole.FRONTEND,
                        dependencies=[fe_ui_id, be_api_id],
                        input_spec={
                            **base_spec,
                            "task_kind": "frontend_integration",
                            "simulate_failure": inject_failures.get(fe_integrate_id),
                        },
                        expected_output="Frontend API client and interactive state bindings.",
                    )
                )

        # --- QA Worker task ---
        if analysis.needs_qa:
            # QA depends on all terminal implementation nodes
            all_ids = [n.task_id for n in nodes]
            depended_on = {dep for n in nodes for dep in n.dependencies}
            terminal_ids = [tid for tid in all_ids if tid not in depended_on]
            qa_id = "T_QA_VERIFY"
            nodes.append(
                TaskNode(
                    task_id=qa_id,
                    title="Run QA Tests & Cross-Layer Verification",
                    description=(
                        f"Generate unit & integration tests, validate syntax/schema compliance, "
                        f"and verify outputs for {analysis.project_name}."
                    ),
                    assigned_agent=AgentRole.QA,
                    dependencies=terminal_ids,
                    input_spec={
                        **base_spec,
                        "task_kind": "qa_verification",
                        "requires_database": analysis.needs_database,
                        "simulate_failure": inject_failures.get(qa_id),
                    },
                    expected_output="Generated test suite, static validation report, and QA pass/fail summary.",
                )
            )

        return nodes

    @staticmethod
    def _matches_any(text: str, keywords: set[str]) -> bool:
        for kw in keywords:
            if " " in kw:
                if kw in text:
                    return True
            else:
                if re.search(rf"\b{re.escape(kw)}s?\b", text):
                    return True
        return False

    @classmethod
    def _extract_entities(cls, lower_text: str) -> list[str]:
        found: list[str] = []
        for candidate in cls.DOMAIN_ENTITY_CANDIDATES:
            if re.search(rf"\b{re.escape(candidate)}s?\b", lower_text):
                found.append(candidate)
        if not found:
            # Extract meaningful nouns heuristically
            words = re.findall(r"\b[a-z]{4,16}\b", lower_text)
            stop = {
                "build", "create", "implement", "make", "with", "that", "this",
                "from", "into", "using", "should", "need", "needs", "system",
                "application", "simple", "only", "page", "component", "without",
                "database", "backend", "frontend", "server", "tests", "testing",
                "stateless", "responsive", "modern", "clean", "design",
            }
            for w in words:
                if w not in stop and w not in found:
                    found.append(w)
                if len(found) >= 3:
                    break
        return found[:5] or ["item"]

    @staticmethod
    def _derive_project_name(user_request: str, entities: list[str]) -> str:
        clean = re.sub(r"[^a-zA-Z0-9\s]", " ", user_request.lower())
        tokens = [t for t in clean.split() if len(t) > 2 and t not in {
            "build", "create", "implement", "make", "for", "with", "and", "the", "that", "using", "simple", "just"
        }]
        if tokens:
            return "_".join(tokens[:3])
        return f"{entities[0]}_app"

    @staticmethod
    def _summarize_request(user_request: str) -> str:
        stripped = " ".join(user_request.strip().split())
        return stripped if len(stripped) <= 180 else stripped[:177] + "..."

    @staticmethod
    def _extract_features(
        lower: str,
        needs_fe: bool,
        needs_be: bool,
        needs_db: bool,
        needs_auth: bool,
    ) -> list[str]:
        features: list[str] = []
        if needs_fe:
            if "dashboard" in lower:
                features.append("interactive_dashboard")
            elif "landing" in lower:
                features.append("landing_page")
            elif "form" in lower:
                features.append("form_workflow")
            else:
                features.append("ui_components")
        if needs_be:
            features.append("rest_api")
        if needs_auth:
            features.append("authentication")
        if needs_db:
            features.append("mssql_persistence")
        if "search" in lower or "filter" in lower:
            features.append("search_and_filter")
        if "chart" in lower or "analytics" in lower or "report" in lower:
            features.append("analytics_reporting")
        return features

    @staticmethod
    def _frontend_focus_label(raw_request: str) -> str:
        lower = raw_request.lower()
        if "dashboard" in lower:
            return "Dashboard UI"
        if "landing" in lower:
            return "Landing Page"
        if "form" in lower:
            return "Form & Validation UI"
        if "card" in lower or "widget" in lower or "component" in lower:
            return "UI Component"
        return "Web Interface"
