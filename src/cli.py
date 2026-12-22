"""CLI entry point for running the Dynamic DAG Coding Agent from the terminal."""

from __future__ import annotations

import argparse
import asyncio
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.dag.visualizer import DAGVisualizer
from src.engine.orchestrator import DAGOrchestrator
from src.models.dag import DAGPlan
from src.models.state import ExecutionState


console = Console()


def _display_dag_before_execution(dag: DAGPlan, _state: ExecutionState) -> None:
    ascii_dag = DAGVisualizer.to_ascii(dag)
    console.print(
        Panel(
            ascii_dag,
            title=f"Generated DAG v{dag.version} (Displayed Before Execution)",
            border_style="cyan",
        )
    )


async def _run_cli(request: str, workspace: str | None, fail_task: str | None) -> None:
    orchestrator = DAGOrchestrator()
    options = {"pre_execution_pause_sec": 0.05, "simulated_delay_sec": 0.05}
    if fail_task:
        options["inject_failures"] = {
            fail_task: {
                "error_type": "SpecificationMismatchError",
                "message": f"Injected failure on {fail_task} for recovery demo",
                "recoverable": True,
            }
        }

    state = await orchestrator.run(
        user_request=request,
        workspace_path=workspace,
        options=options,
        on_dag_ready=_display_dag_before_execution,
    )

    assert state.summary is not None
    table = Table(title=f"Execution Summary ({state.summary.status})")
    table.add_column("Metric", style="bold cyan")
    table.add_column("Value")
    table.add_row("Run ID", state.summary.run_id)
    table.add_row("Final DAG Version", f"v{state.summary.final_dag_version} (total: {state.summary.total_dag_versions})")
    table.add_row("Subagents Used", ", ".join(state.summary.agents_used))
    table.add_row("Tasks Completed", f"{state.summary.tasks_completed}/{state.summary.total_tasks}")
    table.add_row("Recovery Attempts", str(state.summary.recovery_attempts))
    table.add_row("Files Integrated", str(len(state.summary.files_generated)))
    table.add_row("QA Passed", str(state.summary.qa_passed))
    table.add_row("Duration", f"{state.summary.duration_ms} ms")
    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(description="Dynamic DAG-Based Multi-Agent Coding System CLI")
    parser.add_argument("request", help="Software development request to plan and execute")
    parser.add_argument("--workspace", default=None, help="Target workspace directory")
    parser.add_argument("--fail-task", default=None, help="Optional task ID to fail on V1 to test Recovery -> DAG V2")
    args = parser.parse_args()
    asyncio.run(_run_cli(args.request, args.workspace, args.fail_task))


if __name__ == "__main__":
    main()
