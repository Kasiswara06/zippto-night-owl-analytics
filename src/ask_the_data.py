"""Open-ended, schema-validated BI assistant facade ('Ask the Data').

Preserves backward compatibility with `answer_question()` while exposing
`ask_assistant()` for the upgraded Streamlit BI experience (KPI cards,
automatic Plotly charts, CSV export, conversation context, SQL & safety guards).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.nlq.answer_generator import build_analyst_sections, generate_answer
from src.nlq.llm_adapter import get_llm_status, llm_plan_question, llm_polish_explanation
from src.nlq.query_executor import ExecutionResult, execute_query_plan
from src.nlq.query_planner import ConversationContext, QueryPlan
from src.nlq.question_parser import parse_question
from src.nlq.visualization_engine import build_auto_chart

EXAMPLE_QUESTIONS = [
    "Which city has the highest number of night orders?",
    "Why are night orders losing money?",
    "Compare Bengaluru and Mumbai AOV and GMV.",
    "Which hour has the lowest contribution margin?",
    "Does free delivery increase night orders?",
    "What happens if night store costs are reduced by 30%?",
    "Show weekly order trends.",
    "Compare night and day delivery performance.",
    "What is the night repeat rate?",
    "What is the next four-week demand forecast?",
    "Compare weekdays and weekends orders and sales.",
    "Compare the first four weeks with the last four weeks.",
]

EXAMPLE_CATEGORIES = {
    "Orders & Volume": [
        "Which city has the highest number of night orders?",
        "Which hour has the highest order volume?",
        "What is the busiest day of the week?",
        "Which store has the highest order volume?",
    ],
    "Sales & Revenue": [
        "Which city generates the highest revenue?",
        "What is the net GMV after refunds?",
        "Compare Bengaluru and Mumbai AOV.",
        "Which month generated the highest sales?",
    ],
    "Profitability": [
        "Why are night orders losing money?",
        "Which city loses the most money at night?",
        "Which hour has the lowest contribution margin?",
        "What happens if night store costs are reduced by 30%?",
    ],
    "Customers & SLA": [
        "How many unique customers placed orders?",
        "Which city has the highest repeat rate?",
        "Do night customers also order during the day?",
        "Which city has the highest on-time delivery?",
    ],
    "Experiment & Trends": [
        "Does free delivery increase night orders?",
        "Show free delivery novelty decay week by week.",
        "Compare the first four weeks with the last four weeks.",
        "What is the next four-week demand forecast?",
    ],
}


@dataclass
class AssistantResponse:
    """Complete structured output from the AI-powered BI assistant."""

    question: str
    status: str  # ok | ambiguous | missing_data | unsupported | empty | blocked
    intent: str
    headline: str
    explanation: str
    answer_markdown: str
    kpis: list[dict[str, str]]
    table: pd.DataFrame | None
    chart: Any
    sql_snippet: str
    methodology: str
    applied_filters: str
    row_count_used: int
    plan: QueryPlan
    updated_context: ConversationContext
    suggested_questions: list[str] = field(default_factory=list)
    answered: bool = True
    engine_mode: str = "Deterministic Engine (No API Key Configured)"
    analyst_sections: dict[str, str] = field(default_factory=dict)


# Backward-compatible alias for earlier callers/tests
AskResult = AssistantResponse


def _update_context(
    prev: ConversationContext | None, exec_res: ExecutionResult
) -> ConversationContext:
    """Update conversation memory after a successful analytical query."""
    ctx = ConversationContext(**prev.__dict__) if prev else ConversationContext()
    plan = exec_res.plan
    if plan.status != "ok" or exec_res.table is None or len(exec_res.table) == 0:
        return ctx

    ctx.last_question = plan.raw_question
    if plan.metrics:
        ctx.last_metrics = list(plan.metrics)
    if plan.dimensions:
        ctx.last_dimensions = list(plan.dimensions)
    if plan.cities:
        ctx.last_cities = list(plan.cities)
    if plan.stores:
        ctx.last_stores = list(plan.stores)
    if plan.day_part:
        ctx.last_day_part = plan.day_part
    if plan.time_scope:
        ctx.last_time_scope = plan.time_scope
    ctx.last_special_handler = plan.special_handler
    if plan.special_handler != "explain_previous":
        ctx.last_sql = exec_res.sql
        ctx.last_methodology = exec_res.methodology
        ctx.last_applied_filters = exec_res.applied_filters_text
        ctx.last_row_count = exec_res.row_count_used

    # Capture top entity for pronoun follow-ups ("What about its profitability?", "Compare it with Mumbai")
    if plan.dimensions and plan.dimensions[0] in {"city", "store"} and len(exec_res.table) >= 1:
        dim0 = plan.dimensions[0]
        if dim0 in exec_res.table.columns:
            ctx.last_top_entity = str(exec_res.table.iloc[0][dim0])
            ctx.last_top_entity_dim = dim0
    elif plan.cities and len(plan.cities) == 1:
        ctx.last_top_entity = plan.cities[0]
        ctx.last_top_entity_dim = "city"
    elif plan.stores and len(plan.stores) == 1:
        ctx.last_top_entity = plan.stores[0]
        ctx.last_top_entity_dim = "store"
    return ctx


def ask_assistant(
    question: str,
    cleaned_orders: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
    dq_summary: pd.DataFrame,
    city_filter: list[str] | None = None,
    date_range: tuple[Any, Any] | None = None,
    context: ConversationContext | None = None,
) -> AssistantResponse:
    """Run full NLU -> QueryPlan -> Safe Execution -> Explanation -> Auto Chart pipeline."""
    llm_stat = get_llm_status()
    engine_mode = llm_stat["label"]

    plan = parse_question(question, context=context)
    # Optional LLM fallback ONLY for ambiguous natural-language queries when API key is set
    if plan.status == "ambiguous" and llm_stat["enabled"]:
        llm_plan = llm_plan_question(question)
        if llm_plan is not None:
            plan = llm_plan

    exec_res = execute_query_plan(
        plan=plan,
        cleaned_orders=cleaned_orders,
        experiment_assignment=experiment_assignment,
        dq_summary=dq_summary,
        sidebar_cities=city_filter,
        sidebar_dates=date_range,
        context=context,
    )
    headline, explanation, kpis = generate_answer(exec_res)

    # Optional grounded LLM narrative polish (strictly numeric-checked)
    if llm_stat["enabled"] and plan.status == "ok" and exec_res.table is not None and plan.special_handler != "explain_previous":
        facts = {
            "row_count": exec_res.row_count_used,
            "kpis": kpis,
            "top_rows": exec_res.table.head(5).to_dict(orient="records"),
        }
        polished = llm_polish_explanation(question, headline, explanation, facts)
        if polished:
            explanation = polished

    chart = build_auto_chart(exec_res)
    analyst_sections = build_analyst_sections(exec_res, headline, explanation)
    new_ctx = _update_context(context, exec_res)
    if plan.status == "ok" and plan.special_handler != "explain_previous":
        new_ctx.last_headline = headline
    answered = plan.status == "ok" and exec_res.table is not None and len(exec_res.table) > 0

    return AssistantResponse(
        question=question,
        status=plan.status if exec_res.table is not None or plan.status != "ok" else "no_data",
        intent=plan.intent,
        headline=headline,
        explanation=explanation,
        answer_markdown=f"{headline}\n\n{explanation}",
        kpis=kpis,
        table=exec_res.table,
        chart=chart,
        sql_snippet=exec_res.sql,
        methodology=exec_res.methodology,
        applied_filters=exec_res.applied_filters_text,
        row_count_used=exec_res.row_count_used,
        plan=plan,
        updated_context=new_ctx,
        suggested_questions=plan.suggested_questions,
        answered=answered,
        engine_mode=engine_mode,
        analyst_sections=analyst_sections,
    )


def answer_question(
    question: str,
    cleaned_orders: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
    dq_summary: pd.DataFrame,
    full_cleaned_orders: pd.DataFrame | None = None,
    city_filter: list[str] | None = None,
    date_range: tuple[Any, Any] | None = None,
) -> AssistantResponse:
    """Backward-compatible wrapper around `ask_assistant()`."""
    return ask_assistant(
        question=question,
        cleaned_orders=cleaned_orders,
        experiment_assignment=experiment_assignment,
        dq_summary=dq_summary,
        city_filter=city_filter,
        date_range=date_range,
    )
