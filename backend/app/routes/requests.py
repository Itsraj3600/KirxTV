"""Coming Soon reminders and Movie Request voting/auto-fulfillment endpoints."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.db.database import Database
from app.deps import AuthContext, get_db, require_auth
from app.metadata.tmdb import TMDbClient

router = APIRouter(prefix="/api", tags=["requests"])


@router.get("/requests/tmdb-search")
async def search_tmdb_for_request(
    request: Request,
    q: str = Query(min_length=1, max_length=120),
    _auth: AuthContext = Depends(require_auth),
):
    tmdb: TMDbClient = request.app.state.tmdb
    results = await tmdb.search_multi(q)
    return {"query": q, "results": results}


class CreateMovieRequest(BaseModel):
    tmdb_id: int = Field(gt=0)
    media_type: Literal["movie", "tv"] = "movie"
    title: str = Field(min_length=1, max_length=200)
    release_year: Optional[int] = None
    poster_path: str = ""


@router.get("/upcoming")
async def list_upcoming(db: Database = Depends(get_db)):
    cur = await db.conn.execute(
        """
        SELECT tmdb_id, media_type, title, overview, release_date, poster_path,
               backdrop_path, trailer_youtube_key, available_at
        FROM titles
        WHERE is_upcoming = 1
        ORDER BY COALESCE(available_at, release_date) ASC
        LIMIT 50;
        """
    )
    return {"upcoming": [dict(r) for r in await cur.fetchall()]}


@router.post("/upcoming/{tmdb_id}/remind")
async def toggle_reminder(
    tmdb_id: int,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute("SELECT 1 FROM titles WHERE tmdb_id = ?;", (tmdb_id,))
    if await cur.fetchone() is None:
        raise HTTPException(status_code=404, detail="Title not found")

    await db.conn.execute(
        "INSERT OR IGNORE INTO upcoming_reminders (user_id, tmdb_id) VALUES (?, ?);",
        (auth.user_id, tmdb_id),
    )
    await db.conn.commit()
    return {"status": "reminder_set", "tmdb_id": tmdb_id}


@router.post("/requests")
async def create_or_upvote_request(
    body: CreateMovieRequest,
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        "SELECT tmdb_id, vote_count, status FROM movie_requests WHERE tmdb_id = ?;",
        (body.tmdb_id,),
    )
    existing = await cur.fetchone()
    if existing is None:
        await db.conn.execute(
            """
            INSERT INTO movie_requests (tmdb_id, media_type, title, release_year, poster_path, vote_count, status)
            VALUES (?, ?, ?, ?, ?, 1, 'open');
            """,
            (body.tmdb_id, body.media_type, body.title, body.release_year, body.poster_path),
        )
        await db.conn.execute(
            "INSERT OR IGNORE INTO request_votes (user_id, tmdb_id) VALUES (?, ?);",
            (auth.user_id, body.tmdb_id),
        )
        await db.conn.commit()
        return {"status": "requested", "tmdb_id": body.tmdb_id, "vote_count": 1}

    cur_v = await db.conn.execute(
        "INSERT OR IGNORE INTO request_votes (user_id, tmdb_id) VALUES (?, ?);",
        (auth.user_id, body.tmdb_id),
    )
    if cur_v.rowcount > 0:
        await db.conn.execute(
            "UPDATE movie_requests SET vote_count = vote_count + 1 WHERE tmdb_id = ?;",
            (body.tmdb_id,),
        )
    await db.conn.commit()
    cur_new = await db.conn.execute(
        "SELECT vote_count, status FROM movie_requests WHERE tmdb_id = ?;", (body.tmdb_id,)
    )
    row = await cur_new.fetchone()
    return {
        "status": row["status"],
        "tmdb_id": body.tmdb_id,
        "vote_count": int(row["vote_count"]),
    }


@router.get("/requests/mine")
async def my_requests(
    auth: AuthContext = Depends(require_auth),
    db: Database = Depends(get_db),
):
    cur = await db.conn.execute(
        """
        SELECT mr.*
        FROM request_votes rv
        JOIN movie_requests mr ON mr.tmdb_id = rv.tmdb_id
        WHERE rv.user_id = ?
        ORDER BY mr.created_at DESC;
        """,
        (auth.user_id,),
    )
    return {"requests": [dict(r) for r in await cur.fetchall()]}
