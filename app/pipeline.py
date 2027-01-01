"""Lead qualification: keyword rules by default, model judgement when a provider is configured."""
from __future__ import annotations

import os
import time

import httpx
from pydantic import ValidationError

from app.llm import DEFAULT_MODELS, Judgement, judge
from app.schemas import LeadInput, LeadQualification, ScoreParameter, ToolCallTrace
from app.tools import calculate_icp_score, detect_tech_signals, estimate_company_size, grade_score

# USD per 1K tokens (input, output). Models not listed are recorded as 0.
MODEL_PRICING_PER_1K = {"gpt-4o-mini": (0.00015, 0.0006)}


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


def _apply_judgement(base: LeadQualification, verdict: Judgement) -> LeadQualification:
    judged = {
        "ICP & Signal Alignment": (verdict.icp_fit, verdict.icp_reason),
        "Pain & Urgency": (verdict.pain, verdict.pain_reason),
        "Buying Readiness": (verdict.readiness, verdict.readiness_reason),
    }
    breakdown = [
        ScoreParameter(name=p.name, score=judged[p.name][0], max_score=p.max_score, rationale=judged[p.name][1])
        if p.name in judged else p
        for p in base.score_breakdown
    ]
    score, tier, grade, channel, next_action = grade_score(sum(p.score for p in breakdown))
    return base.model_copy(update={
        "fit_score": score,
        "priority_tier": tier,
        "grade": grade,
        "recommended_channel": channel,
        "next_best_action": next_action,
        "score_breakdown": breakdown,
        "pain_points": verdict.pain_points,
        "recommended_outreach_angle": verdict.outreach_angle,
        "suggested_subject_line": verdict.subject_line,
        "disqualification_risks": [],
        "reasoning": f"Grade {grade} ({score}/100): {verdict.icp_reason}",
    })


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
    qualification = _local_structured_synthesis(lead, signals_res, size_res, score_res)
    used_provider, used_model = "rules", "rules"
    prompt_tokens = completion_tokens = 0

    # Step 2: with a model configured, it judges fit, pain and readiness; code does the arithmetic.
    if provider in DEFAULT_MODELS:
        try:
            verdict, used_model, prompt_tokens, completion_tokens = judge(
                provider,
                {
                    "company": lead.company_name,
                    "website": lead.website,
                    "description": lead.description,
                    "target_customer_profile": lead.target_icp,
                },
            )
            qualification = _apply_judgement(qualification, verdict)
            used_provider = provider
        except (httpx.HTTPError, RuntimeError, ValidationError, KeyError, IndexError, ValueError) as exc:
            # Never present a rules result as a model result.
            used_provider = f"rules ({provider} failed: {exc.__class__.__name__})"
            used_model = "rules"
            qualification.disqualification_risks.append(
                f"The {provider} call failed, so this score uses keyword rules only."
            )

    price = MODEL_PRICING_PER_1K.get(used_model)
    est_cost = round((prompt_tokens * price[0] + completion_tokens * price[1]) / 1000, 6) if price else 0.0
    latency_ms = int((time.perf_counter() - start) * 1000)

    metrics = {
        "provider": used_provider,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": est_cost,
        "latency_ms": latency_ms,
    }
    return qualification, tool_trace, metrics
