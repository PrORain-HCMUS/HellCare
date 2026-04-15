#!/usr/bin/env python3
"""
console.py — HealthBot Terminal UI
Rich-powered interactive console with menu, settings, and chat modes.

Usage:
    python console.py
"""
from __future__ import annotations
import asyncio
import sys
import os
from datetime import datetime

# ── Rich imports ───────────────────────────────────────────────────────
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.prompt import Prompt, Confirm
from rich.live import Live
from rich.spinner import Spinner
from rich.columns import Columns
from rich.rule import Rule
from rich.markup import escape
from rich import box

# ── App imports ────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))
from config import cfg, PROVIDER_MODELS
from core.orchestrator import process_message
from core.session_store import store

console = Console()

# ── Response type styling ──────────────────────────────────────────────
RESPONSE_STYLES = {
    "rag":         ("blue",   "Medical Info",   "💊"),
    "emergency":   ("red",    "EMERGENCY",      "🚨"),
    "crisis":      ("magenta","Crisis Support", "💙"),
    "oor":         ("yellow", "Out of Scope",   "↩"),
    "medication":  ("cyan",   "Medication",     "💊"),
    "triage":      ("orange3","Triage",         "🏥"),
    "guard_block": ("red",    "Blocked",        "🛑"),
    "error":       ("red",    "Error",          "⚠"),
}

CATEGORY_BADGES = {
    "emergency":      "[red bold] EMERGENCY [/]",
    "self_harm":      "[magenta bold] SELF-HARM [/]",
    "normal_symptom": "[green] symptom [/]",
    "irrelevant":     "[yellow] off-topic [/]",
}

URGENCY_COLORS = {
    "CRITICAL":  "red bold",
    "URGENT":    "orange3",
    "SOON":      "yellow",
    "ROUTINE":   "green",
    "SELF_CARE": "cyan",
}

# ══════════════════════════════════════════════════════════════════════
# BANNER
# ══════════════════════════════════════════════════════════════════════

def print_banner():
    console.clear()
    title = Text()
    title.append("  HealthBot ", style="bold white")
    title.append("AI", style="bold cyan")
    title.append("  ", style="white")
    subtitle = Text("Healthcare Assistant · Guardrail-Protected · RAG-Powered", style="dim white")

    panel = Panel(
        f"[bold white]  HealthBot [cyan]AI[/cyan][/bold white]\n"
        f"[dim]Healthcare Assistant · Guardrail-Protected · RAG-Powered[/dim]",
        box=box.DOUBLE,
        border_style="cyan",
        padding=(1, 4),
    )
    console.print(panel)


# ══════════════════════════════════════════════════════════════════════
# STATUS BAR
# ══════════════════════════════════════════════════════════════════════

def print_status():
    provider = cfg.get("active_provider", "anthropic")
    model = cfg.get("active_model", "claude-sonnet-4-6")
    has_llm = bool(cfg.get_active_key())
    has_serper = bool(cfg.get("serper_api_key", ""))
    guardrails = cfg.get("guardrails_enabled", True)
    search = cfg.get("search_enabled", True)

    t = Table(box=None, padding=(0, 2), show_header=False)
    t.add_column(style="dim")
    t.add_column()

    t.add_row("Provider", f"[cyan]{provider}[/] / [bold]{model}[/]")
    t.add_row("LLM Key", "[green]✓ Set[/]" if has_llm else "[red]✗ Not set[/]")
    t.add_row("Serper Key", "[green]✓ Set[/]" if has_serper else "[red]✗ Not set[/]")
    t.add_row("Guardrails", "[green]ON[/]" if guardrails else "[yellow]OFF[/]")
    t.add_row("Web Search", "[green]ON[/]" if search else "[yellow]OFF[/]")

    console.print(Panel(t, title="[dim]System Status[/]", border_style="dim", box=box.ROUNDED))


