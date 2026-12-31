"""TMDb API v3 client for metadata grouping with offline deterministic fallback."""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, Optional

import aiohttp

logger = logging.getLogger("kirxtv.tmdb")


class TMDbClient:
    """Async TMDb metadata resolver. Falls back deterministically when no API key is set."""

    def __init__(self, api_key: str = "", base_url: str = "https://api.themoviedb.org/3") -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")

    @staticmethod
    def _synthetic_id(title: str, year: Optional[int], media_type: str) -> int:
        key = f"{media_type}:{title.lower().strip()}:{year or ''}".encode("utf-8")
        digest = int(hashlib.sha256(key).hexdigest()[:8], 16)
        # Keep synthetic IDs in a high positive range (900_000_000+) to avoid colliding with real TMDb IDs
        return 900_000_000 + (digest % 99_999_999)

    def _fallback_metadata(
        self,
        title: str,
        year: Optional[int],
        media_type: str,
        tmdb_id_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        return {
            "tmdb_id": tmdb_id_override or self._synthetic_id(title, year, media_type),
            "media_type": media_type,
            "title": title,
            "original_title": title,
            "overview": "",
            "release_date": f"{year}-01-01" if year else "",
            "poster_path": "",
            "backdrop_path": "",
            "vote_average": 0.0,
            "genres": [],
            "languages": [],
            "cast": [],
            "trailer_youtube_key": "",
            "similar_tmdb_ids": [],
        }

    async def resolve_title(
        self,
        title: str,
        year: Optional[int] = None,
        media_type: str = "movie",
        tmdb_id_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self.api_key:
            return self._fallback_metadata(title, year, media_type, tmdb_id_override)

        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                tmdb_id = tmdb_id_override
                if tmdb_id is None:
                    search_url = f"{self.base_url}/search/{media_type}"
                    params: Dict[str, Any] = {"api_key": self.api_key, "query": title}
                    if year:
                        params["year" if media_type == "movie" else "first_air_date_year"] = year
                    async with session.get(search_url, params=params) as resp:
                        if resp.status != 200:
                            return self._fallback_metadata(title, year, media_type)
                        data = await resp.json()
                        results = data.get("results") or []
                        if not results:
                            return self._fallback_metadata(title, year, media_type)
                        tmdb_id = int(results[0]["id"])

                detail_url = f"{self.base_url}/{media_type}/{tmdb_id}"
                params = {
                    "api_key": self.api_key,
                    "append_to_response": "credits,videos,similar",
                }
                async with session.get(detail_url, params=params) as resp:
                    if resp.status != 200:
                        return self._fallback_metadata(title, year, media_type, tmdb_id)
                    d = await resp.json()

                trailer_key = ""
                for vid in (d.get("videos") or {}).get("results") or []:
                    if vid.get("site") == "YouTube" and vid.get("type") == "Trailer":
                        trailer_key = vid.get("key", "")
                        break

                cast = [
                    c.get("name", "")
                    for c in ((d.get("credits") or {}).get("cast") or [])[:10]
                    if c.get("name")
                ]
                genres = [g.get("name", "") for g in (d.get("genres") or []) if g.get("name")]
                similar_ids = [
                    int(s["id"])
                    for s in ((d.get("similar") or {}).get("results") or [])[:10]
                    if "id" in s
                ]

                return {
                    "tmdb_id": int(d["id"]),
                    "media_type": media_type,
                    "title": d.get("title") or d.get("name") or title,
                    "original_title": d.get("original_title") or d.get("original_name") or title,
                    "overview": d.get("overview") or "",
                    "release_date": d.get("release_date") or d.get("first_air_date") or "",
                    "poster_path": d.get("poster_path") or "",
                    "backdrop_path": d.get("backdrop_path") or "",
                    "vote_average": float(d.get("vote_average") or 0.0),
                    "genres": genres,
                    "languages": [d["original_language"]] if d.get("original_language") else [],
                    "cast": cast,
                    "trailer_youtube_key": trailer_key,
                    "similar_tmdb_ids": similar_ids,
                }
        except Exception as exc:
            logger.warning("TMDb lookup failed for %r (%s): %s", title, year, exc)
            return self._fallback_metadata(title, year, media_type, tmdb_id_override)

    async def search_multi(self, query: str, limit: int = 10) -> list[Dict[str, Any]]:
        """Search TMDb for movies and TV shows (used by /api/requests/tmdb-search)."""
        cleaned = query.strip()
        if not cleaned or not self.api_key:
            return []
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                url = f"{self.base_url}/search/multi"
                params = {"api_key": self.api_key, "query": cleaned}
                async with session.get(url, params=params) as resp:
                    if resp.status != 200:
                        return []
                    data = await resp.json()
                results = []
                for item in (data.get("results") or []):
                    mtype = item.get("media_type")
                    if mtype not in ("movie", "tv"):
                        continue
                    rel = item.get("release_date") or item.get("first_air_date") or ""
                    year = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
                    results.append(
                        {
                            "tmdb_id": int(item["id"]),
                            "media_type": mtype,
                            "title": item.get("title") or item.get("name") or "",
                            "release_year": year,
                            "poster_path": item.get("poster_path") or "",
                            "overview": item.get("overview") or "",
                        }
                    )
                    if len(results) >= limit:
                        break
                return results
        except Exception as exc:
            logger.warning("TMDb multi search failed for %r: %s", cleaned, exc)
            return []
