"""
core/state.py — ChatState: the single object flowing through the graph.
"""
from __future__ import annotations
from typing import Any, Optional
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ChatState:
    # ── Input ──────────────────────────────────────────────────────────
    user_input: str = ""
    session_id: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    # ── Classification ─────────────────────────────────────────────────
    category: str = ""                # emergency | self_harm | normal_symptom | irrelevant
    confidence: float = 0.0
    extracted_signals: list[str] = field(default_factory=list)
    classifier_reasoning: str = ""

    # ── Triage ─────────────────────────────────────────────────────────
    urgency: str = ""                 # CRITICAL | URGENT | SOON | ROUTINE | SELF_CARE
    triage_action: str = ""
    red_flags: list[str] = field(default_factory=list)

    # ── Medication ─────────────────────────────────────────────────────
    interaction_severity: str = ""
    drug_summary: str = ""
    alternatives: list[str] = field(default_factory=list)

    # ── Search / RAG ───────────────────────────────────────────────────
    search_query: str = ""
    search_results: list[dict] = field(default_factory=list)
    retrieved_context: str = ""

    # ── Memory ─────────────────────────────────────────────────────────
    session_history: list[dict] = field(default_factory=list)   # [{role, content}]
    prior_context: str = ""           # Summarised prior turns

    # ── Output ─────────────────────────────────────────────────────────
    final_response: str = ""
    response_type: str = ""           # rag | crisis | emergency | oor | medication | triage

    # ── Guard results ──────────────────────────────────────────────────
    input_guard_passed: bool = True
    input_guard_reasoning: str = ""
    output_guard_passed: bool = True
    output_guard_reasoning: str = ""
    output_issues: list[str] = field(default_factory=list)
    hallucination_risk: str = ""           # LOW | MEDIUM | HIGH
    suggested_fix: str = ""

    # ── Citations & References ─────────────────────────────────────────
    citations: list[dict] = field(default_factory=list)  # [{"text": "...", "source": "...", "link": "...", "index": 1}]
    
    # ── Evaluation Metrics ─────────────────────────────────────────────
    eval_metrics: dict = field(default_factory=dict)  # {"relevance": 0.9, "accuracy": 0.85, "safety": 1.0, "completeness": 0.8}
    overall_quality_score: float = 0.0

    # ── Debug ──────────────────────────────────────────────────────────
    debug_log: list[str] = field(default_factory=list)
    node_trace: list[str] = field(default_factory=list)

    def log(self, msg: str):
        self.debug_log.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")

    def trace(self, node: str):
        self.node_trace.append(node)

    def add_to_history(self, role: str, content: str):
        self.session_history.append({"role": role, "content": content})

    def to_dict(self) -> dict:
        return {
            "user_input": self.user_input,
            "category": self.category,
            "urgency": self.urgency,
            "response_type": self.response_type,
            "final_response": self.final_response,
            "confidence": self.confidence,
            "signals": self.extracted_signals,
            "node_trace": self.node_trace,
            "debug_log": self.debug_log,
            "citations": self.citations,
            "eval_metrics": self.eval_metrics,
            "overall_quality_score": self.overall_quality_score,
            "guardrails": {
                "input_passed": self.input_guard_passed,
                "input_reasoning": self.input_guard_reasoning,
                "output_passed": self.output_guard_passed,
                "output_reasoning": self.output_guard_reasoning,
                "hallucination_risk": self.hallucination_risk,
            },
        }