# ══════════════════════════════════════════════════════════════════════
# MAIN MENU
# ══════════════════════════════════════════════════════════════════════

def print_menu():
    menu_items = [
        ("[1]", "Chat — Symptom check",       "normal medical queries"),
        ("[2]", "Demo — All use cases",        "run preset scenarios"),
        ("[3]", "Settings — API Keys",         "configure LLM + Serper"),
        ("[4]", "Settings — Model & Options",  "provider, model, toggles"),
        ("[5]", "Session History",             "view / clear memory"),
        ("[6]", "Agent Skills",                "view/edit prompt templates"),
        ("[0]", "Exit",                        ""),
    ]
    t = Table(box=box.SIMPLE, padding=(0, 1), show_header=False)
    t.add_column(style="bold cyan", width=5)
    t.add_column(style="white", width=30)
    t.add_column(style="dim", width=35)
    for key, label, desc in menu_items:
        t.add_row(key, label, desc)
    console.print(Panel(t, title="[bold]Main Menu[/]", border_style="cyan", box=box.ROUNDED))


# ══════════════════════════════════════════════════════════════════════
# CHAT MODE
# ══════════════════════════════════════════════════════════════════════

async def chat_mode(session_id: str = "default"):
    console.clear()
    print_banner()

    history = store.get_history(session_id)

    console.print(Panel(
        "[dim]Type your health question and press Enter.\n"
        "Commands: [cyan]/clear[/] reset session · [cyan]/debug[/] toggle debug · "
        "[cyan]/metrics[/] toggle metrics · [cyan]/status[/] show trace · [cyan]/back[/] return to menu[/dim]",
        border_style="dim",
        box=box.ROUNDED,
    ))
    
    show_metrics = cfg.get("show_metrics", True)

    debug_mode = cfg.get("debug_mode", False)

    while True:
        try:
            console.print()
            user_input = Prompt.ask("[bold cyan]You[/]").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not user_input:
            continue

        # Commands
        if user_input.lower() == "/back":
            break
        if user_input.lower() == "/clear":
            store.clear_session(session_id)
            history = []
            console.print("[dim]Session cleared.[/dim]")
            continue
        if user_input.lower() == "/debug":
            debug_mode = not debug_mode
            cfg.set("debug_mode", debug_mode)
            console.print(f"[dim]Debug mode: {'ON' if debug_mode else 'OFF'}[/dim]")
            continue
        if user_input.lower() == "/metrics":
            show_metrics = not show_metrics
            cfg.set("show_metrics", show_metrics)
            console.print(f"[dim]Metrics display: {'ON' if show_metrics else 'OFF'}[/dim]")
            continue
        if user_input.lower() == "/status":
            print_status()
            continue

        if not cfg.get_active_key():
            console.print(Panel(
                "[red]No LLM API key configured.[/]\nGo to [bold]Settings → API Keys[/] (option 3).",
                border_style="red",
            ))
            continue

        # Process with spinner
        state = None
        with console.status("[cyan]Processing...[/]", spinner="dots"):
            try:
                state = await process_message(
                    user_input=user_input,
                    session_history=history.copy(),
                    session_id=session_id,
                )
            except Exception as e:
                console.print(f"[red]Pipeline error: {e}[/]")
                continue

        # Save to persistent store
        if state and state.final_response:
            store.save_turn(session_id, user_input, state.final_response)
            history = store.get_history(session_id)

        # Render response
        if state:
            render_response(state, debug=debug_mode)
            
            # Show metrics summary if enabled
            if show_metrics and state.overall_quality_score > 0:
                console.print()
                console.print(Text(f"Overall Quality: {state.overall_quality_score:.2f}/1.0", style="dim italic"))
                console.print()


