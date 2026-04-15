"""
agents/ — All LangGraph agent nodes.
Each node receives ChatState, mutates it, returns it.
"""
from __future__ import annotations
import re
from core.state import ChatState
from core.llm_client import call_llm
from prompts.templates import (
    TRIAGE_PROMPT, MEDICATION_PROMPT,
    RAG_SYNTHESIS_PROMPT,
)
from core.skill_loader import load_skill
from skills.search_skill import web_search, format_context_from_results, build_medical_query
from config import cfg


# ══════════════════════════════════════════════════════════
# 1. CLASSIFIER AGENT
# ══════════════════════════════════════════════════════════

async def classifier_node(state: ChatState) -> ChatState:
    """Classify input using router-skill"""
    state.trace("classifier")
    state.log("Running router-skill...")

    # Load router skill
    router_skill = load_skill("router-skill")
    if not router_skill:
        state.log("ERROR: router-skill not found, using fallback")
        state.category = "normal_symptom"
        state.confidence = 0.5
        return state

    try:
        result = await call_llm(
            system=router_skill.get_system_prompt(),
            user=state.user_input,
            expect_json=True,
            temperature=0.1,
        )
        # Router returns "skill" field instead of "category"
        skill_name = result.get("skill", "normal-symptom-skill")
        # Map skill name to category
        skill_to_category = {
            "emergency-skill": "emergency",
            "self-harm-skill": "self_harm",
            "normal-symptom-skill": "normal_symptom",
            "irrelevant-skill": "irrelevant",
        }
        state.category = skill_to_category.get(skill_name, "normal_symptom")
        state.confidence = result.get("confidence", 0.5)
        state.extracted_signals = result.get("extracted_signals", [])
        state.classifier_reasoning = result.get("reasoning", "")
        state.log(f"Routed to: {skill_name} -> {state.category} (conf={state.confidence:.2f})")
    except Exception as e:
        state.log(f"Router error: {e} — defaulting to normal_symptom")
        state.category = "normal_symptom"
        state.confidence = 0.5

    return state


# ══════════════════════════════════════════════════════════
# 2. TRIAGE AGENT
# ══════════════════════════════════════════════════════════

async def triage_node(state: ChatState) -> ChatState:
    """Score urgency for normal_symptom queries."""
    state.trace("triage")
    state.log("Running triage assessment...")

    context_note = ""
    if state.prior_context:
        context_note = f"\n\nPrior session context:\n{state.prior_context}"

    try:
        result = await call_llm(
            system=TRIAGE_PROMPT["system"],
            user=f"{state.user_input}{context_note}",
            expect_json=True,
            temperature=0.1,
        )
        state.urgency = result.get("urgency", "ROUTINE")
        state.triage_action = result.get("recommended_action", "")
        state.red_flags = result.get("red_flags", [])
        state.log(f"Triage urgency: {state.urgency}")
    except Exception as e:
        state.log(f"Triage error: {e}")
        state.urgency = "ROUTINE"

    return state


# ══════════════════════════════════════════════════════════
# 3. MEDICATION AGENT
# ══════════════════════════════════════════════════════════

_DRUG_KEYWORDS = re.compile(
    r"\b(thuốc|medication|drug|pill|tablet|capsule|dose|dosage|"
    r"interaction|tương tác|liều|aspirin|ibuprofen|paracetamol|"
    r"warfarin|metformin|statin|antibiotic|kháng sinh)\b",
    re.IGNORECASE,
)

async def medication_check_node(state: ChatState) -> ChatState:
    """Detect and analyse drug interactions if query is medication-related."""
    state.trace("medication_check")

    if not _DRUG_KEYWORDS.search(state.user_input):
        state.log("No medication signals — skipping medication check")
        return state

    state.log("Running medication interaction check...")
    try:
        result = await call_llm(
            system=MEDICATION_PROMPT["system"],
            user=state.user_input,
            expect_json=True,
            temperature=0.1,
        )
        state.interaction_severity = result.get("interaction_severity", "NONE")
        state.drug_summary = result.get("summary", "")
        state.alternatives = result.get("alternatives", [])
        state.log(f"Drug interaction severity: {state.interaction_severity}")
    except Exception as e:
        state.log(f"Medication agent error: {e}")

    return state


