"""DAG visualization helpers: Mermaid, ASCII table/graph, and UI SVG layout JSON."""

from __future__ import annotations

from typing import Any
from src.models.dag import DAGPlan, TaskStatus


class DAGVisualizer:
    """Produces human-readable and UI-ready visualizations of a DAGPlan."""

    AGENT_COLORS: dict[str, str] = {
        "FrontendWorker": "#38bdf8",
        "BackendWorker": "#a78bfa",
        "DatabaseWorker": "#fbbf24",
        "QAWorker": "#34d399",
    }

    @classmethod
    def to_mermaid(cls, dag: DAGPlan) -> str:
        """Render the DAG as a Mermaid flowchart string."""
        lines = ["flowchart LR"]
        for node in dag.nodes:
            safe_title = node.title.replace('"', "'")
            label = f"{node.task_id}: {safe_title}<br/>[{node.assigned_agent.value} | {node.status.value}]"
            lines.append(f'    {node.task_id}["{label}"]')
        for edge in dag.edges:
            lines.append(f"    {edge.source} --> {edge.target}")
        return "\n".join(lines)

    @classmethod
    def to_ui_layout(cls, dag: DAGPlan) -> dict[str, Any]:
        """Compute deterministic layered (x, y) coordinates for SVG rendering."""
        node_width = 230
        node_height = 92
        col_gap = 90
        row_gap = 36
        pad_x = 40
        pad_y = 40

        max_rows = max((len(level) for level in dag.execution_levels), default=1)
        canvas_height = max(280, pad_y * 2 + max_rows * node_height + (max_rows - 1) * row_gap)
        canvas_width = max(
            640,
            pad_x * 2
            + len(dag.execution_levels) * node_width
            + max(0, len(dag.execution_levels) - 1) * col_gap,
        )

        positioned_nodes: list[dict[str, Any]] = []
        positions: dict[str, dict[str, float]] = {}

        for col_idx, level in enumerate(dag.execution_levels):
            level_height = len(level) * node_height + max(0, len(level) - 1) * row_gap
            start_y = (canvas_height - level_height) / 2
            x = pad_x + col_idx * (node_width + col_gap)
            for row_idx, task_id in enumerate(level):
                node = dag.get_node(task_id)
                if node is None:
                    continue
                y = start_y + row_idx * (node_height + row_gap)
                positions[task_id] = {
                    "x": x,
                    "y": y,
                    "cx": x + node_width / 2,
                    "cy": y + node_height / 2,
                    "right_x": x + node_width,
                    "left_x": x,
                }
                positioned_nodes.append(
                    {
                        "task_id": node.task_id,
                        "title": node.title,
                        "description": node.description,
                        "assigned_agent": node.assigned_agent.value,
                        "agent_color": cls.AGENT_COLORS.get(node.assigned_agent.value, "#94a3b8"),
                        "status": node.status.value,
                        "dependencies": node.dependencies,
                        "expected_output": node.expected_output,
                        "duration_ms": node.duration_ms,
                        "retry_count": node.retry_count,
                        "error_message": node.error_message,
                        "layer": col_idx,
                        "row": row_idx,
                        "x": x,
                        "y": y,
                        "width": node_width,
                        "height": node_height,
                    }
                )

        positioned_edges: list[dict[str, Any]] = []
        for edge in dag.edges:
            src_pos = positions.get(edge.source)
            dst_pos = positions.get(edge.target)
            if src_pos and dst_pos:
                positioned_edges.append(
                    {
                        "source": edge.source,
                        "target": edge.target,
                        "x1": src_pos["right_x"],
                        "y1": src_pos["cy"],
                        "x2": dst_pos["left_x"],
                        "y2": dst_pos["cy"],
                    }
                )

        return {
            "dag_id": dag.dag_id,
            "version": dag.version,
            "replan_reason": dag.replan_reason,
            "requires_database": dag.requires_database,
            "width": canvas_width,
            "height": canvas_height,
            "levels": dag.execution_levels,
            "nodes": positioned_nodes,
            "edges": positioned_edges,
            "mermaid": cls.to_mermaid(dag),
        }

    @classmethod
    def to_ascii(cls, dag: DAGPlan) -> str:
        """Render a clean ASCII representation for CLI display before execution."""
        lines = [
            f"=== DAG v{dag.version} ({dag.dag_id}) ===",
            f"Summary : {dag.request_summary}",
            f"Database: {'Microsoft SQL Server (Required)' if dag.requires_database else 'Not Required'}",
            f"Levels  : {len(dag.execution_levels)} | Tasks: {len(dag.nodes)} | Edges: {len(dag.edges)}",
        ]
        if dag.replan_reason:
            lines.append(f"Replan  : {dag.replan_reason}")
        lines.append("")
        for idx, level in enumerate(dag.execution_levels):
            parallel_tag = " [PARALLEL]" if len(level) > 1 else ""
            lines.append(f"Level {idx}{parallel_tag}:")
            for tid in level:
                node = dag.get_node(tid)
                if not node:
                    continue
                deps = ", ".join(node.dependencies) if node.dependencies else "None"
                status_icon = {
                    TaskStatus.PENDING: "[ ]",
                    TaskStatus.READY: "[R]",
                    TaskStatus.RUNNING: "[~]",
                    TaskStatus.COMPLETED: "[✓]",
                    TaskStatus.FAILED: "[✗]",
                    TaskStatus.BLOCKED: "[!]",
                }.get(node.status, "[ ]")
                lines.append(
                    f"  {status_icon} {node.task_id} ({node.assigned_agent.value}) - {node.title} | deps: {deps}"
                )
        return "\n".join(lines)
