import asyncio
import hashlib
import ipaddress
import json
import socket
import urllib.parse
import httpx
from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import PyqCache

settings = get_settings()

OFFICIAL_ACADEMIC_SUFFIXES = (
    ".edu",
    ".edu.in",
    ".ac.in",
    ".gov.in",
    ".org.in",
)
OFFICIAL_DOMAIN_KEYWORDS = (
    "annauniv",
    "aucoe",
    "vtu",
    "ktu",
    "jntu",
    "mu.ac",
    "osmania",
    "unipune",
    "bput",
    "makaut",
    "gtu",
    "rgpv",
    "aktu",
    "nptel",
)


def _classify_source(url: str) -> tuple[str, bool]:
    """Classify URL as official_university vs third_party and detect direct PDF links."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    is_official = any(host.endswith(sfx) for sfx in OFFICIAL_ACADEMIC_SUFFIXES) or any(
        kw in host for kw in OFFICIAL_DOMAIN_KEYWORDS
    )
    is_pdf = parsed.path.lower().endswith(".pdf") or "pdf" in parsed.query.lower()
    return ("official_university" if is_official else "third_party"), is_pdf


def _make_cache_key(
    university: str,
    college: str,
    department: str,
    regulation: str,
    semester: str,
    subject: str,
    subject_code: str,
    exam_year: str,
) -> str:
    raw = "|".join(
        part.strip().lower()
        for part in [
            university,
            college,
            department,
            regulation,
            semester,
            subject,
            subject_code,
            exam_year,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _is_safe_external_url(url: str) -> bool:
    """Prevent SSRF by allowing only public HTTPS/HTTP hosts (no private/loopback/link-local IPs)."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        infos = socket.getaddrinfo(parsed.hostname, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_reserved
                or ip.is_multicast
            ):
                return False
        return True
    except Exception:
        return False


async def download_external_pyq_pdf(url: str) -> tuple[bytes, str]:
    """Safely fetch a verified external PDF for in-browser Download PDF proxy."""
    if not _is_safe_external_url(url):
        raise ValueError("Blocked unsafe or non-public URL.")

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as http:
        resp = await http.get(url, headers={"User-Agent": "LearnMateAI-PYQ-Fetcher/1.0"})
        if resp.status_code != 200:
            raise ValueError(f"Source returned HTTP {resp.status_code}.")
        ctype = (resp.headers.get("content-type") or "").lower()
        data = resp.content
        if len(data) > 25 * 1024 * 1024:
            raise ValueError("Remote PDF exceeds 25 MB download limit.")
        if not (data[:8].startswith(b"%PDF") or "application/pdf" in ctype):
            raise ValueError("Source link is a webpage rather than a direct PDF file.")
        parsed = urllib.parse.urlparse(str(resp.url))
        fname = (parsed.path.rsplit("/", 1)[-1] or "previous_year_paper.pdf").strip()
        if not fname.lower().endswith(".pdf"):
            fname += ".pdf"
        return data, fname


