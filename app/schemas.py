"""Strict Pydantic schemas for multi-parameter lead qualification and tool-call traces."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class LeadInput(BaseModel):
    company_name: str = Field(..., min_length=2, max_length=120)
    website: str = Field(default="", max_length=200)
    description: str = Field(..., min_length=10, max_length=2000)
    target_icp: str = Field(
        default="B2B SaaS or services company (20-500 employees) needing AI automation or support efficiency",
        max_length=500,
    )


class ToolCallTrace(BaseModel):
    tool_name: str
    arguments: dict
    result: dict


class ScoreParameter(BaseModel):
    name: str
    score: int = Field(..., ge=0)
    max_score: int = Field(..., gt=0)
    rationale: str


class ResearchRequest(BaseModel):
    website: str = Field(..., min_length=4, max_length=300)
    company_name: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)


class DecisionMaker(BaseModel):
    name: str
    position: str
    source: str


class ResearchDossier(BaseModel):
    company_name: str
    website: str
    domain: str
    pages_scanned: list[str]
    summary: str
    social_links: dict[str, str]
    tech_stack: list[str]
    buying_intent_evidence: list[str]
    decision_makers: list[DecisionMaker]
    search_links: dict[str, str]
    web_search_highlights: list[str] = Field(default_factory=list)
    external_search_mode: str = "xray-links-only"


class LeadQualification(BaseModel):
    fit_score: int = Field(..., ge=0, le=100, description="Weighted composite ICP fit score (0-100)")
    priority_tier: Literal["Hot", "Warm", "Cold"]
    grade: Literal["A", "B", "C", "D"]
    company_size_estimate: str
    detected_signals: list[str]
    pain_points: list[str]
    score_breakdown: list[ScoreParameter]
    disqualification_risks: list[str]
    recommended_channel: Literal["LinkedIn + Cold Email", "Cold Email", "Low-Touch Nurture"]
    next_best_action: str
    recommended_outreach_angle: str
    suggested_subject_line: str
    reasoning: str
    research_dossier: ResearchDossier | None = None


class LeadRecord(BaseModel):
    id: int
    company_name: str
    website: str
    description: str
    qualification: LeadQualification
    tool_trace: list[ToolCallTrace]
    provider: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    latency_ms: int
    created_at: str
