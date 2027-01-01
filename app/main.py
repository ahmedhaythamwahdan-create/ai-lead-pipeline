"""FastAPI backend for the AI Lead Research & Qualification Pipeline."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.db import delete_lead, init_db, list_leads, save_lead
from app.pipeline import qualify_lead
from app.researcher import research_company_url
from app.security import guard
from app.schemas import LeadInput, LeadRecord, ResearchDossier, ResearchRequest

BASE_DIR = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="AI Lead Research & Qualification Pipeline",
    version="1.0.0",
    description="Website research and lead scoring, with traces stored in SQLite.",
    lifespan=lifespan,
)


app.middleware("http")(guard)


@app.get("/", include_in_schema=False)
def serve_ui() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    leads = list_leads()
    return {"status": "ok", "total_leads": len(leads)}


@app.get("/api/leads", response_model=list[LeadRecord])
def get_leads() -> list[LeadRecord]:
    return list_leads()


@app.post("/api/leads/qualify", response_model=LeadRecord)
def qualify_and_save(lead: LeadInput) -> LeadRecord:
    qualification, trace, metrics = qualify_lead(lead)
    return save_lead(
        company_name=lead.company_name,
        website=lead.website,
        description=lead.description,
        qualification=qualification,
        tool_trace=trace,
        **metrics,
    )


@app.post("/api/leads/research", response_model=LeadRecord)
def research_and_qualify(req: ResearchRequest) -> LeadRecord:
    """Fetch public company pages, build a research dossier, grade with 6 parameters, and save."""
    try:
        dossier_dict = research_company_url(req.website, company_name=req.company_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    dossier = ResearchDossier(**dossier_dict)
    combined_desc = " ".join(
        part for part in [
            dossier.summary,
            " ".join(dossier.tech_stack),
            " ".join(dossier.buying_intent_evidence),
            req.notes.strip(),
        ] if part
    )
    if len(combined_desc.strip()) < 10:
        combined_desc = f"Public website research for {dossier.company_name} ({dossier.domain})."

    lead = LeadInput(
        company_name=(dossier.company_name.strip() if len(dossier.company_name.strip()) >= 2 else dossier.domain)[:120],
        website=dossier.website[:200],
        description=combined_desc[:2000],
    )
    qualification, trace, metrics = qualify_lead(lead)
    qualification.research_dossier = dossier
    return save_lead(
        company_name=lead.company_name,
        website=lead.website,
        description=lead.description,
        qualification=qualification,
        tool_trace=trace,
        **metrics,
    )


@app.post("/api/leads/seed")
def seed_sample_leads() -> dict[str, Any]:
    samples = json.loads((BASE_DIR / "sample_leads.json").read_text(encoding="utf-8"))
    created: list[LeadRecord] = []
    for raw in samples:
        lead = LeadInput(**raw)
        qualification, trace, metrics = qualify_lead(lead)
        created.append(
            save_lead(
                company_name=lead.company_name,
                website=lead.website,
                description=lead.description,
                qualification=qualification,
                tool_trace=trace,
                **metrics,
            )
        )
    return {"seeded": len(created)}


@app.delete("/api/leads/{lead_id}")
def remove_lead(lead_id: int) -> dict[str, Any]:
    if not delete_lead(lead_id):
        raise HTTPException(status_code=404, detail="Lead not found")
    return {"deleted": lead_id}
