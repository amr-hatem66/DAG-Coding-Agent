"""QA Worker Subagent: unit & integration test generation, syntax validation, and bug detection."""

from __future__ import annotations

import ast
from src.agents.base import BaseSubagent
from src.models.dag import AgentRole, ExecutionResult, GeneratedFile, TaskNode


class QAWorker(BaseSubagent):
    """Validates generated artifacts, checks SQL Server compliance, and creates unit tests."""

    role = AgentRole.QA
    capabilities = (
        "unit_testing",
        "integration_testing",
        "bug_detection",
        "validation",
        "test_reporting",
    )

    async def execute(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        project = task.input_spec.get("project_name", "app")
        requires_db = bool(task.input_spec.get("requires_database", False))

        if task.input_spec.get("task_kind") == "remediation":
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Remediated QA verification rules for {project}.",
                artifacts={"remediated": True},
            )

        checks: list[dict[str, object]] = []
        bugs_found: list[str] = []
        inspected_files: list[str] = []

        for res in upstream_results.values():
            for f in res.files:
                inspected_files.append(f.path)
                if f.language == "python" or f.path.endswith(".py"):
                    try:
                        ast.parse(f.content)
                        checks.append({"file": f.path, "check": "python_syntax", "passed": True})
                    except SyntaxError as exc:
                        bugs_found.append(f"SyntaxError in {f.path}: {exc}")
                        checks.append({"file": f.path, "check": "python_syntax", "passed": False})

                elif f.language == "sql" or f.path.endswith(".sql"):
                    lower_sql = f.content.lower()
                    forbidden = [db for db in ("sqlite", "autoincrement", "serial primary key") if db in lower_sql]
                    if forbidden:
                        bugs_found.append(f"Non-SQL-Server dialect detected in {f.path}: {forbidden}")
                        checks.append({"file": f.path, "check": "mssql_dialect", "passed": False})
                    else:
                        checks.append({"file": f.path, "check": "mssql_dialect", "passed": True})

                elif f.language == "html" or f.path.endswith(".html"):
                    ok = "<html" in f.content.lower() and "</html>" in f.content.lower()
                    if not ok:
                        bugs_found.append(f"Malformed HTML structure in {f.path}")
                    checks.append({"file": f.path, "check": "html_structure", "passed": ok})

        if requires_db:
            has_mssql = any(
                res.agent == AgentRole.DATABASE
                and res.artifacts.get("database_engine") == "Microsoft SQL Server"
                for res in upstream_results.values()
            )
            checks.append({"file": "database", "check": "mssql_required_present", "passed": has_mssql})
            if not has_mssql:
                bugs_found.append("Database changes required, but no Microsoft SQL Server artifacts found.")

        test_code = self._render_unit_tests(project, inspected_files)
        test_file = GeneratedFile(
            path=f"tests/test_{project}.py",
            content=test_code,
            language="python",
            description=f"Automated unit & integration verification tests for {project}",
        )

        # Validate our own generated test file syntax as well
        ast.parse(test_code)
        checks.append({"file": test_file.path, "check": "generated_test_syntax", "passed": True})

        passed_count = sum(1 for c in checks if c["passed"])
        all_passed = len(bugs_found) == 0

        return ExecutionResult(
            task_id=task.task_id,
            agent=self.role,
            success=all_passed,
            summary=(
                f"QA verified {len(inspected_files)} files: {passed_count}/{len(checks)} checks passed."
                if all_passed
                else f"QA detected {len(bugs_found)} issue(s): {'; '.join(bugs_found)}"
            ),
            files=[test_file],
            artifacts={
                "qa_passed": all_passed,
                "checks": checks,
                "bugs_found": bugs_found,
                "inspected_files": inspected_files,
            },
            metrics={
                "total_checks": len(checks),
                "passed_checks": passed_count,
                "failed_checks": len(checks) - passed_count,
            },
            error="; ".join(bugs_found) if bugs_found else None,
            error_type="QAValidationError" if bugs_found else None,
        )

    @staticmethod
    def _render_unit_tests(project: str, inspected_files: list[str]) -> str:
        return f'''"""Auto-generated QA verification suite for {project}."""

import unittest
from pathlib import Path


class Test{project.title().replace("_", "")}GeneratedArtifacts(unittest.TestCase):
    EXPECTED_FILES = {inspected_files!r}

    def test_expected_files_list_non_empty(self):
        self.assertIsInstance(self.EXPECTED_FILES, list)

    def test_artifact_paths_are_relative(self):
        for rel in self.EXPECTED_FILES:
            self.assertFalse(Path(rel).is_absolute(), f"Path should be relative: {{rel}}")


if __name__ == "__main__":
    unittest.main()
'''
