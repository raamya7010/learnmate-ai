import hashlib
import urllib.parse
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import YoutubeCache

settings = get_settings()


async def recommend_youtube_videos(
    db: AsyncSession, subject: str, topic: str, max_results: int = 5
) -> dict:
    """Fetch educational YouTube videos via YouTube Data API v3 with Neon caching."""
    query = f"{subject} {topic} lecture tutorial explained".strip()
    cache_key = hashlib.sha256(query.lower().encode("utf-8")).hexdigest()[:40]

    cached_res = await db.execute(select(YoutubeCache).where(YoutubeCache.cache_key == cache_key))
    cached = cached_res.scalar_one_or_none()
    if cached:
        return {**cached.results_json, "cached": True}

    encoded_q = urllib.parse.quote_plus(query)
    fallback_search_url = f"https://www.youtube.com/results?search_query={encoded_q}"

    if not settings.YOUTUBE_API_KEY:
        return {
            "configured": False,
            "query": query,
            "videos": [],
            "direct_search_url": fallback_search_url,
            "message": "YOUTUBE_API_KEY is not configured. Use the direct YouTube topic search link below, or add a free YouTube Data API v3 key in backend environment variables.",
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
                    "relevanceLanguage": "en",
                    "maxResults": max_results,
                    "key": settings.YOUTUBE_API_KEY,
                },
            )
            if r.status_code != 200:
                return {
                    "configured": True,
                    "query": query,
                    "videos": [],
                    "direct_search_url": fallback_search_url,
                    "message": f"YouTube API returned status {r.status_code}. Use direct search link below.",
                    "cached": False,
                }
            data = r.json()
            videos = []
            for item in data.get("items", []):
                vid = item.get("id", {}).get("videoId")
                snip = item.get("snippet", {})
                if vid:
                    videos.append(
                        {
                            "video_id": vid,
                            "title": snip.get("title", ""),
                            "channel": snip.get("channelTitle", ""),
                            "thumbnail": snip.get("thumbnails", {}).get("medium", {}).get("url", ""),
                            "url": f"https://www.youtube.com/watch?v={vid}",
                        }
                    )

            payload = {
                "configured": True,
                "query": query,
                "videos": videos,
                "direct_search_url": fallback_search_url,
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
            "message": f"YouTube lookup error: {exc}",
            "cached": False,
        }
