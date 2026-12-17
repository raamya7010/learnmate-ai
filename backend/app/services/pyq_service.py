import asyncio
import hashlib
import json
import httpx
from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import PyqCache

settings = get_settings()


def _make_cache_key(university: str, subject: str, regulation: str, semester: str) -> str:
    raw = f"{university.strip().lower()}|{subject.strip().lower()}|{regulation.strip().lower()}|{semester.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


async def search_genuine_pyqs(
    db: AsyncSession,
    subject: str,
    university: str = "",
    regulation: str = "",
    semester: str = "",
    pdf_topics: list[str] | None = None,
) -> dict:
    """
    Search the internet for GENUINE previous-year university question papers.
    Never fabricates AI questions as real previous-year papers.
    """
    cache_key = _make_cache_key(university, subject, regulation, semester)
    cached_res = await db.execute(select(PyqCache).where(PyqCache.cache_key == cache_key))
    cached = cached_res.scalar_one_or_none()
    if cached:
        return {**cached.results_json, "cached": True}

    query_parts = [university, regulation, semester, subject, "previous year question paper pdf"]
    search_query = " ".join(p.strip() for p in query_parts if p and p.strip())

    verified_sources: list[dict] = []
    raw_snippets: list[str] = []
    search_provider_used = None

    # 1. Try Gemini Google Search Grounding only if explicitly enabled (Paid Tier feature)
    if settings.GEMINI_SEARCH_GROUNDING_ENABLED and settings.GEMINI_API_KEY:
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            prompt = (
                f"Find genuine previous-year university question papers for: {search_query}. "
                "List only real papers found in search results with their exact exam year/month and source link."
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
            for ch in chunks:
                web = getattr(ch, "web", None)
                if web and getattr(web, "uri", None):
                    verified_sources.append(
                        {
                            "title": getattr(web, "title", "Verified Question Paper Source"),
                            "url": web.uri,
                        }
                    )
            if resp.text:
                raw_snippets.append(resp.text)
            if verified_sources:
                search_provider_used = "gemini_google_search"
        except Exception:
            pass

    # 2. Try Tavily Free Search API if configured
    if not verified_sources and settings.TAVILY_API_KEY:
        try:
            async with httpx.AsyncClient(timeout=15.0) as http:
                r = await http.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.TAVILY_API_KEY,
                        "query": search_query,
                        "search_depth": "basic",
                        "max_results": 6,
                    },
                )
                if r.status_code == 200:
                    data = r.json()
                    for item in data.get("results", []):
                        if item.get("url"):
                            verified_sources.append(
                                {
                                    "title": item.get("title", "Question Paper Result"),
                                    "url": item["url"],
                                    "snippet": item.get("content", "")[:500],
                                }
                            )
                            raw_snippets.append(
                                f"Title: {item.get('title')}\nURL: {item.get('url')}\nSnippet: {item.get('content', '')[:600]}"
                            )
                    if verified_sources:
                        search_provider_used = "tavily_web_search"
        except Exception:
            pass

    # If no live web search results could be retrieved, respond honestly
    if not verified_sources:
        return {
            "verified": False,
            "search_query": search_query,
            "provider": search_provider_used or "none",
            "message": (
                "No verified previous-year university question papers could be confirmed from live web search right now. "
                "To maintain strict academic integrity, LearnMate AI never disguises AI-generated questions as real previous-year papers. "
                "Enable Gemini Paid Search Grounding (`GEMINI_SEARCH_GROUNDING_ENABLED=true`) or add a free `TAVILY_API_KEY` to query live university archives, "
                "or use the Important Questions & Unit-Wise Practice Generator for syllabus-grounded prep."
            ),
            "papers": [],
            "pattern_analysis": None,
            "suggested_search_links": [
                {
                    "label": "Search Google for Official Papers",
                    "url": f"https://www.google.com/search?q={httpx.QueryParams({'q': search_query})['q']}",
                }
            ],
            "cached": False,
        }

    # Synthesize ONLY from retrieved verified sources
    papers_and_pattern = {
        "papers": [
            {"title": s["title"], "year": "See Source", "url": s["url"], "questions": []}
            for s in verified_sources
        ],
        "pattern_analysis": None,
    }

    if settings.GEMINI_API_KEY and raw_snippets:
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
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
    {{"title": "...", "year": "2024 / Unknown", "url": "exact URL from results", "questions": ["only if explicitly visible in snippet"]}}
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
                # Ensure URLs strictly match retrieved sources
                allowed_urls = {s["url"] for s in verified_sources}
                cleaned_papers = [
                    p for p in parsed["papers"] if p.get("url") in allowed_urls
                ]
                if cleaned_papers:
                    papers_and_pattern["papers"] = cleaned_papers
                    papers_and_pattern["pattern_analysis"] = parsed.get("pattern_analysis")
        except Exception:
            pass

    payload = {
        "verified": True,
        "search_query": search_query,
        "provider": search_provider_used,
        "message": f"Found {len(papers_and_pattern['papers'])} verified web source(s) for your query.",
        "papers": papers_and_pattern["papers"],
        "pattern_analysis": papers_and_pattern["pattern_analysis"],
        "cached": False,
    }

    db.add(
        PyqCache(
            cache_key=cache_key,
            university=university,
            subject=subject,
            regulation=regulation,
            semester=semester,
            results_json=payload,
        )
    )
    await db.commit()
    return payload
