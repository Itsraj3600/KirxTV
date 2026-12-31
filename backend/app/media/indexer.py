"""Channel & local media indexer: parses filenames, fetches TMDb metadata, deduplicates on file_unique_id."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.db.database import Database
from app.metadata.parser import ParsedMedia, parse_filename
from app.metadata.tmdb import TMDbClient

logger = logging.getLogger("kirxtv.indexer")


@dataclass
class RawMediaItem:
    source_type: str  # 'telegram' | 'local' | 's3'
    source_ref: str
    file_unique_id: str
    file_name: str
    file_size: int
    mime_type: str = "video/x-matroska"
    duration_sec: int = 0
    tmdb_id_override: Optional[int] = None


class MediaIndexer:
    """Indexes media items into SQLite titles + media_files + media_fts."""

    def __init__(self, db: Database, tmdb: TMDbClient) -> None:
        self.db = db
        self.tmdb = tmdb

    async def index_item(self, item: RawMediaItem) -> Dict[str, Any]:
        """Parse filename, resolve TMDb title, insert/deduplicate media_file, and update FTS5."""
        # Deduplicate strictly on file_unique_id
        cur = await self.db.conn.execute(
            "SELECT id, tmdb_id FROM media_files WHERE file_unique_id = ?;",
            (item.file_unique_id,),
        )
        existing = await cur.fetchone()
        if existing is not None:
            return {
                "status": "duplicate",
                "media_file_id": existing["id"],
                "tmdb_id": existing["tmdb_id"],
            }

        parsed: ParsedMedia = parse_filename(item.file_name)
        meta = await self.tmdb.resolve_title(
            title=parsed.title,
            year=parsed.year,
            media_type=parsed.media_type,
            tmdb_id_override=item.tmdb_id_override,
        )

        tmdb_id = int(meta["tmdb_id"])
        await self.db.conn.execute(
            """
            INSERT INTO titles (
                tmdb_id, media_type, title, original_title, overview, release_date,
                poster_path, backdrop_path, vote_average, genres_json, languages_json,
                cast_json, trailer_youtube_key, similar_tmdb_ids_json, is_upcoming,
                available_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, datetime('now'), datetime('now'))
            ON CONFLICT(tmdb_id) DO UPDATE SET
                title = excluded.title,
                original_title = excluded.original_title,
                overview = excluded.overview,
                poster_path = excluded.poster_path,
                backdrop_path = excluded.backdrop_path,
                vote_average = excluded.vote_average,
                genres_json = excluded.genres_json,
                cast_json = excluded.cast_json,
                trailer_youtube_key = excluded.trailer_youtube_key,
                is_upcoming = 0,
                available_at = COALESCE(titles.available_at, datetime('now')),
                updated_at = datetime('now');
            """,
            (
                tmdb_id,
                meta["media_type"],
                meta["title"],
                meta.get("original_title", meta["title"]),
                meta.get("overview", ""),
                meta.get("release_date", ""),
                meta.get("poster_path", ""),
                meta.get("backdrop_path", ""),
                float(meta.get("vote_average", 0.0)),
                json.dumps(meta.get("genres", [])),
                json.dumps(parsed.languages or meta.get("languages", [])),
                json.dumps(meta.get("cast", [])),
                meta.get("trailer_youtube_key", ""),
                json.dumps(meta.get("similar_tmdb_ids", [])),
            ),
        )

        cur_ins = await self.db.conn.execute(
            """
            INSERT INTO media_files (
                tmdb_id, season_num, episode_num, source_type, source_ref,
                file_unique_id, file_name, file_size, mime_type, quality,
                audio_langs_json, codec, duration_sec
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                tmdb_id,
                parsed.season,
                parsed.episode,
                item.source_type,
                item.source_ref,
                item.file_unique_id,
                item.file_name,
                item.file_size,
                item.mime_type,
                parsed.quality,
                json.dumps(parsed.languages),
                parsed.codec,
                item.duration_sec,
            ),
        )
        media_file_id = cur_ins.lastrowid
        # Auto-fulfill any open movie_requests for this tmdb_id
        await self.db.conn.execute(
            """
            UPDATE movie_requests
            SET status = 'fulfilled', fulfilled_at = datetime('now')
            WHERE tmdb_id = ? AND status = 'open';
            """,
            (tmdb_id,),
        )
        await self.db.conn.commit()
        await self.db.rebuild_fts_for_title(tmdb_id)

        return {
            "status": "indexed",
            "media_file_id": media_file_id,
            "tmdb_id": tmdb_id,
            "title": meta["title"],
            "quality": parsed.quality,
        }

    async def index_batch(self, items: List[RawMediaItem]) -> Dict[str, int]:
        indexed = 0
        duplicates = 0
        for item in items:
            res = await self.index_item(item)
            if res["status"] == "indexed":
                indexed += 1
            else:
                duplicates += 1
        return {"indexed": indexed, "duplicates": duplicates}
