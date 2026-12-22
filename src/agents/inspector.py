"""Workspace and codebase inspector used by the Planner Agent before DAG generation."""

from __future__ import annotations

from pathlib import Path
from typing import Any


IGNORED_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".pytest_cache",
    "dist",
    "build",
}


class CodebaseInspector:
    """Inspects an existing workspace to discover files, frameworks, and reusable modules."""

    @classmethod
    def inspect(cls, workspace_path: str | Path) -> dict[str, Any]:
        root = Path(workspace_path)
        if not root.exists():
            return {
                "exists": False,
                "workspace_path": str(root),
                "files": [],
                "detected_stack": [],
                "has_existing_code": False,
                "reusable_modules": [],
            }

        files: list[str] = []
        stack: set[str] = set()
        reusable: list[str] = []

        for path in sorted(root.rglob("*")):
            if any(part in IGNORED_DIRS for part in path.parts):
                continue
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            files.append(rel)

            suffix = path.suffix.lower()
            if suffix == ".py":
                stack.add("Python")
                reusable.append(rel)
            elif suffix in {".ts", ".tsx"}:
                stack.add("TypeScript")
            elif suffix in {".js", ".jsx"}:
                stack.add("JavaScript")
            elif suffix == ".html":
                stack.add("HTML/CSS")
            elif suffix == ".sql":
                stack.add("SQL Server (T-SQL)")
                reusable.append(rel)

            if path.name == "requirements.txt":
                content = path.read_text(encoding="utf-8", errors="ignore").lower()
                if "fastapi" in content:
                    stack.add("FastAPI")
                if "sqlalchemy" in content:
                    stack.add("SQLAlchemy")
                if "pyodbc" in content:
                    stack.add("pyodbc")
            elif path.name == "package.json":
                stack.add("Node.js")

        return {
            "exists": True,
            "workspace_path": str(root),
            "files": files[:200],
            "detected_stack": sorted(stack),
            "has_existing_code": len(files) > 0,
            "reusable_modules": reusable[:50],
        }
