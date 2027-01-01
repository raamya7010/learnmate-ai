import hashlib
import html
import re
import urllib.parse
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import YoutubeCache

settings = get_settings()


async def recommend_youtube_videos(
    db: AsyncSession, subject: str, topic: str, max_results: int = 6
) -> dict:
    """Fetch educational YouTube videos via YouTube Data API v3 with Neon caching and deduplication."""
    clean_subject = (subject or "").strip()
    clean_topic = (topic or "").strip()
    query = f"{clean_subject} {clean_topic} lecture tutorial explained".strip()
    cache_key = hashlib.sha256(query.lower().encode("utf-8")).hexdigest()[:40]

    cached_res = await db.execute(select(YoutubeCache).where(YoutubeCache.cache_key == cache_key))
    cached = cached_res.scalar_one_or_none()
    if cached:
        return {**cached.results_json, "cached": True}

    encoded_q = urllib.parse.quote_plus(query)
    fallback_search_url = f"https://www.youtube.com/results?search_query={encoded_q}"
    quick_search_links = [
        {
            "label": f"{clean_topic} — Full Lecture",
            "url": f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(f'{clean_subject} {clean_topic} full lecture')}",
        },
        {
            "label": f"{clean_topic} — Exam Revision & Examples",
            "url": f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(f'{clean_subject} {clean_topic} exam preparation examples')}",
        },
    ]

    if not settings.YOUTUBE_API_KEY:
        return {
            "configured": False,
            "query": query,
            "videos": [],
            "direct_search_url": fallback_search_url,
            "quick_search_links": quick_search_links,
            "message": (
                "YOUTUBE_API_KEY is not configured on the backend, so embedded video previews are unavailable. "
                "Use the direct YouTube topic search links below, or configure a free YouTube Data API v3 key in Render environment variables."
            ),
            "cached": False,
        }

    try:
        async with httpx.AsyncClient(timeout=12.0) as http:
            r = await http.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": query,
                    "type": "video",
                    "videoEmbeddable": "true",
                    "videoCategoryId": "27",  # Education category
                    "relevanceLanguage": "en",
                    "safeSearch": "strict",
                    "maxResults": min(10, max_results + 3),
                    "key": settings.YOUTUBE_API_KEY,
                },
            )
            # Retry without videoCategoryId if Education-filtered query yields 0 results
            if r.status_code == 200 and not r.json().get("items"):
                r = await http.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={
                        "part": "snippet",
                        "q": query,
                        "type": "video",
                        "videoEmbeddable": "true",
                        "relevanceLanguage": "en",
                        "safeSearch": "strict",
                        "maxResults": min(10, max_results + 3),
                        "key": settings.YOUTUBE_API_KEY,
                    },
                )

            if r.status_code != 200:
                reason = "Quota exceeded or invalid API key" if r.status_code == 403 else f"HTTP {r.status_code}"
                return {
                    "configured": True,
                    "query": query,
                    "videos": [],
                    "direct_search_url": fallback_search_url,
                    "quick_search_links": quick_search_links,
                    "message": f"YouTube Data API unavailable ({reason}). Use direct search links below.",
                    "cached": False,
                }

            data = r.json()
            videos = []
            seen_ids: set[str] = set()
            seen_titles: set[str] = set()

            for item in data.get("items", []):
                vid = item.get("id", {}).get("videoId")
                snip = item.get("snippet", {})
                raw_title = html.unescape(snip.get("title", "")).strip()
                norm_title = re.sub(r"[^a-z0-9]+", "", raw_title.lower())
                channel = html.unescape(snip.get("channelTitle", "")).strip()

                if not vid or vid in seen_ids or norm_title in seen_titles:
                    continue
                if "#shorts" in raw_title.lower():
                    continue

                seen_ids.add(vid)
                seen_titles.add(norm_title)
                thumb = (
                    snip.get("thumbnails", {}).get("medium", {}).get("url")
                    or snip.get("thumbnails", {}).get("default", {}).get("url")
                    or ""
                )
                videos.append(
                    {
                        "video_id": vid,
                        "title": raw_title,
                        "channel": channel,
                        "thumbnail": thumb,
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
                )
                if len(videos) >= max_results:
                    break

            payload = {
                "configured": True,
                "query": query,
                "videos": videos,
                "direct_search_url": fallback_search_url,
                "quick_search_links": quick_search_links,
                "message": f"Found {len(videos)} educational video(s).",
                "cached": False,
            }
            if videos:
                db.add(YoutubeCache(cache_key=cache_key, query=query, results_json=payload))
                await db.commit()
            return payload
    except Exception as exc:
        return {
            "configured": True,
            "query": query,
            "videos": [],
            "direct_search_url": fallback_search_url,
            "quick_search_links": quick_search_links,
            "message": f"YouTube lookup error: {exc}",
            "cached": False,
        }
