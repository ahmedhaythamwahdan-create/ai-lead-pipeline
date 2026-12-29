"""Strict Pydantic schemas for structured LLM outputs and tool-call traces."""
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


class LeadQualification(BaseModel):
    fit_score: int = Field(..., ge=0, le=100, description="ICP fit score from 0 to 100")
    priority_tier: Literal["Hot", "Warm", "Cold"]
    company_size_estimate: str
    detected_signals: list[str]
    pain_points: list[str]
    recommended_outreach_angle: str
    suggested_subject_line: str
    reasoning: str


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
