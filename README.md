# AI Lead Research & Qualification Pipeline

Give it a company website or a description. It reads the public pages, scores the lead out of 100 across six parameters (grade A to D), flags risks and suggests an outreach angle.

## How scoring works

| Mode | Setting | What it does |
| :--- | :--- | :--- |
| Rules (default) | `LLM_PROVIDER=local` | Keyword matching. Fast and free, but it only recognises the words in its lists, so it misses leads described differently. |
| Model | `LLM_PROVIDER=gemini` or `openai` | The model judges fit, pain and buying readiness against your target profile. Code adds up the score. |

If a model call fails, the result says so and falls back to rules. Model mode has been tested against mocked responses only; its accuracy has not been measured yet.

## Security

- Website fetching blocks non-public addresses on every redirect hop and connects to the address it checked.
- All crawled text is escaped before it is shown.
- Set `APP_PASSWORD` before exposing the app. Writes are limited to 20 a minute per client.

## Public URL Researcher (`app/researcher.py`)

Calling `POST /api/leads/research` safely crawls public pages (`/`, `/about`, `/about-us`, `/team`, `/leadership`, `/careers`) and extracts:
- **Company Summary:** `<title>`, meta description, and cleaned visible text
- **Social Links:** `LinkedIn`, `X/Twitter`, `YouTube`, `GitHub`, and `Instagram` profile URLs
- **Tech Stack Clues:** `HubSpot`, `Salesforce`, `Intercom`, `Zendesk`, `Shopify`, `Stripe`, `Arabic / RTL`
- **Public Buying-Intent Evidence:** Snippets matching hiring roles, AI/automation initiatives, funding/growth, *"Book a demo"*, and support load
- **Public Decision Makers:** Leadership names & roles published in `schema.org` JSON-LD (`Person`) or `/team`/`/about` text
- **SSRF Protection:** see Security above

### Social Media Scraping & Compliance Note

This project intentionally does **not** log into LinkedIn, X, or Instagram behind login walls, scrape private feeds, or bypass anti-bot/CAPTCHA checks — and it **never fabricates decision-maker names**. Instead, it follows compliant B2B enrichment practices:
1. Extracts only **publicly available HTML** directly from the company's own website.
2. Generates **one-click Google X-Ray search links** for LinkedIn decision makers, public social intent posts, and funding/hiring news.
3. Supports an optional **`TAVILY_API_KEY`** in `.env` for live third-party web search results.

## 6-Parameter Grading Rubric (100 Points)

| Parameter | Weight | What It Evaluates |
| :--- | :---: | :--- |
| **ICP & Signal Alignment** | 0–25 | Core domain cues (`B2B SaaS`, `Customer Support`, `AI / Automation`, `Sales & Outbound`, `Data & Analytics`) |
| **Company Size Fit** | 0–20 | Growth (`20–200` = 20), Mid-Market (`201–1000` = 18), Enterprise (`14`), Startup (`7`) |
| **Pain & Urgency** | 0–20 | Operational pain cues (`manual`, `bottleneck`, `backlog`, `high volume`, `churn`, `cost`, `slow`) |
| **Buying Readiness** | 0–15 | Active timing cues (`series a/b`, `funded`, `expanding`, `looking to`, `automate`, `reduce`) |
| **Data Confidence** | 0–10 | Profile completeness (valid URL, explicit headcount, descriptive context length) |
| **Geo & Bilingual Fit** | 0–10 | MENA/Arabic/bilingual match (`10`), global market (`6`), local/unspecified (`3`) |

## Architecture

```mermaid
flowchart LR
    URL[Company URL / Notes] --> R[app/researcher.py + SSRF Guard]
    R --> T1[Tool: detect_tech_signals]
    R --> T2[Tool: estimate_company_size]
    R --> T3[Tool: calculate_icp_score 6-Param]
    T1 & T2 & T3 --> LLM[Pydantic LeadQualification JSON]
    LLM --> DB[(SQLite: leads + dossier + trace)]
    DB --> UI[Pipeline Board + X-Ray Links]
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
