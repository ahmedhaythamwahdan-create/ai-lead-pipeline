"""Lead qualification pipeline combining deterministic tools with structured LLM output."""
from __future__ import annotations

import json
import os
import time

import httpx
from pydantic import ValidationError

from app.schemas import LeadInput, LeadQualification, ScoreParameter, ToolCallTrace
from app.tools import calculate_icp_score, detect_tech_signals, estimate_company_size

MODEL_PRICING_PER_1K = {
    "local": (0.0, 0.0),
    "gpt-4o-mini": (0.00015, 0.0006),
    "gemini-2.0-flash": (0.0001, 0.0004),
}


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _local_structured_synthesis(
    lead: LeadInput,
    signals_res: dict,
    size_res: dict,
    score_res: dict,
) -> LeadQualification:
    signals = signals_res["signals"]
    pain_hits = score_res["pain_keywords_found"]
    pain_points: list[str] = []

    if "Customer Support" in signals:
        pain_points.append("High support ticket volume requiring faster triage and bilingual coverage.")
    if "Sales & Outbound" in signals:
        pain_points.append("Manual prospect research and CRM hygiene slowing outbound velocity.")
    if "manual" in pain_hits or "bottleneck" in pain_hits:
        pain_points.append("Manual workflows creating operational bottlenecks as volume scales.")
    if "cost" in pain_hits or "churn" in pain_hits:
        pain_points.append("Retention and unit-cost pressure driving demand for measurable automation.")
    if not pain_points:
        pain_points.append("Opportunity to evaluate workflow automation and structured data enrichment.")

    primary_signal = signals[0] if signals else "workflow automation"
    return LeadQualification(
        fit_score=score_res["fit_score"],
        priority_tier=score_res["priority_tier"],
        grade=score_res["grade"],
        company_size_estimate=size_res["estimated_band"],
        detected_signals=signals,
        pain_points=pain_points,
        score_breakdown=[ScoreParameter(**p) for p in score_res["score_breakdown"]],
        disqualification_risks=score_res["disqualification_risks"],
        recommended_channel=score_res["recommended_channel"],
        next_best_action=score_res["next_best_action"],
        recommended_outreach_angle=(
            f"Lead with a concise ROI case study around {primary_signal.lower()} and offer a 15-minute workflow audit."
        ),
        suggested_subject_line=f"Quick idea for {lead.company_name}'s {primary_signal.lower()} workflow",
        reasoning=(
            f"Grade {score_res['grade']} ({score_res['fit_score']}/100): matched {len(signals)} signal(s), "
            f"size '{size_res['estimated_band']}', {len(pain_hits)} pain cue(s), "
            f"{len(score_res['readiness_signals_found'])} buying readiness cue(s)."
        ),
    )


def qualify_lead(lead: LeadInput) -> tuple[LeadQualification, list[ToolCallTrace], dict]:
    """Execute tool calls, produce validated LeadQualification JSON, and return telemetry."""
    start = time.perf_counter()

    # Step 1: Deterministic tool calls (traceable in UI and logs)
    signals_res = detect_tech_signals(lead.description, lead.website)
    size_res = estimate_company_size(lead.description)
    score_res = calculate_icp_score(
        signals=signals_res["signals"],
        size_band=size_res["estimated_band"],
        description=lead.description,
        website=lead.website,
        explicit_headcount=size_res["explicit_headcount"],
    )

    tool_trace = [
        ToolCallTrace(
            tool_name="detect_tech_signals",
            arguments={"description": lead.description[:120], "website": lead.website},
            result=signals_res,
        ),
        ToolCallTrace(
            tool_name="estimate_company_size",
            arguments={"description": lead.description[:120]},
            result=size_res,
        ),
        ToolCallTrace(
            tool_name="calculate_icp_score",
            arguments={"signals": signals_res["signals"], "size_band": size_res["estimated_band"]},
            result={
                "fit_score": score_res["fit_score"],
                "grade": score_res["grade"],
                "priority_tier": score_res["priority_tier"],
                "parameters": len(score_res["score_breakdown"]),
                "risks": len(score_res["disqualification_risks"]),
            },
        ),
    ]

    provider = os.getenv("LLM_PROVIDER", "local").lower()
    openai_key = os.getenv("OPENAI_API_KEY", "")
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    prompt = json.dumps(
        {
            "company": lead.company_name,
            "website": lead.website,
            "description": lead.description,
            "target_icp": lead.target_icp,
            "tool_results": {
                "signals": signals_res,
                "size": size_res,
                "score": score_res,
            },
            "schema": LeadQualification.model_json_schema(),
        },
        indent=2,
    )

    qualification: LeadQualification | None = None
    prompt_tokens = _estimate_tokens(prompt)
    completion_tokens = 0
    used_provider = "local"
    used_model = "local"

    # Step 2: Optional LLM structured output with Pydantic validation & safe fallback
    if provider == "openai" and openai_key:
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": openai_model,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                    "messages": [
                        {
                            "role": "system",
                            "content": "Return ONLY a valid JSON object matching the provided LeadQualification schema.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=25.0,
            )
            resp.raise_for_status()
            data = resp.json()
            raw_json = data["choices"][0]["message"]["content"]
            qualification = LeadQualification.model_validate_json(raw_json)
            usage = data.get("usage", {})
            prompt_tokens = usage.get("prompt_tokens", prompt_tokens)
            completion_tokens = usage.get("completion_tokens", _estimate_tokens(raw_json))
            used_provider = "openai"
            used_model = openai_model
        except (httpx.HTTPError, ValidationError, KeyError, ValueError):
            qualification = None

    if qualification is None:
        qualification = _local_structured_synthesis(lead, signals_res, size_res, score_res)
        completion_tokens = _estimate_tokens(qualification.model_dump_json())

    in_price, out_price = MODEL_PRICING_PER_1K.get(used_model, (0.0, 0.0))
    est_cost = round((prompt_tokens / 1000) * in_price + (completion_tokens / 1000) * out_price, 6)
    latency_ms = int((time.perf_counter() - start) * 1000)

    metrics = {
        "provider": used_provider,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": est_cost,
        "latency_ms": latency_ms,
    }
    return qualification, tool_trace, metrics
