"""TMDb API v3 client with 4-step fallback ladder and poster-preferring candidate selection."""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple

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

    @staticmethod
    def _pick_best_candidate(results: List[Dict[str, Any]], default_type: str) -> Optional[Tuple[int, str]]:
        """Prefer candidates with a non-empty poster_path and valid movie/tv media_type."""
        valid = []
        for item in results:
            mtype = item.get("media_type") or default_type
            if mtype not in ("movie", "tv"):
                continue
            valid.append((item, mtype))
        if not valid:
            return None
        # Prefer first candidate with a poster_path
        for item, mtype in valid:
            if item.get("poster_path"):
                return int(item["id"]), mtype
        return int(valid[0][0]["id"]), valid[0][1]

    async def _search_step(
        self, session: aiohttp.ClientSession, endpoint: str, params: Dict[str, Any], default_type: str
    ) -> Optional[Tuple[int, str]]:
        url = f"{self.base_url}/{endpoint}"
        async with session.get(url, params=params) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            return self._pick_best_candidate(data.get("results") or [], default_type)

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
                resolved_id = tmdb_id_override
                resolved_type = media_type

                if resolved_id is None:
                    # Step 1: /search/{media_type} with query + year
                    if year:
                        params = {"api_key": self.api_key, "query": title}
                        params["year" if media_type == "movie" else "first_air_date_year"] = year
                        hit = await self._search_step(session, f"search/{media_type}", params, media_type)
                        if hit:
                            resolved_id, resolved_type = hit

                    # Step 2: /search/{media_type} with query ONLY (handles Dec/Jan year mismatch)
                    if resolved_id is None:
                        hit = await self._search_step(
                            session, f"search/{media_type}", {"api_key": self.api_key, "query": title}, media_type
                        )
                        if hit:
                            resolved_id, resolved_type = hit

                    # Step 3: /search/multi with query (catches movie vs TV misdetection)
                    if resolved_id is None:
                        hit = await self._search_step(
                            session, "search/multi", {"api_key": self.api_key, "query": title}, media_type
                        )
                        if hit:
                            resolved_id, resolved_type = hit

                    # Step 4: Drop trailing extra word if query has >3 words
                    words = title.split()
                    if resolved_id is None and len(words) > 3:
                        trimmed = " ".join(words[:-1])
                        hit = await self._search_step(
                            session, "search/multi", {"api_key": self.api_key, "query": trimmed}, media_type
                        )
                        if hit:
                            resolved_id, resolved_type = hit

                if resolved_id is None:
                    return self._fallback_metadata(title, year, media_type)

                detail_url = f"{self.base_url}/{resolved_type}/{resolved_id}"
                params = {
                    "api_key": self.api_key,
                    "append_to_response": "credits,videos,similar",
                }
                async with session.get(detail_url, params=params) as resp:
                    if resp.status != 200:
                        return self._fallback_metadata(title, year, resolved_type, resolved_id)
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
                    "media_type": resolved_type,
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
