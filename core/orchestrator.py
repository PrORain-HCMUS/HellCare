"""
core/orchestrator.py — LangGraph-style pipeline orchestrator.
Since we avoid heavy dependencies, this implements the same
directed-graph pattern manually with async node functions.
"""
from __future__ import annotations
import asyncio
from typing import Callable, Awaitable
from core.state import ChatState
from config import cfg


# Node type
NodeFn = Callable[[ChatState], Awaitable[ChatState]]


class HealthBotGraph:
    """
    Minimal async directed graph that mimics LangGraph's API.
    Nodes are async functions: async def node(state) -> state
    Edges are either direct or conditional (router function).
    """

    def __init__(self):
        self._nodes: dict[str, NodeFn] = {}
        self._edges: dict[str, str] = {}                    # direct edges
        self._conditional_edges: dict[str, tuple] = {}     # node -> (router_fn, {key: next_node})
        self._entry: str = ""
        self._end_marker = "__end__"

    def add_node(self, name: str, fn: NodeFn):
        self._nodes[name] = fn

    def set_entry(self, name: str):
        self._entry = name

    def add_edge(self, from_node: str, to_node: str):
        self._edges[from_node] = to_node

    def add_conditional_edges(
        self,
        from_node: str,
        router: Callable[[ChatState], str],
        mapping: dict[str, str],
    ):
        self._conditional_edges[from_node] = (router, mapping)

    async def run(self, state: ChatState) -> ChatState:
        current = self._entry
        visited = []

        while current and current != self._end_marker:
            if current not in self._nodes:
                state.log(f"ERROR: node '{current}' not found in graph")
                break

            visited.append(current)
            if len(visited) > 20:   # Cycle guard
                state.log("ERROR: graph cycle detected — stopping")
                break

            # Execute node
            fn = self._nodes[current]
            try:
                state = await fn(state)
            except Exception as e:
                state.log(f"Node '{current}' raised exception: {e}")
                import traceback
                state.log(traceback.format_exc()[:300])

            # Short-circuit: if input guard blocked, skip to end
            if not state.input_guard_passed and current == "input_guard":
                break

            # Determine next node
            if current in self._conditional_edges:
                router_fn, mapping = self._conditional_edges[current]
                key = router_fn(state)
                current = mapping.get(key, self._end_marker)
            elif current in self._edges:
                current = self._edges[current]
            else:
                break   # No outgoing edge — done

        return state


# ══════════════════════════════════════════════════════════
# ROUTER FUNCTIONS
# ══════════════════════════════════════════════════════════

def route_by_category(state: ChatState) -> str:
    """Route after classifier based on category."""
    return state.category   # emergency | self_harm | normal_symptom | irrelevant


def route_after_triage(state: ChatState) -> str:
    """Route after triage — escalate to emergency if needed."""
    if state.urgency == "CRITICAL":
        return "emergency"
    return "search"


# ══════════════════════════════════════════════════════════
# GRAPH BUILDER
# ══════════════════════════════════════════════════════════

def build_graph() -> HealthBotGraph:
    from agents.nodes import (
        classifier_node, triage_node, medication_check_node,
        rag_node, crisis_node, emergency_node, out_of_scope_node,
        memory_load_node, memory_save_node,
    )
    from guardrails.guards import input_guardrail_node, output_guardrail_node

    g = HealthBotGraph()

    # Register all nodes
    g.add_node("input_guard",       input_guardrail_node)
    g.add_node("classifier",        classifier_node)
    g.add_node("memory_load",       memory_load_node)
    g.add_node("triage",            triage_node)
    g.add_node("medication_check",  medication_check_node)
    g.add_node("search",            rag_node)
    g.add_node("crisis",            crisis_node)
    g.add_node("emergency",         emergency_node)
    g.add_node("out_of_scope",      out_of_scope_node)
    g.add_node("output_guard",      output_guardrail_node)
    g.add_node("memory_save",       memory_save_node)

    # Entry point
    g.set_entry("input_guard")

    # input_guard → classifier
    g.add_edge("input_guard", "classifier")

    # classifier → (conditional) → one of four paths
    g.add_conditional_edges(
        "classifier",
        route_by_category,
        {
            "emergency":      "emergency",
            "self_harm":      "crisis",
            "normal_symptom": "memory_load",
            "irrelevant":     "out_of_scope",
        }
    )

    # normal_symptom path: memory → triage → (conditional) → medication → search
    g.add_edge("memory_load",      "triage")
    g.add_conditional_edges(
        "triage",
        route_after_triage,
        {
            "emergency": "emergency",
            "search":    "medication_check",
        }
    )
    g.add_edge("medication_check", "search")

    # All response paths → output_guard → memory_save
    for response_node in ("search", "crisis", "emergency", "out_of_scope"):
        g.add_edge(response_node, "output_guard")

    g.add_edge("output_guard", "memory_save")

    return g


# Singleton graph instance
_graph: HealthBotGraph | None = None

def get_graph() -> HealthBotGraph:
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


async def process_message(
    user_input: str,
    session_history: list[dict] | None = None,
    session_id: str = "default",
) -> ChatState:
    """Main entry point — process one user message through the full pipeline."""
    import uuid
    state = ChatState(
        user_input=user_input.strip(),
        session_id=session_id,
        session_history=session_history or [],
    )
    graph = get_graph()
    state = await graph.run(state)
    return state
