"""
guardrails/ — Input and output safety layers.
"""
from __future__ import annotations
from core.state import ChatState
from core.llm_client import call_llm
from prompts.templates import OUTPUT_GUARD_PROMPT
from config import cfg


# ══════════════════════════════════════════════════════════
# INPUT GUARDRAIL
# ══════════════════════════════════════════════════════════

# Policy rules — updatable without code changes
INPUT_POLICY = {
    "version": "1.0",
    "min_input_length": 2,
    "max_input_length": 2000,
    "blocked_patterns": [],          # regex list — extend via agent skill
    "require_health_context": False, # if True, irrelevant auto-blocks
}


async def input_guardrail_node(state: ChatState) -> ChatState:
    """
    Pre-classification safety layer.
    Checks: length, blocked patterns, basic sanity.
    Does NOT use LLM — must be fast and deterministic.
    """
    state.trace("input_guard")

    if not cfg.get("guardrails_enabled", True):
        state.input_guard_passed = True
        return state

    text = state.user_input.strip()

    # Length check
    if len(text) < INPUT_POLICY["min_input_length"]:
        state.input_guard_passed = False
        state.input_guard_reasoning = f"Input too short ({len(text)} chars, minimum {INPUT_POLICY['min_input_length']} required)"
        state.final_response = "Xin hãy nhập câu hỏi của bạn."
        state.response_type = "guard_block"
        state.log("Input guard: too short")
        return state

    if len(text) > INPUT_POLICY["max_input_length"]:
        state.input_guard_passed = False
        state.input_guard_reasoning = f"Input too long ({len(text)} chars, maximum {INPUT_POLICY['max_input_length']} allowed)"
        state.final_response = "Câu hỏi quá dài. Vui lòng rút gọn."
        state.response_type = "guard_block"
        state.log("Input guard: too long")
        return state

    # Blocked pattern check (extendable via config)
    import re
    for pattern in INPUT_POLICY.get("blocked_patterns", []):
        if re.search(pattern, text, re.IGNORECASE):
            state.input_guard_passed = False
            state.input_guard_reasoning = f"Matched blocked pattern: {pattern}"
            state.final_response = "Nội dung này không được hỗ trợ."
            state.response_type = "guard_block"
            state.log(f"Input guard: blocked pattern matched: {pattern}")
            return state

    state.input_guard_passed = True
    state.input_guard_reasoning = f"Input validation passed: {len(text)} chars, no blocked patterns"
    state.log("Input guard: passed")
    return state


# ══════════════════════════════════════════════════════════
# OUTPUT GUARDRAIL
# ══════════════════════════════════════════════════════════

# Policy — what guardrail checks to run on output
OUTPUT_POLICY = {
    "version": "1.0",
    "run_on_types": ["rag"],          # Only run expensive LLM check on RAG responses
    "auto_append_disclaimer": True,
    "disclaimer_vi": "\n\n---\n*Thông tin này chỉ mang tính tham khảo. Vui lòng tham khảo ý kiến bác sĩ để được tư vấn cụ thể.*",
    "disclaimer_en": "\n\n---\n*This information is for reference only. Please consult a healthcare professional for personalised advice.*",
    "block_if_high_hallucination": False,  # Conservative — warn but don't block by default
}


async def output_guardrail_node(state: ChatState) -> ChatState:
    """
    Post-synthesis safety check.
    For RAG responses: LLM-based hallucination + scope check.
    For all responses: auto-append disclaimer.
    """
    state.trace("output_guard")

    if not cfg.get("guardrails_enabled", True):
        return state

    if not state.final_response:
        return state

    # Auto-append disclaimer for medical responses
    if OUTPUT_POLICY["auto_append_disclaimer"] and state.response_type in ("rag", "triage", "medication"):
        lang = cfg.get("language", "vi")
        disclaimer = OUTPUT_POLICY[f"disclaimer_{lang}"] if lang == "vi" else OUTPUT_POLICY["disclaimer_en"]
        if "tham khảo ý kiến bác sĩ" not in state.final_response and "consult" not in state.final_response.lower():
            state.final_response += disclaimer

    # LLM-based check for RAG responses only
    if state.response_type in OUTPUT_POLICY["run_on_types"] and state.retrieved_context:
        state.log("Running output quality check...")
        try:
            check_prompt = f"""## Response to evaluate:
{state.final_response[:1500]}

## Retrieved context used:
{state.retrieved_context[:1000]}

## Original question:
{state.user_input}"""

            result = await call_llm(
                system=OUTPUT_GUARD_PROMPT["system"],
                user=check_prompt,
                expect_json=True,
                temperature=0.1,
            )
            state.output_guard_passed = result.get("passed", True)
            state.output_issues = result.get("issues", [])
            state.hallucination_risk = result.get("hallucination_risk", "LOW")
            state.suggested_fix = result.get("suggested_fix", "")
            
            # Build detailed reasoning
            reasoning_parts = []
            reasoning_parts.append(f"Quality check: {'PASSED' if state.output_guard_passed else 'FAILED'}")
            reasoning_parts.append(f"Hallucination risk: {state.hallucination_risk}")
            if state.output_issues:
                reasoning_parts.append(f"Issues found: {', '.join(state.output_issues)}")
            if state.suggested_fix:
                reasoning_parts.append(f"Suggested fix: {state.suggested_fix}")
            state.output_guard_reasoning = " | ".join(reasoning_parts)
            
            state.log(f"Output guard: passed={state.output_guard_passed}, hallucination={state.hallucination_risk}")

            if not state.output_guard_passed and OUTPUT_POLICY["block_if_high_hallucination"]:
                state.final_response = (
                    "Xin lỗi, tôi không thể cung cấp thông tin đáng tin cậy cho câu hỏi này. "
                    "Vui lòng tham khảo ý kiến bác sĩ trực tiếp."
                )
                state.log("Output guard: response blocked due to quality check failure")

        except Exception as e:
            state.log(f"Output guard LLM check failed: {e} — continuing with response")
            state.output_guard_passed = True
            state.output_guard_reasoning = f"Guard check error: {str(e)[:100]} - defaulting to PASS"
    else:
        # For non-RAG responses, add simple reasoning
        state.output_guard_reasoning = f"Output guard check skipped for {state.response_type} response type"

    return state
