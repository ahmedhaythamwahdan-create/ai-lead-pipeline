"""Deterministic tool functions with 6-parameter weighted B2B lead grading."""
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

PAIN_KEYWORDS = [
    "manual", "slow", "high volume", "churn", "backlog", "cost", "scale", "bottleneck", "hiring", "delay"
]

BUYING_READINESS_KEYWORDS = [
    "series a", "series b", "funded", "expanding", "looking to", "evaluating",
    "reduce", "automate", "improve", "fast-growing", "scaling", "urgent", "budget", "lower"
]


NEGATION = re.compile(r"\b(no|not|without|never|zero|don't|doesn't|isn't|aren't|won't)\b")


def _affirmed(keyword: str, text: str, whole_word: bool = True) -> bool:
    """True if the keyword appears at least once without a negation just before it in its sentence."""
    pattern = rf"\b{re.escape(keyword)}\b" if whole_word else re.escape(keyword)
    for match in re.finditer(pattern, text):
        clause = re.split(r"[.;!?]|\bbut\b", text[: match.start()])[-1]
        if not NEGATION.search(" ".join(clause.split()[-5:])):
            return True
    return False


def detect_tech_signals(description: str, website: str = "") -> dict:
    """Scan company description and URL for buying and technical signals."""
    text = f"{description} {website}".lower()
    matched: list[str] = []
    for category, keywords in SIGNAL_KEYWORDS.items():
        if any(_affirmed(kw, text) for kw in keywords):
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


def evaluate_buying_readiness(description: str, website: str = "") -> dict:
    """Assess urgency, readiness cues, and profile completeness for outreach timing."""
    text = description.lower()
    pain_hits = [w for w in PAIN_KEYWORDS if _affirmed(w, text, whole_word=False)]
    readiness_hits = [w for w in BUYING_READINESS_KEYWORDS if _affirmed(w, text, whole_word=False)]
    completeness_points = 0
    if website.strip().startswith("http"):
        completeness_points += 4
    if re.search(r"\d{1,5}\s*\+?\s*(employees|staff|people|agents|team members)", text):
        completeness_points += 3
    if len(description.strip()) >= 80:
        completeness_points += 3
    return {
        "pain_keywords": pain_hits,
        "readiness_signals": readiness_hits,
        "completeness_points": completeness_points,
    }


def grade_score(total: int) -> tuple[int, str, str, str, str]:
    """Turn a total into (score, tier, grade, channel, next action)."""
    score = max(0, min(total, 100))
    if score >= 75:
        return score, "Hot", "A", "LinkedIn + Cold Email", "Book discovery call within 24h using tailored ROI audit."
    if score >= 55:
        return score, "Warm", "B", "Cold Email", "Send 2-step value sequence and enrich missing headcount/tech data."
    if score >= 40:
        return score, "Cold", "C", "Low-Touch Nurture", "Add to monthly newsletter or re-evaluate after funding/hiring."
    return score, "Cold", "D", "Low-Touch Nurture", "Disqualify from active outbound queue to save SDR bandwidth."


def calculate_icp_score(
    signals: list[str],
    size_band: str,
    description: str,
    website: str = "",
    explicit_headcount: int | None = None,
) -> dict:
    """Compute a 6-parameter weighted B2B fit score (max 100) with grade and risks."""
    readiness = evaluate_buying_readiness(description, website)
    text = description.lower()

    # 1. ICP & Signal Alignment (0-25)
    core_signals = [s for s in signals if s != "MENA / Multilingual"]
    icp_pts = min(len(core_signals) * 8 + (3 if core_signals else 0), 25)

    # 2. Company Size Fit (0-20)
    if "Growth" in size_band:
        size_pts = 20
    elif "Mid-Market" in size_band:
        size_pts = 18
    elif "Enterprise" in size_band:
        size_pts = 14
    elif "Startup" in size_band:
        size_pts = 7
    else:
        size_pts = 6

    # 3. Pain & Urgency (0-20)
    pain_pts = min(len(readiness["pain_keywords"]) * 6 + (2 if readiness["pain_keywords"] else 0), 20)

    # 4. Buying Readiness (0-15)
    ready_pts = min(len(readiness["readiness_signals"]) * 5, 15)

    # 5. Data Confidence / Completeness (0-10)
    data_pts = readiness["completeness_points"]

    # 6. Geo / Bilingual Fit (0-10)
    geo_pts = 10 if "MENA / Multilingual" in signals else (6 if any(w in text for w in ["europe", "usa", "canada", "united kingdom", "global", "remote"]) else 3)

    breakdown = [
        {"name": "ICP & Signal Alignment", "score": icp_pts, "max_score": 25, "rationale": f"{len(core_signals)} core buying signal(s) matched"},
        {"name": "Company Size Fit", "score": size_pts, "max_score": 20, "rationale": size_band},
        {"name": "Pain & Urgency", "score": pain_pts, "max_score": 20, "rationale": f"{len(readiness['pain_keywords'])} pain cue(s): {', '.join(readiness['pain_keywords']) or 'none'}"},
        {"name": "Buying Readiness", "score": ready_pts, "max_score": 15, "rationale": f"{len(readiness['readiness_signals'])} timing cue(s): {', '.join(readiness['readiness_signals'][:3]) or 'none'}"},
        {"name": "Data Confidence", "score": data_pts, "max_score": 10, "rationale": f"website={'yes' if website.strip() else 'no'}, headcount={'explicit' if explicit_headcount else 'inferred'}"},
        {"name": "Geo & Bilingual Fit", "score": geo_pts, "max_score": 10, "rationale": "MENA/multilingual match" if geo_pts == 10 else ("Global market" if geo_pts == 6 else "Local / unspecified")},
    ]

    fit_score, tier, grade, channel, next_action = grade_score(sum(p["score"] for p in breakdown))

    risks: list[str] = []
    if len(core_signals) == 0:
        risks.append("No core B2B/AI/support signals detected.")
    if "Startup" in size_band or "Unknown" in size_band:
        risks.append("Small or unverified team size may limit deal value.")
    if not readiness["pain_keywords"]:
        risks.append("No explicit operational pain or urgency indicators.")
    if not website.strip():
        risks.append("Missing website URL — manual domain verification needed.")

    return {
        "fit_score": fit_score,
        "priority_tier": tier,
        "grade": grade,
        "score_breakdown": breakdown,
        "disqualification_risks": risks,
        "recommended_channel": channel,
        "next_best_action": next_action,
        "pain_keywords_found": readiness["pain_keywords"],
        "readiness_signals_found": readiness["readiness_signals"],
    }
