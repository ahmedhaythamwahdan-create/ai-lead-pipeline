"""Safe public website researcher for B2B lead enrichment.

Fetches public company pages (homepage, /about, /team, /careers) with SSRF
protection to extract tech signals, social profile links, hiring/buying-intent
clues, and publicly listed leadership/decision makers.

Also generates compliant X-Ray search links for LinkedIn / X / news intent
discovery, plus optional Tavily API hook when `TAVILY_API_KEY` is configured.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
from html import unescape
from urllib.parse import quote_plus, urljoin, urlparse

import httpx

SOCIAL_PATTERNS = {
    "linkedin": re.compile(r"https?://(?:www\.)?linkedin\.com/(?:company|school)/[A-Za-z0-9._%-]+", re.I),
    "x": re.compile(r"https?://(?:www\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+", re.I),
    "youtube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@|channel/|company/|c/)[A-Za-z0-9._%-]+", re.I),
    "github": re.compile(r"https?://(?:www\.)?github\.com/[A-Za-z0-9_.-]+", re.I),
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/[A-Za-z0-9_.]+", re.I),
}

TECH_HINTS = {
    "HubSpot": r"hubspot|hs-scripts",
    "Salesforce": r"salesforce|force\.com",
    "Intercom": r"intercom|widget\.intercom\.io",
    "Zendesk": r"zendesk|zdassets",
    "Shopify": r"shopify|cdn\.shopify",
    "Stripe": r"stripe\.com|js\.stripe",
    "Google Analytics": r"googletagmanager|gtag\(",
    "Arabic / RTL": r'dir=["\']rtl["\']|lang=["\']ar',
}

INTENT_PATTERNS = [
    ("Hiring signal", r"\b(we['’]re hiring|open roles|join our team|careers|hiring now)\b"),
    ("AI / automation initiative", r"\b(ai agent|ai assistant|copilot|automate|llm|workflow automation)\b"),
    ("Growth / funding", r"\b(series [abc]|raised \$|backed by|fast-growing|expanding into)\b"),
    ("Enterprise motion", r"\b(book a demo|request a demo|contact sales|enterprise plan|soc 2)\b"),
    ("Customer support load", r"\b(help center|24/7 support|ticket volume|live chat|knowledge base)\b"),
]

ROLE_REGEX = re.compile(
    r"\b(CEO|Chief Executive Officer|Founder|Co-Founder|CTO|Chief Technology Officer|"
    r"COO|VP of Sales|VP Sales|VP of Support|VP Engineering|Head of Sales|Head of Support|"
    r"Head of AI|Head of Product|Head of Growth|Revenue Director|Sales Director)\b",
    re.I,
)

NAME_BEFORE_ROLE = re.compile(
    r"([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20}){1,2})\s*[-–—|,•:]\s*"
    r"((?:Co-)?Founder|CEO|CTO|COO|VP(?:\s+of)?\s+[A-Za-z]+|Head\s+of\s+[A-Za-z]+|"
    r"(?:Sales|Revenue|Support|Product)\s+Director)",
)

SAFE_SUBPATHS = ("/about", "/about-us", "/team", "/leadership", "/careers")
MAX_BYTES = 350_000


def is_safe_public_url(url: str) -> tuple[bool, str]:
    """Validate URL scheme and block localhost/private/reserved IP addresses (SSRF guard)."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "URL must start with http:// or https://"

    host = parsed.hostname.lower()
    if host in {"localhost"} or host.endswith(".local"):
        return False, "Localhost URLs are blocked."

    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False, f"Blocked non-public IP address ({ip})."
    except socket.gaierror:
        return False, "Could not resolve hostname."
    return True, ""


def _strip_html(html: str) -> str:
    html = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def _extract_title_and_meta(html: str) -> tuple[str, str]:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.S | re.I)
    title = _strip_html(title_m.group(1))[:140] if title_m else ""
    meta_m = re.search(
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        html,
        flags=re.I,
    )
    if not meta_m:
        meta_m = re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
            html,
            flags=re.I,
        )
    meta = unescape(meta_m.group(1)).strip()[:400] if meta_m else ""
    return title, meta


def _extract_json_ld_people(html: str) -> list[dict[str, str]]:
    people: list[dict[str, str]] = []
    for block in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, flags=re.S | re.I):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Person" and item.get("name"):
                people.append({
                    "name": str(item["name"]).strip()[:80],
                    "position": str(item.get("jobTitle", "Leadership")).strip()[:80],
                    "source": "schema.org JSON-LD",
                })
    return people


