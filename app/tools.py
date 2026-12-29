"""Deterministic tool functions executed during lead qualification."""
from __future__ import annotations

import re

SIGNAL_KEYWORDS = {
    "AI / Automation": ["ai", "llm", "chatbot", "automation", "workflow", "copilot", "agent"],
    "Customer Support": ["support", "ticket", "helpdesk", "customer service", "zendesk", "intercom", "retention"],
    "B2B SaaS": ["saas", "subscription", "enterprise", "platform", "cloud", "api", "b2b"],
    "Sales & Outbound": ["sales", "crm", "hubspot", "salesforce", "pipeline", "outbound", "sdr"],
    "Data & Analytics": ["analytics", "sql", "data", "dashboard", "warehouse", "bi"],
    "MENA / Multilingual": ["arabic", "mena", "bilingual", "multilingual", "egypt", "dubai", "global"],
}


def detect_tech_signals(description: str, website: str = "") -> dict:
    """Scan company description and URL for buying and technical signals."""
    text = f"{description} {website}".lower()
    matched: list[str] = []
    for category, keywords in SIGNAL_KEYWORDS.items():
        if any(re.search(rf"\b{re.escape(kw)}\b", text) for kw in keywords):
            matched.append(category)
    return {"signals": matched, "signal_count": len(matched)}


def estimate_company_size(description: str) -> dict:
    """Extract headcount mentions or infer stage from descriptive cues."""
    text = description.lower()
    num_match = re.search(r"(\d{1,5})\s*\+?\s*(employees|staff|people|agents|team members)", text)
    if num_match:
        count = int(num_match.group(1))
        if count < 20:
            band = "Startup (1-19)"
        elif count <= 200:
            band = "Growth (20-200)"
        elif count <= 1000:
            band = "Mid-Market (201-1000)"
        else:
            band = "Enterprise (1000+)"
        return {"estimated_band": band, "explicit_headcount": count}

    if any(w in text for w in ["enterprise", "global", "fortune", "multinational"]):
        return {"estimated_band": "Enterprise (500+)", "explicit_headcount": None}
    if any(w in text for w in ["series a", "series b", "scaling", "fast-growing", "mid-size"]):
        return {"estimated_band": "Growth (20-200)", "explicit_headcount": None}
    if any(w in text for w in ["seed", "early-stage", "solo", "boutique"]):
        return {"estimated_band": "Startup (1-19)", "explicit_headcount": None}
    return {"estimated_band": "Unknown (verify manually)", "explicit_headcount": None}


def calculate_icp_score(signals: list[str], size_band: str, description: str) -> dict:
    """Score prospect alignment deterministically against the ICP rubric."""
    score = 30
    score += min(len(signals) * 12, 48)
    if "Growth" in size_band or "Mid-Market" in size_band:
        score += 18
    elif "Enterprise" in size_band:
        score += 12
    elif "Startup" in size_band:
        score += 6

    pain_indicators = ["manual", "slow", "high volume", "churn", "backlog", "cost", "scale", "bottleneck", "hiring"]
    pain_hits = [w for w in pain_indicators if w in description.lower()]
    score += min(len(pain_hits) * 4, 12)

    fit_score = max(0, min(score, 100))
    if fit_score >= 75:
        tier = "Hot"
    elif fit_score >= 50:
        tier = "Warm"
    else:
        tier = "Cold"

    return {
        "fit_score": fit_score,
        "priority_tier": tier,
        "pain_keywords_found": pain_hits,
    }