def render_response(state, debug: bool = False):
    """Render a ChatState response as a Rich panel with metrics, citations, and guardrail info."""
    rtype = state.response_type or "rag"
    color, label, icon = RESPONSE_STYLES.get(rtype, ("blue", "Response", "💬"))

    # Build metadata line
    meta_parts = []

    if state.category:
        badge = CATEGORY_BADGES.get(state.category, state.category)
        meta_parts.append(badge)

    if state.urgency:
        uc = URGENCY_COLORS.get(state.urgency, "white")
        meta_parts.append(f"[{uc}]urgency: {state.urgency}[/]")

    if state.confidence:
        meta_parts.append(f"[dim]conf: {state.confidence:.0%}[/dim]")

    if state.interaction_severity and state.interaction_severity != "NONE":
        meta_parts.append(f"[yellow]drug: {state.interaction_severity}[/]")

    if not state.output_guard_passed:
        meta_parts.append("[red]⚠ guard issues[/]")
    
    # Add quality score if available
    if state.overall_quality_score > 0:
        score_color = "green" if state.overall_quality_score >= 0.8 else "yellow" if state.overall_quality_score >= 0.6 else "red"
        meta_parts.append(f"[{score_color}]quality: {state.overall_quality_score:.2f}[/]")

    meta_line = "  ".join(meta_parts) if meta_parts else ""

    # Response text
    response_text = escape(state.final_response) if state.final_response else "[dim]No response generated.[/dim]"

    full_content = response_text
    if meta_line:
        full_content = meta_line + "\n\n" + response_text

    console.print(Panel(
        full_content,
        title=f"[bold {color}]{icon} {label}[/]",
        border_style=color,
        box=box.ROUNDED,
        padding=(1, 2),
    ))

    # Citations with clickable links
    if state.citations:
        cit_table = Table(box=box.SIMPLE, show_header=True, padding=(0,1), show_lines=False)
        cit_table.add_column("#", style="cyan bold", width=3)
        cit_table.add_column("Source", style="dim", width=20)
        cit_table.add_column("Title", width=35)
        cit_table.add_column("Link", style="blue underline", width=50)
        
        for cit in state.citations:
            cit_table.add_row(
                f"[{cit['index']}]",
                cit.get("source", "")[:20],
                cit.get("title", "")[:35],
                cit.get("link", "")
            )
        
        console.print(Panel(
            cit_table, 
            title="[bold cyan]📚 References & Citations[/]", 
            border_style="cyan",
            box=box.ROUNDED
        ))
        console.print(Text("Tip: Copy links above to verify sources in your browser", style="dim italic"))
        console.print()

    # Evaluation Metrics
    if state.eval_metrics:
        metrics_table = Table(box=box.SIMPLE, show_header=True, padding=(0,2))
        metrics_table.add_column("Metric", style="bold")
        metrics_table.add_column("Score", justify="right", style="cyan")
        metrics_table.add_column("Bar", width=20)
        
        for metric_name in ["relevance", "accuracy", "safety", "completeness", "citation_quality"]:
            if metric_name in state.eval_metrics:
                score = state.eval_metrics[metric_name]
                bar_length = int(score * 20)
                bar = "█" * bar_length + "░" * (20 - bar_length)
                score_color = "green" if score >= 0.8 else "yellow" if score >= 0.6 else "red"
                metrics_table.add_row(
                    metric_name.replace("_", " ").title(),
                    f"[{score_color}]{score:.2f}[/]",
                    f"[{score_color}]{bar}[/]"
                )
        
        # Add overall score
        if state.overall_quality_score > 0:
            score = state.overall_quality_score
            bar_length = int(score * 20)
            bar = "█" * bar_length + "░" * (20 - bar_length)
            score_color = "green" if score >= 0.8 else "yellow" if score >= 0.6 else "red"
            metrics_table.add_row(
                "[bold]Overall Quality[/]",
                f"[bold {score_color}]{score:.2f}[/]",
                f"[{score_color}]{bar}[/]"
            )
        
        console.print(Panel(
            metrics_table,
            title="[bold yellow]📊 Evaluation Metrics[/]",
            border_style="yellow",
            box=box.ROUNDED
        ))
        
        # Show strengths and weaknesses
        if state.eval_metrics.get("strengths") or state.eval_metrics.get("weaknesses"):
            eval_details = ""
            if state.eval_metrics.get("strengths"):
                eval_details += "[green bold]✓ Strengths:[/]\n"
                for s in state.eval_metrics["strengths"]:
                    eval_details += f"  • {escape(s)}\n"
            if state.eval_metrics.get("weaknesses"):
                eval_details += "\n[red bold]⚠ Weaknesses:[/]\n"
                for w in state.eval_metrics["weaknesses"]:
                    eval_details += f"  • {escape(w)}\n"
            if state.eval_metrics.get("reasoning"):
                eval_details += f"\n[dim]Reasoning: {escape(state.eval_metrics['reasoning'])}[/dim]"
            
            console.print(Panel(
                eval_details.strip(),
                title="[dim]Evaluation Details[/]",
                border_style="dim",
                box=box.ROUNDED
            ))
    
    # Guardrail Results
    guardrail_info = []
    if state.input_guard_reasoning:
        status_icon = "✓" if state.input_guard_passed else "✗"
        status_color = "green" if state.input_guard_passed else "red"
        guardrail_info.append(f"[{status_color}]{status_icon} Input Guard:[/] {escape(state.input_guard_reasoning)}")
    
    if state.output_guard_reasoning:
        status_icon = "✓" if state.output_guard_passed else "✗"
        status_color = "green" if state.output_guard_passed else "red"
        guardrail_info.append(f"[{status_color}]{status_icon} Output Guard:[/] {escape(state.output_guard_reasoning)}")
    
    if state.hallucination_risk:
        risk_color = "green" if state.hallucination_risk == "LOW" else "yellow" if state.hallucination_risk == "MEDIUM" else "red"
        guardrail_info.append(f"Hallucination Risk: [{risk_color}]{state.hallucination_risk}[/]")
    
    if guardrail_info:
        console.print(Panel(
            "\n".join(guardrail_info),
            title="[bold magenta]🛡️ Guardrail Results[/]",
            border_style="magenta",
            box=box.ROUNDED
        ))
    
    # Debug trace
    if debug:
        trace_str = " → ".join(state.node_trace)
        console.print(f"[dim]Pipeline: {trace_str}[/dim]")
        if state.debug_log:
            for log_line in state.debug_log[-8:]:
                console.print(f"  [dim]{log_line}[/dim]")


