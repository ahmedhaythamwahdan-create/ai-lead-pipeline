"""Pytest suite for the multi-parameter AI Lead Research & Qualification Pipeline."""
from fastapi.testclient import TestClient

from app.main import app
from app.researcher import extract_research_from_html, is_safe_public_url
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


def test_calculate_icp_score_six_parameters_sum_to_total():
    hot = calculate_icp_score(
        ["B2B SaaS", "Customer Support", "AI / Automation", "MENA / Multilingual"],
        "Growth (20-200)",
        "Fast-growing platform with 85 employees facing manual high volume backlog and looking to automate.",
        website="https://example.com",
        explicit_headcount=85,
    )
    assert len(hot["score_breakdown"]) == 6
    assert sum(p["score"] for p in hot["score_breakdown"]) == hot["fit_score"]
    assert hot["priority_tier"] == "Hot"
    assert hot["grade"] == "A"
    assert hot["recommended_channel"] == "LinkedIn + Cold Email"

    cold = calculate_icp_score([], "Startup (1-19)", "local bakery selling bread", website="")
    assert cold["priority_tier"] == "Cold"
    assert cold["grade"] == "D"
    assert len(cold["disqualification_risks"]) >= 3


def test_qualify_and_delete_api():
    resp = client.post(
        "/api/leads/qualify",
        json={
            "company_name": "TestCloud AI",
            "website": "https://testcloud.example.com",
            "description": "Fast-growing B2B SaaS with 80 employees automating customer support tickets with AI workflows and reducing manual bottlenecks in MENA.",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    q = data["qualification"]
    assert q["priority_tier"] == "Hot"
    assert q["grade"] == "A"
    assert len(q["score_breakdown"]) == 6
    assert len(data["tool_trace"]) == 3

    lead_id = data["id"]
    del_resp = client.delete(f"/api/leads/{lead_id}")
    assert del_resp.status_code == 200


def test_ssrf_guard_blocks_localhost_and_private_ips():
    ok, _ = is_safe_public_url("http://127.0.0.1:8000/admin")
    assert ok is False
    ok_local, _ = is_safe_public_url("http://localhost:8080")
    assert ok_local is False
    ok_scheme, _ = is_safe_public_url("file:///etc/passwd")
    assert ok_scheme is False


def test_extract_research_from_html_finds_socials_intent_and_people():
    home_html = """
    <html>
      <head>
        <title>Acme Support Cloud | AI Helpdesk</title>
        <meta name="description" content="B2B SaaS platform automating customer support with AI agents." />
        <script src="https://widget.intercom.io/widget/abc"></script>
      </head>
      <body>
        <a href="https://www.linkedin.com/company/acme-support">LinkedIn</a>
        <a href="https://x.com/acmesupport">X</a>
        <p>We're hiring! Book a demo today to automate ticket volume.</p>
      </body>
    </html>
    """
    team_html = """
    <html><body>
      <p>Sara Mansour — CEO</p>
      <p>Karim Adel - Head of Sales</p>
      <script type="application/ld+json">
        {"@type": "Person", "name": "Omar Hassan", "jobTitle": "CTO"}
      </script>
    </body></html>
    """
    dossier = extract_research_from_html(
        "https://acmesupport.example.com",
        {
            "https://acmesupport.example.com": home_html,
            "https://acmesupport.example.com/team": team_html,
        },
    )
    assert dossier["company_name"] == "Acme Support Cloud"
    assert "linkedin" in dossier["social_links"]
    assert "x" in dossier["social_links"]
    assert "Intercom" in dossier["tech_stack"]
    assert any("Hiring signal" in item for item in dossier["buying_intent_evidence"])
    names = {p["name"] for p in dossier["decision_makers"]}
    assert {"Sara Mansour", "Karim Adel", "Omar Hassan"}.issubset(names)
    assert "linkedin_decision_makers" in dossier["search_links"]