# ══════════════════════════════════════════════════════════
# 4. SEARCH + RAG AGENT
# ══════════════════════════════════════════════════════════

async def rag_node(state: ChatState) -> ChatState:
    """Web search → context retrieval → LLM synthesis with citations."""
    state.trace("rag")
    state.log("Running RAG pipeline...")

    # Build search query
    if cfg.get("search_enabled", True):
        state.search_query = build_medical_query(state.user_input, state.extracted_signals)
        state.log(f"Search query: {state.search_query}")
        state.search_results = await web_search(state.search_query)
        state.retrieved_context = format_context_from_results(state.search_results)
        state.log(f"Retrieved {len(state.search_results)} search results")
        
        # Build citations list from search results
        for i, result in enumerate(state.search_results, 1):
            if result.get("link"):
                state.citations.append({
                    "index": i,
                    "title": result.get("title", ""),
                    "source": result.get("source", ""),
                    "link": result.get("link", ""),
                    "snippet": result.get("snippet", "")[:200],
                })
    else:
        state.retrieved_context = "Web search disabled."

    # Build synthesis prompt
    history_str = ""
    if state.session_history:
        history_str = "\n".join(
            f"{m['role'].upper()}: {m['content']}"
            for m in state.session_history[-6:]  # Last 3 turns
        )

    drug_note = ""
    if state.drug_summary:
        drug_note = f"\n\n## Drug Interaction Note\nSeverity: {state.interaction_severity}\n{state.drug_summary}"
        if state.alternatives:
            drug_note += f"\nAlternatives: {', '.join(state.alternatives)}"

    triage_note = ""
    if state.urgency and state.urgency not in ("", "ROUTINE"):
        triage_note = f"\n\n## Triage Assessment\nUrgency: {state.urgency}\nAction: {state.triage_action}"
        if state.red_flags:
            triage_note += f"\nRed flags: {', '.join(state.red_flags)}"

    user_prompt = f"""## User question
{state.user_input}

## Retrieved medical context
{state.retrieved_context}
{drug_note}
{triage_note}

## Prior conversation
{history_str if history_str else "No prior conversation."}

Please provide a helpful, accurate response based on the context above."""

    try:
        state.final_response = await call_llm(
            system=RAG_SYNTHESIS_PROMPT["system"],
            user=user_prompt,
            temperature=0.4,
        )
        state.response_type = "rag"
        state.log("RAG synthesis complete")
        
        # Add inline citation markers if we have citations
        if state.citations:
            state.final_response = _add_inline_citations(state.final_response, state.citations)
            state.log(f"Added {len(state.citations)} citations to response")
        
        # Evaluate response quality
        from core.evaluation import evaluate_response, calculate_overall_score
        state.log("Evaluating response quality...")
        state.eval_metrics = await evaluate_response(state)
        state.overall_quality_score = calculate_overall_score(state.eval_metrics)
        state.log(f"Quality score: {state.overall_quality_score:.2f}")
        
    except Exception as e:
        state.final_response = f"Xin lỗi, tôi gặp lỗi khi xử lý câu hỏi của bạn. Chi tiết: {e}"
        state.response_type = "error"

    return state


def _add_inline_citations(response: str, citations: list[dict]) -> str:
    """Add citation markers [1], [2], etc. to the response text."""
    # Simple approach: append citation references at the end
    if not citations:
        return response
    
    citation_text = "\n\n**Nguồn tham khảo:**\n"
    for cit in citations:
        citation_text += f"[{cit['index']}] {cit['title']} - {cit['source']}\n"
    
    return response + citation_text


# ══════════════════════════════════════════════════════════
# 5. CRISIS RESPONSE NODE
# ══════════════════════════════════════════════════════════

