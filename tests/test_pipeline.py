"""Pytest suite for the AI Lead Research & Qualification Pipeline."""
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import LeadInput
from app.tools import calculate_icp_score, detect_tech_signals, estimate_company_size

client = TestClient(app)


def test_detect_tech_signals():
    res = detect_tech_signals("B2B SaaS customer support platform with AI automation for MENA teams")
    assert "B2B SaaS" in res["signals"]
    assert "Customer Support" in res["signals"]
    assert "AI / Automation" in res["signals"]
    assert "MENA / Multilingual" in res["signals"]


def test_estimate_company_size():
    res = estimate_company_size("We are a scaling company with 120 employees.")
    assert res["explicit_headcount"] == 120
    assert "Growth" in res["estimated_band"]


def test_calculate_icp_score_hot_vs_cold():
    hot = calculate_icp_score(["B2B SaaS", "Customer Support", "AI / Automation"], "Growth (20-200)", "manual high volume backlog")
    cold = calculate_icp_score([], "Startup (1-19)", "local neighborhood store")
    assert hot["priority_tier"] == "Hot"
    assert hot["fit_score"] >= 75
    assert cold["priority_tier"] == "Cold"
    assert cold["fit_score"] < 50


def test_qualify_and_delete_api():
    resp = client.post(
        "/api/leads/qualify",
        json={
            "company_name": "TestCloud AI",
            "website": "https://testcloud.example.com",
            "description": "Fast-growing B2B SaaS with 80 employees automating customer support tickets with AI workflows and reducing manual bottlenecks.",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["qualification"]["priority_tier"] == "Hot"
    assert len(data["tool_trace"]) == 3

    lead_id = data["id"]
    del_resp = client.delete(f"/api/leads/{lead_id}")
    assert del_resp.status_code == 200
