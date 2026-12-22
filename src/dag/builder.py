"""Dynamic DAG Builder backed by NetworkX for construction, validation, and topological scheduling."""

from __future__ import annotations

import uuid
import networkx as nx
from src.dag.validator import DAGValidator
from src.models.dag import DAGEdge, DAGPlan, TaskNode, TaskStatus


class DAGBuilder:
    """Builds validated, strictly acyclic, versioned DAGPlan instances using NetworkX."""

    @staticmethod
    def build(
        run_id: str,
        request_summary: str,
        nodes: list[TaskNode],
        version: int = 1,
        requires_database: bool = False,
        architecture_notes: list[str] | None = None,
        replan_reason: str | None = None,
        extra_edges: list[DAGEdge] | None = None,
    ) -> DAGPlan:
        """
        Construct and strictly validate a DAGPlan from TaskNodes via NetworkX.

        Deduplicates dependencies, derives directed edges, verifies acyclicity,
        and computes lexicographical topological order and parallel execution generations.
        """
        cleaned_nodes: list[TaskNode] = []
        edge_set: set[tuple[str, str]] = set()
        edges: list[DAGEdge] = []

        for node in nodes:
            unique_deps = list(dict.fromkeys(node.dependencies))
            cleaned = node.model_copy(
                update={
                    "dependencies": unique_deps,
                    "status": node.status if node.status == TaskStatus.COMPLETED else TaskStatus.PENDING,
                }
            )
            cleaned_nodes.append(cleaned)
            for dep in unique_deps:
                pair = (dep, cleaned.task_id)
                if pair not in edge_set:
                    edge_set.add(pair)
                    edges.append(DAGEdge(source=dep, target=cleaned.task_id))

        if extra_edges:
            for e in extra_edges:
                pair = (e.source, e.target)
                if pair not in edge_set:
                    edge_set.add(pair)
                    edges.append(e)

        topo_order, execution_levels = DAGValidator.validate(cleaned_nodes, edges)

        return DAGPlan(
            dag_id=f"dag-{run_id}-v{version}-{uuid.uuid4().hex[:6]}",
            run_id=run_id,
            version=version,
            request_summary=request_summary,
            architecture_notes=architecture_notes or [],
            requires_database=requires_database,
            nodes=cleaned_nodes,
            edges=edges,
            topological_order=topo_order,
            execution_levels=execution_levels,
            replan_reason=replan_reason,
        )

    @staticmethod
    def to_networkx(dag: DAGPlan) -> nx.DiGraph:
        """Convert a validated DAGPlan into a NetworkX DiGraph with task metadata."""
        return DAGValidator.build_graph(dag.nodes, dag.edges)
