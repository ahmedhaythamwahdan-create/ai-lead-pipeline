import httpx
import pytest

from app import net, pipeline
from app.llm import Judgement
from app.schemas import LeadInput
from app.tools import detect_tech_signals, evaluate_buying_readiness


def _fake_dns(monkeypatch, table):
    monkeypatch.setattr(net.socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", (table.get(host, host), 0))])


def test_redirect_to_private_address_is_blocked(monkeypatch):
    _fake_dns(monkeypatch, {"public.example": "93.184.216.34"})
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(net.UnsafeURL):
            net.safe_get(client, "http://public.example/", 1000)
    assert seen == ["93.184.216.34"]  # connected to the checked address, never to 127.0.0.1


@pytest.mark.parametrize("ip", ["10.0.0.1", "100.64.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"])
def test_non_public_addresses_are_blocked(monkeypatch, ip):
    _fake_dns(monkeypatch, {"bad.example": ip})
    with pytest.raises(net.UnsafeURL):
        net.resolve_public("http://bad.example")


def test_negated_words_do_not_count():
    text = "We have no manual processes and we are not looking to automate. No sales team."
    assert detect_tech_signals(text)["signals"] == []
    hits = evaluate_buying_readiness(text)
    assert hits["pain_keywords"] == [] and hits["readiness_signals"] == []


def test_model_judgement_drives_the_score(monkeypatch):
    verdict = Judgement(icp_fit=1, pain=0, readiness=0, icp_reason="bakery", pain_reason="none",
                        readiness_reason="none", pain_points=[], outreach_angle="-", subject_line="-")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr(pipeline, "judge", lambda *_: (verdict, "test-model", 10, 5))
    result, _, metrics = pipeline.qualify_lead(LeadInput(company_name="Bakery", description="A small bakery."))
    assert result.grade == "D" and result.fit_score == sum(p.score for p in result.score_breakdown)
    assert metrics["provider"] == "gemini"


def test_failed_model_call_is_reported(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    result, _, metrics = pipeline.qualify_lead(LeadInput(company_name="Acme", description="A small bakery."))
    assert "failed" in metrics["provider"]
    assert any("keyword rules" in risk for risk in result.disqualification_risks)


def test_password(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    client = TestClient(app)
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/leads", auth=("me", "s3cret")).status_code == 200
    assert client.get("/api/health").status_code == 200
