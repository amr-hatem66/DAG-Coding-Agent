"""Strict Directed Acyclic Graph (DAG) validator powered by NetworkX."""

from __future__ import annotations

import networkx as nx
from src.models.dag import DAGEdge, TaskNode


class DAGValidationError(ValueError):
    """Raised when a proposed task graph violates DAG invariants."""

    def __init__(self, message: str, cycle_path: list[str] | None = None) -> None:
        super().__init__(message)
        self.cycle_path = cycle_path or []


class DAGValidator:
    """Validates task nodes and edges using NetworkX DiGraph to guarantee an acyclic DAG."""

    @classmethod
    def build_graph(
        cls,
        nodes: list[TaskNode],
        edges: list[DAGEdge] | None = None,
    ) -> nx.DiGraph:
        """
        Build a NetworkX DiGraph from TaskNodes and DAGEdges while validating
        node uniqueness, dependency existence, and absence of self-loops.
        """
        if not nodes:
            raise DAGValidationError("DAG must contain at least one task node.")

        graph = nx.DiGraph()
        node_map: dict[str, TaskNode] = {}
        for node in nodes:
            if node.task_id in node_map:
                raise DAGValidationError(f"Duplicate task_id detected: '{node.task_id}'.")
            node_map[node.task_id] = node
            graph.add_node(
                node.task_id,
                title=node.title,
                assigned_agent=node.assigned_agent.value,
                status=node.status.value,
            )

        def register_edge(src: str, dst: str) -> None:
            if src == dst:
                raise DAGValidationError(
                    f"Self-dependency detected on task '{src}'.",
                    cycle_path=[src, src],
                )
            if src not in node_map:
                raise DAGValidationError(
                    f"Task '{dst}' depends on unknown task '{src}'."
                )
            if dst not in node_map:
                raise DAGValidationError(
                    f"Edge references unknown target task '{dst}'."
                )
            graph.add_edge(src, dst)

        for node in nodes:
            for dep in node.dependencies:
                register_edge(dep, node.task_id)

        if edges:
            for edge in edges:
                register_edge(edge.source, edge.target)

        return graph

    @classmethod
    def validate(
        cls,
        nodes: list[TaskNode],
        edges: list[DAGEdge] | None = None,
    ) -> tuple[list[str], list[list[str]]]:
        """
        Validate a DAG with NetworkX and return (topological_order, execution_levels).

        Raises DAGValidationError if the graph is empty, malformed, or contains a cycle.
        """
        graph = cls.build_graph(nodes, edges)

        if not nx.is_directed_acyclic_graph(graph):
            cycle = cls._extract_cycle_path(graph)
            cycle_str = " -> ".join(cycle) if cycle else "unknown cycle"
            raise DAGValidationError(
                f"Circular dependency detected in DAG: {cycle_str}",
                cycle_path=cycle,
            )

        topo_order = list(nx.lexicographical_topological_sort(graph))
        levels = [sorted(generation) for generation in nx.topological_generations(graph)]
        return topo_order, levels

    @staticmethod
    def _extract_cycle_path(graph: nx.DiGraph) -> list[str]:
        """Extract a concrete directed cycle path using NetworkX."""
        try:
            cycle_edges = nx.find_cycle(graph, orientation="original")
        except nx.NetworkXNoCycle:
            return []
        if not cycle_edges:
            return []
        path = [cycle_edges[0][0]]
        for _, dst, _ in cycle_edges:
            path.append(dst)
        return path
