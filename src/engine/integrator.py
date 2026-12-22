"""Integration / Merge Component (plain deterministic component, NOT a subagent)."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from src.models.dag import (
    AgentRole,
    DAGPlan,
    GeneratedFile,
    MergeConflict,
    MergeReport,
    TaskStatus,
)


class IntegrationComponent:
    """
    Non-agent Integration & Merge component.

    Responsibilities:
    - Collect GeneratedFile outputs from all completed workers.
    - Detect and safely resolve file path conflicts.
    - Preserve existing working code in the target workspace.
    - Verify cross-layer compatibility between generated components.
    """

    def integrate(self, dag: DAGPlan, workspace_path: str | Path) -> MergeReport:
        root = Path(workspace_path).resolve()
        root.mkdir(parents=True, exist_ok=True)

        # Group generated files by normalized relative path
        file_buckets: dict[str, list[tuple[str, GeneratedFile]]] = {}
        backend_endpoints: list[str] = []
        frontend_wired_endpoints: list[str] = []
        db_tables: list[str] = []

        for node in dag.nodes:
            if node.status != TaskStatus.COMPLETED or node.execution_result is None:
                continue
            res = node.execution_result
            if res.agent == AgentRole.BACKEND:
                backend_endpoints.extend(res.artifacts.get("endpoints", []))
            elif res.agent == AgentRole.FRONTEND:
                frontend_wired_endpoints.extend(res.artifacts.get("wired_endpoints", []))
            elif res.agent == AgentRole.DATABASE:
                db_tables.extend(res.artifacts.get("tables", []))

            for gfile in res.files:
                norm_path = Path(gfile.path).as_posix().lstrip("/")
                file_buckets.setdefault(norm_path, []).append((node.task_id, gfile))

        files_written: list[str] = []
        files_preserved: list[str] = []
        conflicts: list[MergeConflict] = []

        for rel_path, entries in file_buckets.items():
            # Prevent path traversal outside workspace
            target = (root / rel_path).resolve()
            if root.resolve() not in target.parents and target != root.resolve():
                conflicts.append(
                    MergeConflict(
                        path=rel_path,
                        sources=[tid for tid, _ in entries],
                        resolution="Rejected unsafe path outside workspace",
                    )
                )
                continue

            target.parent.mkdir(parents=True, exist_ok=True)

            # Case 1: Multiple workers emitted the same file path
            if len(entries) > 1:
                primary_tid, primary_file = entries[-1]
                sources = [tid for tid, _ in entries]
                if primary_file.language in {"python", "sql", "css", "javascript"}:
                    merged_content = "\n\n".join(
                        f"# --- Merged from {tid} ---\n{gf.content}"
                        if primary_file.language == "python"
                        else f"/* --- Merged from {tid} --- */\n{gf.content}"
                        for tid, gf in entries
                    )
                    target.write_text(merged_content, encoding="utf-8")
                    files_written.append(rel_path)
                    conflicts.append(
                        MergeConflict(
                            path=rel_path,
                            sources=sources,
                            resolution="Safely merged multi-worker sections in topological order",
                        )
                    )
                else:
                    target.write_text(primary_file.content, encoding="utf-8")
                    files_written.append(rel_path)
                    conflicts.append(
                        MergeConflict(
                            path=rel_path,
                            sources=sources,
                            resolution=f"Selected latest topological output from {primary_tid}",
                        )
                    )
                continue

            # Case 2: Single worker emitted this file
            tid, gfile = entries[0]
            if target.exists():
                existing_content = target.read_text(encoding="utf-8", errors="ignore")
                if gfile.merge_strategy == "preserve_existing":
                    files_preserved.append(rel_path)
                    conflicts.append(
                        MergeConflict(
                            path=rel_path,
                            sources=["existing_workspace", tid],
                            resolution="Preserved existing working file",
                            preserved_existing=True,
                        )
                    )
                    continue
                if existing_content.strip() and existing_content != gfile.content:
                    # Preserve a backup of existing working code before updating
                    backup_path = target.with_suffix(target.suffix + ".bak")
                    if not backup_path.exists():
                        backup_path.write_text(existing_content, encoding="utf-8")
                    files_preserved.append(backup_path.relative_to(root).as_posix())
                    conflicts.append(
                        MergeConflict(
                            path=rel_path,
                            sources=["existing_workspace", tid],
                            resolution=f"Updated file and preserved existing copy at {backup_path.name}",
                            preserved_existing=True,
                        )
                    )

            target.write_text(gfile.content, encoding="utf-8")
            files_written.append(rel_path)

        # Compatibility verification across integrated artifacts
        compatibility_checks = self._verify_compatibility(
            root=root,
            files_written=files_written,
            backend_endpoints=backend_endpoints,
            frontend_wired_endpoints=frontend_wired_endpoints,
            requires_database=dag.requires_database,
            db_tables=db_tables,
        )
        compatible = all(c["passed"] for c in compatibility_checks)

        return MergeReport(
            workspace_path=str(root),
            files_written=sorted(files_written),
            files_preserved=sorted(files_preserved),
            conflicts=conflicts,
            compatibility_checks=compatibility_checks,
            compatible=compatible,
            summary=(
                f"Integrated {len(files_written)} file(s) into {root} "
                f"with {len(conflicts)} conflict(s) handled; compatibility={'PASS' if compatible else 'WARN'}."
            ),
        )

    @staticmethod
    def _verify_compatibility(
        root: Path,
        files_written: list[str],
        backend_endpoints: list[str],
        frontend_wired_endpoints: list[str],
        requires_database: bool,
        db_tables: list[str],
    ) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []

        # 1. Verify all written Python files parse cleanly
        py_files = [f for f in files_written if f.endswith(".py")]
        py_ok = True
        py_err = ""
        for rel in py_files:
            try:
                ast.parse((root / rel).read_text(encoding="utf-8"))
            except SyntaxError as exc:
                py_ok = False
                py_err = f"{rel}: {exc}"
                break
        checks.append(
            {
                "check": "integrated_python_syntax",
                "passed": py_ok,
                "details": py_err or f"All {len(py_files)} integrated Python files parse cleanly.",
            }
        )

        # 2. Verify Frontend <-> Backend endpoint contract when both exist
        if frontend_wired_endpoints and backend_endpoints:
            matched = all(ep in backend_endpoints for ep in frontend_wired_endpoints)
            checks.append(
                {
                    "check": "frontend_backend_contract",
                    "passed": matched,
                    "details": (
                        f"Matched {len(frontend_wired_endpoints)} frontend endpoint(s) against backend routes."
                        if matched
                        else "Frontend references endpoints not present in backend router."
                    ),
                }
            )

        # 3. Verify SQL Server artifacts exist when DB is required
        if requires_database:
            sql_files = [f for f in files_written if f.endswith(".sql")]
            ok = len(sql_files) > 0 and len(db_tables) > 0
            checks.append(
                {
                    "check": "mssql_schema_integration",
                    "passed": ok,
                    "details": (
                        f"Integrated {len(sql_files)} SQL Server migration(s) covering {len(db_tables)} table(s)."
                        if ok
                        else "Database changes required but no SQL Server migration files were integrated."
                    ),
                }
            )

        return checks