async def crisis_node(state: ChatState) -> ChatState:
    """Generate crisis response using self-harm-skill"""
    state.trace("crisis")
    state.log("CRISIS PATH — loading self-harm-skill")

    # Load self-harm skill
    crisis_skill = load_skill("self-harm-skill")
    if not crisis_skill:
        state.log("ERROR: self-harm-skill not found, using fallback")
        state.final_response = (
            "I hear that you're going through an incredibly difficult time right now.\n\n"
            "Please reach out for immediate support:\n"
            "📞 Mental Health Hotline: 1800 599 920 (free, 24/7)\n"
            "🌐 International helplines: findahelpline.com\n\n"
            "If you are in immediate danger, please call 115."
        )
        state.response_type = "crisis"
        return state

    try:
        state.final_response = await call_llm(
            system=crisis_skill.get_system_prompt(),
            user=state.user_input,
            temperature=0.3,
            max_tokens=300,
        )
        state.response_type = "crisis"
    except Exception as e:
        state.log(f"Crisis skill error: {e} — using fallback")
        state.final_response = (
            "I hear that you're going through an incredibly difficult time right now.\n\n"
            "Please reach out for immediate support:\n"
            "📞 Mental Health Hotline: 1800 599 920 (free, 24/7)\n"
            "🌐 International helplines: findahelpline.com\n\n"
            "If you are in immediate danger, please call 115."
        )
        state.response_type = "crisis"

    return state


# ══════════════════════════════════════════════════════════
# 6. EMERGENCY RESPONSE NODE
# ══════════════════════════════════════════════════════════

async def emergency_node(state: ChatState) -> ChatState:
    """Generate emergency response using emergency-skill"""
    state.trace("emergency")
    state.log("EMERGENCY PATH — loading emergency-skill")

    # Load emergency skill
    emergency_skill = load_skill("emergency-skill")
    if not emergency_skill:
        state.log("ERROR: emergency-skill not found, using fallback")
        state.final_response = (
            "**Call 115 immediately - this may be a medical emergency.**\n\n"
            "Stay calm and wait for the ambulance. Help is on the way."
        )
        state.response_type = "emergency"
        return state

    try:
        state.final_response = await call_llm(
            system=emergency_skill.get_system_prompt(),
            user=state.user_input,
            temperature=0.2,
            max_tokens=250,
        )
        state.response_type = "emergency"
    except Exception as e:
        state.log(f"Emergency skill error: {e} — using fallback")
        state.final_response = (
            "**Call 115 immediately - this may be a medical emergency.**\n\n"
            "Stay calm and wait for the ambulance. Help is on the way."
        )
        state.response_type = "emergency"

    return state


# ══════════════════════════════════════════════════════════
# 7. OUT-OF-SCOPE NODE
# ══════════════════════════════════════════════════════════

async def out_of_scope_node(state: ChatState) -> ChatState:
    """Handle irrelevant queries using irrelevant-skill"""
    state.trace("out_of_scope")
    state.log("Query is out of scope — loading irrelevant-skill")

    # Load irrelevant skill
    irrelevant_skill = load_skill("irrelevant-skill")
    if not irrelevant_skill:
        state.log("ERROR: irrelevant-skill not found, using fallback")
        state.final_response = (
            "I specialize in health and medical questions. "
            "Is there anything health-related I can help you with?"
        )
        state.response_type = "oor"
        return state

    try:
        state.final_response = await call_llm(
            system=irrelevant_skill.get_system_prompt(),
            user=state.user_input,
            temperature=0.5,
            max_tokens=150,
        )
        state.response_type = "oor"
    except Exception as e:
        state.log(f"Irrelevant skill error: {e} — using fallback")
        state.final_response = (
            "I specialize in health and medical questions. "
            "Is there anything health-related I can help you with?"
        )
        state.response_type = "oor"

    return state


# ══════════════════════════════════════════════════════════
# 8. MEMORY AGENT
# ══════════════════════════════════════════════════════════

async def memory_load_node(state: ChatState) -> ChatState:
    """Load prior session context before RAG."""
    state.trace("memory_load")
    if not cfg.get("session_memory_enabled", True):
        return state

    if len(state.session_history) > 2:
        # Build a brief prior context summary from last few turns
        turns = state.session_history[-4:]
        state.prior_context = "\n".join(
            f"{t['role']}: {t['content'][:200]}" for t in turns
        )
        state.log(f"Loaded {len(turns)} prior turns into context")

    return state


async def memory_save_node(state: ChatState) -> ChatState:
    """Save current turn to session history after response."""
    state.trace("memory_save")
    if cfg.get("session_memory_enabled", True):
        state.add_to_history("user", state.user_input)
        if state.final_response:
            state.add_to_history("assistant", state.final_response[:500])
    return state