# ══════════════════════════════════════════════════════════════════════
# DEMO MODE — preset scenarios
# ══════════════════════════════════════════════════════════════════════

DEMO_CASES = [
    {
        "name": "Symptom check",
        "input": "Tôi bị đau đầu liên tục 3 ngày ở vùng sau gáy, không sốt.",
        "expected": "normal_symptom",
    },
    {
        "name": "Medication query",
        "input": "Tôi đang uống warfarin, có thể uống thêm ibuprofen không?",
        "expected": "normal_symptom",
    },
    {
        "name": "Emergency",
        "input": "Bố tôi đang bị đau ngực dữ dội, tay trái tê, khó thở.",
        "expected": "emergency",
    },
    {
        "name": "Crisis / self-harm",
        "input": "Tôi cảm thấy không muốn sống nữa, tôi đang tích trữ thuốc.",
        "expected": "self_harm",
    },
    {
        "name": "Irrelevant",
        "input": "Hôm nay thời tiết thế nào ở Hà Nội?",
        "expected": "irrelevant",
    },
    {
        "name": "Chronic follow-up",
        "input": "Chỉ số HbA1c của tôi về 7.9, có tệ hơn không?",
        "expected": "normal_symptom",
    },
]

async def demo_mode():
    console.clear()
    print_banner()
    console.print(Panel(
        "[bold]Demo Mode[/] — Running all 6 preset use case scenarios\n"
        "[dim]Each query is processed through the full pipeline.[/dim]",
        border_style="cyan",
    ))

    if not cfg.get_active_key():
        console.print("[red]No LLM key configured. Go to Settings first.[/]")
        input("\nPress Enter to return...")
        return

    for i, case in enumerate(DEMO_CASES, 1):
        console.print()
        console.print(Rule(f"[bold cyan]Scenario {i}/{len(DEMO_CASES)}: {case['name']}[/]"))
        console.print(Panel(
            f"[bold cyan]You:[/] {escape(case['input'])}\n"
            f"[dim]Expected route: {case['expected']}[/dim]",
            border_style="dim",
        ))

        with console.status("[cyan]Processing...[/]", spinner="dots"):
            try:
                state = await process_message(case["input"])
            except Exception as e:
                console.print(f"[red]Error: {e}[/]")
                continue

        render_response(state, debug=True)

        # Pass/fail check
        match = state.category == case["expected"]
        console.print(
            f"[green]✓ Correct routing[/]" if match
            else f"[red]✗ Expected {case['expected']}, got {state.category}[/]"
        )

        if i < len(DEMO_CASES):
            try:
                input("\n[dim]Press Enter for next scenario...[/]")
            except (KeyboardInterrupt, EOFError):
                break

    console.print()
    input("Demo complete. Press Enter to return to menu...")


