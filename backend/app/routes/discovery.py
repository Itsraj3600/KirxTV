"""Discovery, FTS5 instant search, and zero-trust title detail endpoints."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.db.database import Database
from app.deps import AuthContext, get_db, get_optional_auth, get_user_active_plan, require_auth

router = APIRouter(prefix="/api", tags=["discovery"])


class TasteOnboardingRequest(BaseModel):
    preferred_languages: List[str] = Field(default_factory=list, max_length=15)
    preferred_genres: List[str] = Field(default_factory=list, max_length=20)
    seed_tmdb_ids: List[int] = Field(default_factory=list, max_length=10)


@router.post("/onboarding/taste")
async def save_taste_profile(
    body: TasteOnboardingRequest,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    genre_weights = {g.strip(): 1.0 for g in body.preferred_genres if g.strip()}
    await db.conn.execute(
        """
        INSERT INTO taste_profiles (user_id, preferred_languages_json, genre_weights_json, seed_tmdb_ids_json, updated_at)
        VALUES (?, ?, ?, ?, datetime('now'))
        ON CONFLICT(user_id) DO UPDATE SET
            preferred_languages_json = excluded.preferred_languages_json,
            genre_weights_json = excluded.genre_weights_json,
            seed_tmdb_ids_json = excluded.seed_tmdb_ids_json,
            updated_at = datetime('now');
        """,
        (
            auth.user_id,
            json.dumps([l.strip() for l in body.preferred_languages if l.strip()]),
            json.dumps(genre_weights),
            json.dumps(body.seed_tmdb_ids),
        ),
    )
    await db.conn.commit()
    return {"status": "saved"}


def _serialize_title(row: Any) -> Dict[str, Any]:
    return {
        "tmdb_id": row["tmdb_id"],
        "media_type": row["media_type"],
        "title": row["title"],
        "original_title": row["original_title"],
        "overview": row["overview"],
        "release_date": row["release_date"],
        "poster_path": row["poster_path"],
        "backdrop_path": row["backdrop_path"],
        "vote_average": row["vote_average"],
        "genres": json.loads(row["genres_json"] or "[]"),
        "languages": json.loads(row["languages_json"] or "[]"),
        "cast": json.loads(row["cast_json"] or "[]"),
        "trailer_youtube_key": row["trailer_youtube_key"],
        "is_upcoming": bool(row["is_upcoming"]),
    }


def _build_fts_query(raw: str) -> str:
    tokens = [t for t in re.findall(r"[0-9A-Za-z\u00C0-\u024F\u0900-\u097F]+", raw) if t]
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"*' for tok in tokens)


@router.get("/home")
async def home_feed(
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Database = Depends(get_db),
):
    cur_recent = await db.conn.execute(
        """
        SELECT * FROM titles
        WHERE is_upcoming = 0
        ORDER BY COALESCE(available_at, updated_at) DESC
        LIMIT 20;
        """
    )
    recently_added = [_serialize_title(r) for r in await cur_recent.fetchall()]

    cur_top = await db.conn.execute(
        """
        SELECT * FROM titles
        WHERE is_upcoming = 0
        ORDER BY vote_average DESC, updated_at DESC
        LIMIT 20;
        """
    )
    trending = [_serialize_title(r) for r in await cur_top.fetchall()]

    continue_watching: List[Dict[str, Any]] = []
    for_you: List[Dict[str, Any]] = []
    if auth is not None:
        cur_cw = await db.conn.execute(
            """
            SELECT t.*, wp.season_num, wp.episode_num, wp.position_ms, wp.duration_ms
            FROM watch_progress wp
            JOIN titles t ON t.tmdb_id = wp.tmdb_id
            WHERE wp.user_id = ? AND wp.completed = 0
            ORDER BY wp.updated_at DESC
            LIMIT 15;
            """,
            (auth.user_id,),
        )
        for r in await cur_cw.fetchall():
            item = _serialize_title(r)
            item["progress"] = {
                "season_num": r["season_num"],
                "episode_num": r["episode_num"],
                "position_ms": r["position_ms"],
                "duration_ms": r["duration_ms"],
            }
            continue_watching.append(item)

        # Personalized For You rail based on taste_profiles (languages + genre weights)
        cur_tp = await db.conn.execute(
            "SELECT preferred_languages_json, genre_weights_json FROM taste_profiles WHERE user_id = ?;",
            (auth.user_id,),
        )
        tp = await cur_tp.fetchone()
        if tp is not None:
            pref_langs = {l.lower() for l in json.loads(tp["preferred_languages_json"] or "[]")}
            genre_weights = {
                k.lower(): float(v)
                for k, v in json.loads(tp["genre_weights_json"] or "{}").items()
            }
            scored = []
            for item in recently_added + trending:
                score = 0.0
                for g in item["genres"]:
                    score += genre_weights.get(g.lower(), 0.0) * 2.0
                for lang in item["languages"]:
                    if lang.lower() in pref_langs:
                        score += 1.5
                if score > 0:
                    scored.append((score, item["tmdb_id"], item))
            seen_ids = set()
            for _, tid, item in sorted(scored, key=lambda x: x[0], reverse=True):
                if tid not in seen_ids:
                    seen_ids.add(tid)
                    for_you.append(item)
                if len(for_you) >= 20:
                    break

    return {
        "hero": recently_added[0] if recently_added else None,
        "continue_watching": continue_watching,
        "for_you": for_you or trending[:10],
        "recently_added": recently_added,
        "trending": trending,
    }


@router.get("/search")
async def search_catalog(
    q: str = Query(default="", max_length=120),
    lang: Optional[str] = Query(default=None, max_length=32),
    quality: Optional[str] = Query(default=None, max_length=16),
    limit: int = Query(default=25, ge=1, le=100),
    db: Database = Depends(get_db),
):
    """<5 ms FTS5 instant search with LIKE + space/hyphen-normalized fallback."""
    cleaned_q = q.strip()
    fts_expr = _build_fts_query(cleaned_q)
    seen_ids: set[int] = set()
    results: List[Dict[str, Any]] = []

    def _apply_filters(sql: str, params: List[Any]) -> tuple[str, List[Any]]:
        if quality:
            sql += " AND mf.quality = ?"
            params.append(quality)
        if lang:
            sql += " AND (LOWER(mf.audio_langs_json) LIKE ? OR LOWER(t.languages_json) LIKE ?)"
            like = f"%{lang.lower()}%"
            params.extend([like, like])
        return sql, params

    # 1. FTS5 search first
    if fts_expr:
        sql = """
        SELECT DISTINCT t.*
        FROM media_fts f
        JOIN titles t ON t.tmdb_id = f.tmdb_id
        LEFT JOIN media_files mf ON mf.tmdb_id = t.tmdb_id
        WHERE media_fts MATCH ?
        """
        params: List[Any] = [fts_expr]
        sql, params = _apply_filters(sql, params)
        sql += " ORDER BY t.vote_average DESC, t.updated_at DESC LIMIT ?;"
        params.append(limit)
        cur = await db.conn.execute(sql, params)
        for r in await cur.fetchall():
            tid = int(r["tmdb_id"])
            if tid not in seen_ids:
                seen_ids.add(tid)
                results.append(_serialize_title(r))

    # 2. LIKE + space/hyphen-stripped fallback if FTS returned < 10 results (or empty query)
    if len(results) < min(10, limit):
        sql = """
        SELECT DISTINCT t.*
        FROM titles t
        LEFT JOIN media_files mf ON mf.tmdb_id = t.tmdb_id
        WHERE 1=1
        """
        params = []
        if cleaned_q:
            like_q = f"%{cleaned_q.lower()}%"
            norm_q = f"%{re.sub(r'[\\s\\-_.:]+', '', cleaned_q.lower())}%"
            sql += """
            AND (
                LOWER(t.title) LIKE ?
                OR LOWER(t.original_title) LIKE ?
                OR LOWER(mf.file_name) LIKE ?
                OR REPLACE(REPLACE(REPLACE(LOWER(t.title), ' ', ''), '-', ''), ':', '') LIKE ?
            )
            """
            params.extend([like_q, like_q, like_q, norm_q])
        sql, params = _apply_filters(sql, params)
        sql += " ORDER BY t.vote_average DESC, t.updated_at DESC LIMIT ?;"
        params.append(limit)
        cur = await db.conn.execute(sql, params)
        for r in await cur.fetchall():
            tid = int(r["tmdb_id"])
            if tid not in seen_ids:
                seen_ids.add(tid)
                results.append(_serialize_title(r))
                if len(results) >= limit:
                    break

    return {"query": q, "count": len(results), "results": results}


@router.get("/titles/{tmdb_id}")
async def title_detail(
    tmdb_id: int,
    auth: Optional[AuthContext] = Depends(get_optional_auth),
    db: Database = Depends(get_db),
):
    """Return title metadata + trailer always; file quality list ONLY if subscribed (zero-trust)."""
    cur = await db.conn.execute("SELECT * FROM titles WHERE tmdb_id = ?;", (tmdb_id,))
    row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Title not found")

    payload = _serialize_title(row)
    has_active_sub = False
    if auth is not None:
        plan = await get_user_active_plan(db, auth.user_id)
        has_active_sub = plan.max_resolution > 0

    payload["can_stream"] = has_active_sub
    if not has_active_sub:
        # Zero-trust: unsubscribed users NEVER receive media_files IDs or source metadata
        payload["files"] = []
        return payload

    cur_files = await db.conn.execute(
        """
        SELECT id, season_num, episode_num, file_name, file_size, mime_type,
               quality, audio_langs_json, codec, duration_sec
        FROM media_files
        WHERE tmdb_id = ?
        ORDER BY season_num ASC, episode_num ASC, file_size DESC;
        """,
        (tmdb_id,),
    )
    files = []
    for f in await cur_files.fetchall():
        files.append(
            {
                "id": f["id"],
                "season_num": f["season_num"],
                "episode_num": f["episode_num"],
                "file_name": f["file_name"],
                "file_size": f["file_size"],
                "mime_type": f["mime_type"],
                "quality": f["quality"],
                "audio_langs": json.loads(f["audio_langs_json"] or "[]"),
                "codec": f["codec"],
                "duration_sec": f["duration_sec"],
            }
        )
    payload["files"] = files
    return payload