def extract_research_from_html(url: str, pages_html: dict[str, str], company_name: str = "") -> dict:
    """Pure parser extracting company dossier, social links, intent clues, and decision makers."""
    combined_html = "\n".join(pages_html.values())
    combined_text = _strip_html(combined_html)
    home_html = next(iter(pages_html.values()), "")
    title, meta_desc = _extract_title_and_meta(home_html)

    domain = urlparse(url).netloc.replace("www.", "")
    inferred_name = company_name.strip() or (title.split("|")[0].split("—")[0].split("-")[0].strip() if title else domain)

    # Social profile links
    social_links: dict[str, str] = {}
    for platform, pattern in SOCIAL_PATTERNS.items():
        match = pattern.search(combined_html)
        if match:
            social_links[platform] = match.group(0).rstrip("/.,;\"")

    # Tech stack / widget clues
    tech_stack = [name for name, pat in TECH_HINTS.items() if re.search(pat, combined_html, re.I)]

    # Buying-intent evidence from public HTML text
    buying_intent_evidence: list[str] = []
    for label, pat in INTENT_PATTERNS:
        m = re.search(pat, combined_text, re.I)
        if m:
            start = max(0, m.start() - 45)
            end = min(len(combined_text), m.end() + 75)
            snippet = combined_text[start:end].strip()
            buying_intent_evidence.append(f"{label}: \"...{snippet}...\"")

    # Publicly listed decision makers
    seen_names: set[str] = set()
    decision_makers: list[dict[str, str]] = []
    for person in _extract_json_ld_people(combined_html):
        key = person["name"].lower()
        if key not in seen_names:
            seen_names.add(key)
            decision_makers.append(person)

    for match in NAME_BEFORE_ROLE.finditer(combined_text):
        name = match.group(1).strip()
        role = match.group(2).strip()
        if name.lower() not in seen_names and ROLE_REGEX.search(role):
            seen_names.add(name.lower())
            decision_makers.append({
                "name": name,
                "position": role,
                "source": "public team/about page",
            })
        if len(decision_makers) >= 8:
            break

    # Compliant X-Ray search URLs for social intent & LinkedIn decision makers
    q_name = quote_plus(f'"{inferred_name}"')
    search_links = {
        "linkedin_decision_makers": (
            f"https://www.google.com/search?q=site%3Alinkedin.com%2Fin+{q_name}+"
            f"(CEO+OR+Founder+OR+CTO+OR+%22Head+of+Sales%22+OR+%22Head+of+Support%22)"
        ),
        "linkedin_company_posts": f"https://www.google.com/search?q=site%3Alinkedin.com%2Fposts+{q_name}+(hiring+OR+AI+OR+support+OR+automation)",
        "x_intent_posts": f"https://www.google.com/search?q=(site%3Ax.com+OR+site%3Atwitter.com)+{q_name}+(hiring+OR+scaling+OR+looking+for)",
        "funding_and_news": f"https://www.google.com/search?q={q_name}+(funding+OR+launch+OR+expansion+OR+partnership)",
    }

    summary = meta_desc or (combined_text[:320] + ("..." if len(combined_text) > 320 else ""))
    return {
        "company_name": inferred_name,
        "website": url,
        "domain": domain,
        "pages_scanned": list(pages_html.keys()),
        "summary": summary,
        "social_links": social_links,
        "tech_stack": tech_stack,
        "buying_intent_evidence": buying_intent_evidence,
        "decision_makers": decision_makers,
        "search_links": search_links,
    }


def _optional_tavily_search(company_name: str, domain: str) -> list[str]:
    """Optional live web search via Tavily API when TAVILY_API_KEY is configured."""
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        resp = httpx.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": f"{company_name} ({domain}) CEO Founder hiring funding AI support",
                "max_results": 4,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        return [f"{r.get('title', 'Result')}: {r.get('url', '')}" for r in results if r.get("url")]
    except Exception:
        return []


def research_company_url(url: str, company_name: str = "") -> dict:
    """Safely fetch public pages from a company URL and build a research dossier."""
    cleaned_url = url.strip()
    if not cleaned_url.startswith(("http://", "https://")):
        cleaned_url = "https://" + cleaned_url

    safe, reason = is_safe_public_url(cleaned_url)
    if not safe:
        raise ValueError(reason)

    pages_html: dict[str, str] = {}
    headers = {"User-Agent": "AI-Lead-Research-Bot/1.0 (+portfolio-demo)"}
    errors: list[str] = []

    with httpx.Client(timeout=6.0, follow_redirects=True, headers=headers) as client:
        targets = [cleaned_url] + [urljoin(cleaned_url, path) for path in SAFE_SUBPATHS]
        for target in targets:
            ok, _ = is_safe_public_url(target)
            if not ok:
                continue
            try:
                resp = client.get(target)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                    pages_html[target] = resp.text[:MAX_BYTES]
            except httpx.HTTPError as exc:
                errors.append(f"{target}: {exc.__class__.__name__}")
                if target == cleaned_url:
                    break

    if not pages_html:
        raise ValueError(f"Could not fetch public HTML from {cleaned_url}. ({'; '.join(errors[:2]) or 'no HTML returned'})")

    dossier = extract_research_from_html(cleaned_url, pages_html, company_name=company_name)
    tavily_hits = _optional_tavily_search(dossier["company_name"], dossier["domain"])
    dossier["web_search_highlights"] = tavily_hits
    dossier["external_search_mode"] = "tavily" if tavily_hits else "xray-links-only (set TAVILY_API_KEY for live web search)"
    return dossier