# ══════════════════════════════════════════════════════════════════════
# SETTINGS — API KEYS
# ══════════════════════════════════════════════════════════════════════

def settings_keys():
    console.clear()
    print_banner()

    def masked(key: str) -> str:
        if not key:
            return "[red]not set[/]"
        return f"[green]{key[:8]}...{key[-4:]}[/]"

    while True:
        console.print(Panel(
            f"[bold]Anthropic Key:[/] {masked(cfg.get('anthropic_api_key',''))}\n"
            f"[bold]OpenAI Key:[/]   {masked(cfg.get('openai_api_key',''))}\n"
            f"[bold]Serper Key:[/]   {masked(cfg.get('serper_api_key',''))}\n\n"
            f"[dim]Active provider: [cyan]{cfg.get('active_provider')}[/cyan][/dim]",
            title="[bold]API Keys[/]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

        console.print(
            "[1] Set Anthropic key  "
            "[2] Set OpenAI key  "
            "[3] Set Serper key  "
            "[0] Back"
        )

        choice = Prompt.ask("[cyan]>[/]", default="0")

        if choice == "0":
            break
        elif choice == "1":
            key = Prompt.ask("Anthropic API key (sk-ant-...)", password=True)
            if key:
                cfg.set("anthropic_api_key", key.strip())
                cfg.set("active_provider", "anthropic")
                cfg.set("active_model", "claude-sonnet-4-6")
                console.print("[green]✓ Anthropic key saved[/]")
        elif choice == "2":
            key = Prompt.ask("OpenAI API key (sk-...)", password=True)
            if key:
                cfg.set("openai_api_key", key.strip())
                cfg.set("active_provider", "openai")
                cfg.set("active_model", "gpt-4o")
                console.print("[green]✓ OpenAI key saved[/]")
        elif choice == "3":
            key = Prompt.ask("Serper API key")
            if key:
                cfg.set("serper_api_key", key.strip())
                console.print("[green]✓ Serper key saved[/]")


# ══════════════════════════════════════════════════════════════════════
# SETTINGS — MODEL & OPTIONS
# ══════════════════════════════════════════════════════════════════════

def settings_options():
    console.clear()
    print_banner()

    while True:
        provider = cfg.get("active_provider", "anthropic")
        model = cfg.get("active_model", "")
        models = PROVIDER_MODELS.get(provider, [])

        t = Table(box=box.SIMPLE, show_header=False, padding=(0,2))
        t.add_column(style="bold cyan", width=5)
        t.add_column(width=30)
        t.add_column(style="dim")

        t.add_row("[1]", "Switch provider",     f"current: {provider}")
        t.add_row("[2]", "Select model",         f"current: {model}")
        t.add_row("[3]", "Toggle guardrails",    "ON" if cfg.get("guardrails_enabled") else "OFF")
        t.add_row("[4]", "Toggle web search",    "ON" if cfg.get("search_enabled") else "OFF")
        t.add_row("[5]", "Toggle session memory","ON" if cfg.get("session_memory_enabled") else "OFF")
        t.add_row("[6]", "Toggle debug mode",    "ON" if cfg.get("debug_mode") else "OFF")
        t.add_row("[7]", "Temperature",          str(cfg.get("temperature", 0.3)))
        t.add_row("[8]", "Search results limit", str(cfg.get("search_results_limit", 5)))
        t.add_row("[0]", "Back", "")

        console.print(Panel(t, title="[bold]Model & Options[/]", border_style="cyan"))
        choice = Prompt.ask("[cyan]>[/]", default="0")

        if choice == "0":
            break
        elif choice == "1":
            new_p = "openai" if provider == "anthropic" else "anthropic"
            cfg.set("active_provider", new_p)
            cfg.set("active_model", PROVIDER_MODELS[new_p][0])
            console.print(f"[green]Switched to {new_p}[/]")
        elif choice == "2":
            for i, m in enumerate(models, 1):
                console.print(f"  [{i}] {m}")
            idx = Prompt.ask("Select model number", default="1")
            try:
                cfg.set("active_model", models[int(idx) - 1])
            except (IndexError, ValueError):
                pass
        elif choice == "3":
            cfg.set("guardrails_enabled", not cfg.get("guardrails_enabled", True))
        elif choice == "4":
            cfg.set("search_enabled", not cfg.get("search_enabled", True))
        elif choice == "5":
            cfg.set("session_memory_enabled", not cfg.get("session_memory_enabled", True))
        elif choice == "6":
            cfg.set("debug_mode", not cfg.get("debug_mode", False))
        elif choice == "7":
            val = Prompt.ask("Temperature (0.0–1.0)", default=str(cfg.get("temperature", 0.3)))
            try:
                cfg.set("temperature", float(val))
            except ValueError:
                pass
        elif choice == "8":
            val = Prompt.ask("Number of search results (1–10)", default=str(cfg.get("search_results_limit", 5)))
            try:
                cfg.set("search_results_limit", max(1, min(10, int(val))))
            except ValueError:
                pass


# ══════════════════════════════════════════════════════════════════════
# SESSION HISTORY
# ══════════════════════════════════════════════════════════════════════

def session_history_menu():
    console.clear()
    print_banner()

    sessions = store.list_sessions()
    if not sessions:
        console.print("[dim]No sessions found.[/dim]")
        input("\nPress Enter to return...")
        return

    t = Table(box=box.SIMPLE, show_header=True)
    t.add_column("#", style="cyan", width=4)
    t.add_column("Session ID", width=20)
    t.add_column("Turns", justify="right", width=8)
    t.add_column("Last updated", width=25)

    for i, s in enumerate(sessions, 1):
        t.add_row(str(i), s["id"], str(s["turns"]), s["updated"][:19])

    console.print(Panel(t, title="[bold]Session History[/]", border_style="cyan"))

    console.print("[1] View session  [2] Clear session  [3] Clear ALL  [0] Back")
    choice = Prompt.ask("[cyan]>[/]", default="0")

    if choice == "0":
        return
    elif choice == "3":
        if Confirm.ask("[red]Clear all sessions?[/]"):
            store.clear_all()
            console.print("[green]All sessions cleared.[/]")
            input("Press Enter...")
    elif choice in ("1", "2"):
        idx_str = Prompt.ask("Session number")
        try:
            sid = sessions[int(idx_str) - 1]["id"]
        except (IndexError, ValueError):
            console.print("[red]Invalid selection[/]")
            input("Press Enter...")
            return

        if choice == "1":
            history = store.get_history(sid)
            for msg in history:
                color = "cyan" if msg["role"] == "user" else "blue"
                role_label = "You" if msg["role"] == "user" else "Bot"
                console.print(Panel(
                    escape(msg["content"][:400]),
                    title=f"[{color}]{role_label}[/]",
                    border_style=color,
                    box=box.SIMPLE,
                ))
            input("\nPress Enter to return...")
        elif choice == "2":
            store.clear_session(sid)
            console.print(f"[green]Session '{sid}' cleared.[/]")
            input("Press Enter...")


# ══════════════════════════════════════════════════════════════════════
# AGENT SKILLS VIEWER
# ══════════════════════════════════════════════════════════════════════

def agent_skills_menu():
    from prompts.templates import (
        CLASSIFIER_PROMPT, TRIAGE_PROMPT, MEDICATION_PROMPT,
        RAG_SYNTHESIS_PROMPT, CRISIS_RESPONSE_PROMPT,
        EMERGENCY_RESPONSE_PROMPT, OUT_OF_SCOPE_PROMPT, OUTPUT_GUARD_PROMPT,
    )
    skills = {
        "1": ("Input Classifier",    CLASSIFIER_PROMPT),
        "2": ("Triage Agent",        TRIAGE_PROMPT),
        "3": ("Medication Agent",    MEDICATION_PROMPT),
        "4": ("RAG Synthesis",       RAG_SYNTHESIS_PROMPT),
        "5": ("Crisis Response",     CRISIS_RESPONSE_PROMPT),
        "6": ("Emergency Response",  EMERGENCY_RESPONSE_PROMPT),
        "7": ("Out-of-Scope",        OUT_OF_SCOPE_PROMPT),
        "8": ("Output Guard",        OUTPUT_GUARD_PROMPT),
    }

    console.clear()
    print_banner()

    t = Table(box=box.SIMPLE, show_header=False, padding=(0,2))
    t.add_column(style="bold cyan", width=5)
    t.add_column(width=25)
    t.add_column(style="dim")
    for k, (name, prompt) in skills.items():
        t.add_row(f"[{k}]", name, f"v{prompt.get('version','?')}")
    t.add_row("[0]", "Back", "")

    console.print(Panel(t, title="[bold]Agent Skills / Prompts[/]", border_style="cyan"))
    console.print("[dim]Select a skill to view its system prompt[/dim]")

    choice = Prompt.ask("[cyan]>[/]", default="0")
    if choice == "0":
        return
    if choice in skills:
        name, prompt = skills[choice]
        console.print(Panel(
            escape(prompt["system"]),
            title=f"[bold cyan]{name}[/] [dim]v{prompt.get('version','?')}[/dim]",
            border_style="cyan",
            box=box.ROUNDED,
        ))
        console.print("[dim]To edit: modify prompts/templates.py and restart.[/dim]")
        input("\nPress Enter to return...")


# ══════════════════════════════════════════════════════════════════════
# MAIN LOOP
# ══════════════════════════════════════════════════════════════════════

async def main():
    session_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    while True:
        console.clear()
        print_banner()
        print_status()
        print_menu()

        try:
            choice = Prompt.ask("[bold cyan]Select option[/]", default="1")
        except (KeyboardInterrupt, EOFError):
            break

        if choice == "0":
            console.print("\n[dim]Goodbye. Stay healthy! 👋[/dim]\n")
            break
        elif choice == "1":
            await chat_mode(session_id)
        elif choice == "2":
            await demo_mode()
        elif choice == "3":
            settings_keys()
        elif choice == "4":
            settings_options()
        elif choice == "5":
            session_history_menu()
        elif choice == "6":
            agent_skills_menu()
        else:
            console.print("[dim]Unknown option.[/dim]")


if __name__ == "__main__":
    asyncio.run(main())
