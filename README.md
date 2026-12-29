# AI Lead Research & Qualification Pipeline

A flagship B2B lead qualification service built with **FastAPI**, **Pydantic v2**, and **SQLite**. It runs traceable deterministic tools, grades every prospect across a **6-parameter weighted rubric (0–100 + Grade A–D)**, flags disqualification risks, recommends the best outreach channel, and tracks token/latency/cost telemetry.

## 6-Parameter Grading Rubric (100 Points)

| Parameter | Weight | What It Evaluates |
| :--- | :---: | :--- |
| **ICP & Signal Alignment** | 0–25 | Core domain cues (`B2B SaaS`, `Customer Support`, `AI / Automation`, `Sales & Outbound`, `Data & Analytics`) |
| **Company Size Fit** | 0–20 | Growth (`20–200` = 20), Mid-Market (`201–1000` = 18), Enterprise (`14`), Startup (`7`) |
| **Pain & Urgency** | 0–20 | Operational pain cues (`manual`, `bottleneck`, `backlog`, `high volume`, `churn`, `cost`, `slow`) |
| **Buying Readiness** | 0–15 | Active timing cues (`series a/b`, `funded`, `expanding`, `looking to`, `automate`, `reduce`) |
| **Data Confidence** | 0–10 | Profile completeness (valid URL, explicit headcount, descriptive context length) |
| **Geo & Bilingual Fit** | 0–10 | MENA/Arabic/bilingual match (`10`), global market (`6`), local/unspecified (`3`) |

Outputs also include: `grade` (`A`/`B`/`C`/`D`), `disqualification_risks`, `recommended_channel`, `next_best_action`, `suggested_subject_line`, and `tool_trace`.

## Architecture

```mermaid
flowchart LR
    UI[Pipeline Board UI] --> API[FastAPI /api/leads/qualify]
    API --> T1[Tool: detect_tech_signals]
    API --> T2[Tool: estimate_company_size]
    API --> T3[Tool: calculate_icp_score 6-Param]
    T1 & T2 & T3 --> LLM[Pydantic LeadQualification JSON]
    LLM --> DB[(SQLite: leads + tool_trace)]
    DB --> UI
```

## Quickstart

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

uvicorn app.main:app --reload --port 8001
pytest -v
```

## Trade-offs & Next Steps

- **SQLite vs. PostgreSQL**: SQLite keeps local setup zero-friction; swap `app/db.py` to **Supabase/Postgres** for multi-user deployment.
- **Input Enrichment**: Qualifies pasted notes/descriptions; adding an async URL fetcher would automate website research.