async def search_genuine_pyqs(
    db: AsyncSession,
    subject: str,
    subject_code: str = "",
    university: str = "",
    college: str = "",
    department: str = "",
    regulation: str = "",
    semester: str = "",
    exam_year: str = "",
    pdf_topics: list[str] | None = None,
) -> dict:
    """
    Search the internet for GENUINE previous-year university question papers.
    Prioritizes official university/college sites, distinguishes official vs third-party,
    and never presents AI-generated questions as genuine previous-year papers.
    """
    cache_key = _make_cache_key(
        university, college, department, regulation, semester, subject, subject_code, exam_year
    )
    cached_res = await db.execute(select(PyqCache).where(PyqCache.cache_key == cache_key))
    cached = cached_res.scalar_one_or_none()
    if cached:
        return {**cached.results_json, "cached": True}

    query_parts = [
        university,
        college,
        department,
        regulation,
        f"Semester {semester}" if semester else "",
        subject_code,
        subject,
        exam_year,
        "previous year question paper pdf",
    ]
    search_query = " ".join(p.strip() for p in query_parts if p and p.strip())
    official_query = " ".join(
        p.strip()
        for p in [
            university,
            college,
            subject_code,
            subject,
            exam_year,
            "question paper filetype:pdf (site:.edu.in OR site:.ac.in OR site:.edu)",
        ]
        if p and p.strip()
    )

    verified_sources: list[dict] = []
    raw_snippets: list[str] = []
    search_provider_used = None

    # 1. Try Gemini Google Search Grounding when enabled
    if settings.GEMINI_SEARCH_GROUNDING_ENABLED and settings.GEMINI_API_KEY:
        try:
            client = genai.Client(
                api_key=settings.GEMINI_API_KEY,
                http_options=types.HttpOptions(timeout=35_000),
            )
            prompt = (
                f"Find genuine previous-year university question papers for: {search_query}. "
                "Prioritize official university and autonomous college websites (.edu, .edu.in, .ac.in) and direct PDF links. "
                "List only real papers found in search results with exact exam year/month and source link."
            )

            def _call():
                return client.models.generate_content(
                    model=settings.GEMINI_PRIMARY_MODEL,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        tools=[types.Tool(google_search=types.GoogleSearch())],
                        temperature=0.1,
                    ),
                )

            resp = await asyncio.to_thread(_call)
            candidate = resp.candidates[0] if resp.candidates else None
            gm = getattr(candidate, "grounding_metadata", None)
            chunks = getattr(gm, "grounding_chunks", None) or []
            seen_urls: set[str] = set()
            for ch in chunks:
                web = getattr(ch, "web", None)
                uri = getattr(web, "uri", None) if web else None
                if uri and uri not in seen_urls:
                    seen_urls.add(uri)
                    src_type, is_pdf = _classify_source(uri)
                    verified_sources.append(
                        {
                            "title": getattr(web, "title", "Verified Question Paper Source"),
                            "url": uri,
                            "source_type": src_type,
                            "is_pdf": is_pdf,
                        }
                    )
            if resp.text:
                raw_snippets.append(resp.text)
            if verified_sources:
                search_provider_used = "gemini_google_search"
        except Exception:
            pass

    # 2. Try Tavily Web Search API (prioritize official domains first, then general)
    if not verified_sources and settings.TAVILY_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=18.0) as http:
                seen_urls: set[str] = set()
                for q_str in (official_query, search_query):
                    r = await http.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": settings.TAVILY_API_KEY,
                            "query": q_str,
                            "search_depth": "advanced",
                            "max_results": 6,
                        },
                    )
                    if r.status_code == 200:
                        data = r.json()
                        for item in data.get("results", []):
                            url = item.get("url")
                            if url and url not in seen_urls:
                                seen_urls.add(url)
                                src_type, is_pdf = _classify_source(url)
                                verified_sources.append(
                                    {
                                        "title": item.get("title", "Question Paper Result"),
                                        "url": url,
                                        "snippet": item.get("content", "")[:500],
                                        "source_type": src_type,
                                        "is_pdf": is_pdf,
                                    }
                                )
                                raw_snippets.append(
                                    f"Title: {item.get('title')}\nURL: {url}\nType: {src_type}\nSnippet: {item.get('content', '')[:600]}"
                                )
                if verified_sources:
                    search_provider_used = "tavily_web_search"
        except Exception:
            pass

    # Sort official university/college sources and direct PDFs first
    verified_sources.sort(
        key=lambda s: (
            0 if s.get("source_type") == "official_university" else 1,
            0 if s.get("is_pdf") else 1,
        )
    )

    encoded_official = urllib.parse.quote_plus(official_query)
    encoded_general = urllib.parse.quote_plus(search_query)
    suggested_links = [
        {
            "label": "Search Official University & College PDFs (.edu / .ac.in)",
            "url": f"https://www.google.com/search?q={encoded_official}",
        },
        {
            "label": "Search General Question Paper Archives",
            "url": f"https://www.google.com/search?q={encoded_general}",
        },
    ]

    if not verified_sources:
        return {
            "verified": False,
            "search_query": search_query,
            "provider": search_provider_used or "none",
            "filters_used": {
                "university": university,
                "college": college,
                "department": department,
                "regulation": regulation,
                "semester": semester,
                "subject": subject,
                "subject_code": subject_code,
                "exam_year": exam_year,
            },
            "message": (
                "No verified previous-year university question papers could be confirmed from live web search right now. "
                "LearnMate AI never presents AI-generated practice questions as genuine university papers. "
                "Configure `TAVILY_API_KEY` (free tier) or enable `GEMINI_SEARCH_GROUNDING_ENABLED=true` on the backend for automated paper retrieval, "
                "or use the official university search links below."
            ),
            "papers": [],
            "pattern_analysis": None,
            "suggested_search_links": suggested_links,
            "cached": False,
        }

    papers_and_pattern = {
        "papers": [
            {
                "title": s["title"],
                "university": university or college or "See Source",
                "subject": f"{subject_code} {subject}".strip(),
                "year": exam_year or "See Source",
                "regulation": regulation or "See Source",
                "url": s["url"],
                "source_type": s["source_type"],
                "is_pdf": s["is_pdf"],
                "questions": [],
            }
            for s in verified_sources
        ],
        "pattern_analysis": None,
    }

    if settings.GEMINI_API_KEY and raw_snippets:
        try:
            client = genai.Client(
                api_key=settings.GEMINI_API_KEY,
                http_options=types.HttpOptions(timeout=25_000),
            )
            topic_hint = ", ".join((pdf_topics or [])[:25])
            synth_prompt = f"""Analyze ONLY the verified web search results below for "{search_query}".
PDF Topics for cross-reference: {topic_hint}

Web Results:
{chr(10).join(raw_snippets)[:12000]}

Rules:
- Only include papers and URLs that explicitly appear in the Web Results above.
- Do NOT invent fake questions, fake years, or fake URLs.
- Summarize any observable exam pattern, repeated topics, or mark splits mentioned in the snippets.

Return strict JSON:
{{
  "papers": [
    {{
      "title": "...",
      "year": "2024 / Unknown",
      "url": "exact URL from results",
      "questions": ["only if explicitly visible in snippet"]
    }}
  ],
  "pattern_analysis": {{
    "repeated_topics": ["..."],
    "observed_mark_pattern": "...",
    "unit_trends": "..."
  }}
}}"""

            def _synth():
                return client.models.generate_content(
                    model=settings.GEMINI_LITE_MODEL,
                    contents=synth_prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json", temperature=0.1
                    ),
                )

            resp = await asyncio.to_thread(_synth)
            parsed = json.loads(resp.text)
            if parsed.get("papers"):
                by_url = {s["url"]: s for s in verified_sources}
                cleaned_papers = []
                for p in parsed["papers"]:
                    u = p.get("url")
                    if u in by_url:
                        src = by_url[u]
                        cleaned_papers.append(
                            {
                                "title": p.get("title") or src["title"],
                                "university": university or college or "See Source",
                                "subject": f"{subject_code} {subject}".strip(),
                                "year": p.get("year") or exam_year or "See Source",
                                "regulation": regulation or "See Source",
                                "url": u,
                                "source_type": src["source_type"],
                                "is_pdf": src["is_pdf"],
                                "questions": p.get("questions") or [],
                            }
                        )
                if cleaned_papers:
                    papers_and_pattern["papers"] = cleaned_papers
                    papers_and_pattern["pattern_analysis"] = parsed.get("pattern_analysis")
        except Exception:
            pass

    payload = {
        "verified": True,
        "search_query": search_query,
        "provider": search_provider_used,
        "message": f"Found {len(papers_and_pattern['papers'])} live search result(s). Official academic domains are prioritized and badged separately from third-party archives.",
        "papers": papers_and_pattern["papers"],
        "pattern_analysis": papers_and_pattern["pattern_analysis"],
        "suggested_search_links": suggested_links,
        "cached": False,
    }

    db.add(
        PyqCache(
            cache_key=cache_key,
            university=university,
            subject=f"{subject_code} {subject}".strip(),
            regulation=regulation,
            semester=semester,
            results_json=payload,
        )
    )
    await db.commit()
    return payload
