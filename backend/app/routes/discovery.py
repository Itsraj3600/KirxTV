"""Discovery, FTS5 instant search, and zero-trust title detail endpoints."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.db.database import Database
from app.deps import AuthContext, get_db, get_optional_auth, get_user_active_plan

router = APIRouter(prefix="/api", tags=["discovery"])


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

    return {
        "hero": recently_added[0] if recently_added else None,
        "continue_watching": continue_watching,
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
    """<5 ms FTS5 instant search with optional language and quality filters."""
    fts_expr = _build_fts_query(q)
    params: List[Any] = []

    if fts_expr:
        sql = """
        SELECT DISTINCT t.*
        FROM media_fts f
        JOIN titles t ON t.tmdb_id = f.tmdb_id
        LEFT JOIN media_files mf ON mf.tmdb_id = t.tmdb_id
        WHERE media_fts MATCH ?
        """
        params.append(fts_expr)
    else:
        sql = """
        SELECT DISTINCT t.*
        FROM titles t
        LEFT JOIN media_files mf ON mf.tmdb_id = t.tmdb_id
        WHERE 1=1
        """

    if quality:
        sql += " AND mf.quality = ?"
        params.append(quality)
    if lang:
        sql += " AND (LOWER(mf.audio_langs_json) LIKE ? OR LOWER(t.languages_json) LIKE ?)"
        like = f"%{lang.lower()}%"
        params.extend([like, like])

    sql += " ORDER BY t.vote_average DESC, t.updated_at DESC LIMIT ?;"
    params.append(limit)

    cur = await db.conn.execute(sql, params)
    results = [_serialize_title(r) for r in await cur.fetchall()]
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
