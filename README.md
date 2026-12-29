# AI Lead Research & Qualification Pipeline

A B2B lead research and qualification service built with **FastAPI**, **Pydantic v2**, and **SQLite**. It runs traceable deterministic tools, enforces strict structured JSON outputs with safe fallback validation, persists leads sorted by ICP fit score, and tracks latency and estimated token cost per prospect.

## Architecture

```mermaid
flowchart LR
    UI[B2B Dashboard UI] --> API[FastAPI /api/leads/qualify]
    API --> T1[Tool: detect_tech_signals]
    API --> T2[Tool: estimate_company_size]
    API --> T3[Tool: calculate_icp_score]
    T1 & T2 & T3 --> LLM[Structured Output: Pydantic Schema]
    LLM --> DB[(SQLite: leads + tool_trace)]
    DB --> UI
```

## Key AI Engineering Features

- **Structured LLM Outputs (Pydantic v2)**: Guarantees valid `LeadQualification` JSON (`fit_score`, `priority_tier`, `pain_points`, `recommended_outreach_angle`, `suggested_subject_line`).
- **Traceable Tool Calling**: Every tool execution (`detect_tech_signals`, `estimate_company_size`, `calculate_icp_score`) is saved and inspectable directly in the UI.
- **Persistence & Observability**: SQLite storage with per-lead latency, token counts, provider label, and estimated USD cost.
- **One-Click Demo Data**: Seed 5 realistic B2B prospects with `Seed 5 Sample Leads`.
- **Optional Live LLM**: Works out of the box locally; set `LLM_PROVIDER=openai` and `OPENAI_API_KEY` in `.env` for live model synthesis with automatic fallback on validation/network error.

## Quickstart

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Run dashboard & API (http://localhost:8001)
uvicorn app.main:app --reload --port 8001

# Run tests
pytest -v
```

## Trade-offs & Next Steps

- **SQLite vs. PostgreSQL**: SQLite keeps the demo zero-setup; swap `app/db.py` to **Supabase/Postgres** for multi-user deployment.
- **Input Enrichment**: Currently qualifies pasted notes/descriptions; adding a safe URL fetcher and rate-limited queue would automate website research.
