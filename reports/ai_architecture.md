# Zippto Night Owl — Gen AI & Open-Ended BI Architecture

## 1. End-to-End Request Pipeline

```text
User Question (Plain English)
        │
        ▼
[src/nlq/question_parser.py]   Semantic NLU + typo/alias resolution + follow-up context
        │                        (blocks destructive SQL & invalid dates)
        ▼
[src/nlq/llm_adapter.py]       Optional OpenAI / Gemini JSON planner (only if API key set
        │                        & deterministic parser returned ambiguous)
        ▼
[src/nlq/query_planner.py]     Validated QueryPlan dataclass (allowlisted metrics,
        │                        dimensions, filters, sorting, limits, scenarios)
        ▼
[src/nlq/query_executor.py]    Schema-validated Pandas execution + parameterized
        │                        read-only PostgreSQL 14+ SQL generation
        ▼
[src/nlq/answer_generator.py]  Direct answer, KPIs, comparison/gap, & optional
        │                        numeric-verified LLM explanation polish
        ▼
[src/nlq/visualization_engine.py] Smart Plotly chart selection + CSV export
```

## 2. Responsible Gen AI Safeguards
1. **Zero API Key Required:** Deterministic engine handles open-ended questions locally with exact calculations. Live mode badge displays `LLM-Assisted (OpenAI)`, `LLM-Assisted (Gemini)`, or `Deterministic Engine (No API Key Configured)`.
2. **Schema Allowlisting:** Only inspected columns in `ALLOWED_TABLES`, 25 registered metrics in `METRIC_CATALOG`, and 14 dimensions in `DIMENSION_CATALOG` can be queried.
3. **Read-Only SQL Security:** Raw user text is never executed as SQL. `validate_sql_safety()` rejects `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `GRANT`, `REVOKE`, `COPY`, and multi-statement payloads.
4. **Anti-Hallucination Numeric Check:** When an LLM is configured to polish narrative explanations, `llm_polish_explanation()` rejects any generated text containing unexpected multi-digit numbers not present in the verified computed facts JSON.
5. **Filter Transparency:** Overrides of sidebar City/Date filters (e.g., `"all cities"`, `"all 16 weeks"`, global data-quality audit, or 4-week forecast) are explicitly disclosed in every answer.
6. **Explain the Numbers:** Every turn persists its exact SQL, methodology, row count, and filters inside `ConversationContext`, enabling follow-ups like *"How did you calculate this?"* or *"Which records were included?"*.
7. **Privacy Protection:** Customer IDs are anonymized (`C000000`–`C041999`); PII (emails, phones, addresses) does not exist in the dataset and is blocked by `MISSING_DATA_CONCEPTS`.

## 3. Parquet Performance Optimization
| Dataset | CSV Size | Parquet Size | Reduction | CSV Read | Parquet Read | Speedup |
|---|---:|---:|---:|---:|---:|---:|
| `cleaned_orders` | 116.8 MB | **19.6 MB** | **83.2%** | 5.79 s | **1.61 s** | **3.6×** |
| `cleaned_all_statuses` | 85.5 MB | **11.2 MB** | **86.9%** | 4.96 s | **0.80 s** | **6.2×** |
| `refunds` | 2.3 MB | **0.8 MB** | **66.0%** | 0.14 s | **0.07 s** | **2.0×** |

Regenerate anytime via `python -m src.export_parquet`.
