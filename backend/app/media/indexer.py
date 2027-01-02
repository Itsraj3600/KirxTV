"""Channel & local media indexer: parses filenames, fetches TMDb metadata, deduplicates on file_unique_id."""

from __future__ import annotations

import asyncio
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
        self._bg_task: Optional[asyncio.Task] = None
        self._stop_requested: bool = False

    @property
    def is_running(self) -> bool:
        return self._bg_task is not None and not self._bg_task.done()

    def request_stop(self) -> None:
        self._stop_requested = True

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

    async def _save_checkpoint(
        self,
        chat_id: int,
        last_message_id: int,
        status: str,
        indexed_delta: int = 0,
        dup_delta: int = 0,
        skip_delta: int = 0,
        last_error: str = "",
    ) -> None:
        await self.db.conn.execute(
            """
            INSERT INTO indexer_state (
                chat_id, last_message_id, status, indexed_count, duplicate_count, skipped_count, last_error, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(chat_id) DO UPDATE SET
                last_message_id = MAX(indexer_state.last_message_id, excluded.last_message_id),
                status = excluded.status,
                indexed_count = indexer_state.indexed_count + ?,
                duplicate_count = indexer_state.duplicate_count + ?,
                skipped_count = indexer_state.skipped_count + ?,
                last_error = excluded.last_error,
                updated_at = datetime('now');
            """,
            (
                chat_id,
                last_message_id,
                status,
                indexed_delta,
                dup_delta,
                skip_delta,
                last_error,
                indexed_delta,
                dup_delta,
                skip_delta,
            ),
        )
        await self.db.conn.commit()

    async def get_status(self) -> Dict[str, Any]:
        cur = await self.db.conn.execute(
            "SELECT * FROM indexer_state ORDER BY updated_at DESC;"
        )
        return {
            "running": self.is_running,
            "channels": [dict(r) for r in await cur.fetchall()],
        }

    async def index_telegram_channel(
        self,
        client: Any,
        chat_id: int,
        start_id: Optional[int] = None,
        end_id: int = 100000,
        max_empty_batches: int = 10,
    ) -> Dict[str, Any]:
        """Resumable 50,000+ file channel scanner with FloodWait backoff & per-batch checkpoints."""
        if start_id is None:
            cur = await self.db.conn.execute(
                "SELECT last_message_id FROM indexer_state WHERE chat_id = ?;", (chat_id,)
            )
            row = await cur.fetchone()
            start_id = (int(row["last_message_id"]) + 1) if row else 1

        indexed = 0
        duplicates = 0
        skipped = 0
        empty_batches = 0
        batch_size = 200
        last_seen_id = start_id - 1

        await self._save_checkpoint(chat_id, last_seen_id, "running")

        for chunk_start in range(start_id, end_id + 1, batch_size):
            if self._stop_requested:
                await self._save_checkpoint(chat_id, last_seen_id, "paused")
                return {
                    "chat_id": chat_id,
                    "status": "paused",
                    "last_message_id": last_seen_id,
                    "indexed": indexed,
                    "duplicates": duplicates,
                    "skipped": skipped,
                }

            ids = list(range(chunk_start, min(chunk_start + batch_size, end_id + 1)))
            messages = None
            for attempt in range(3):
                try:
                    messages = await client.get_messages(chat_id, ids)
                    break
                except Exception as exc:
                    wait_sec = getattr(exc, "value", None)
                    if isinstance(wait_sec, (int, float)) and attempt < 2:
                        logger.warning("FloodWait %ss on channel %s; sleeping...", wait_sec, chat_id)
                        await asyncio.sleep(min(float(wait_sec) + 1.0, 60.0))
                        continue
                    logger.warning("Channel %s batch %d-%d failed: %s", chat_id, ids[0], ids[-1], exc)
                    await self._save_checkpoint(chat_id, last_seen_id, "error", last_error=str(exc))
                    break

            if messages is None:
                continue
            if not isinstance(messages, list):
                messages = [messages]

            non_empty = [m for m in messages if m is not None and not getattr(m, "empty", False)]
            if not non_empty:
                empty_batches += 1
                if empty_batches >= max_empty_batches:
                    break
                continue

            empty_batches = 0
            b_idx = 0
            b_dup = 0
            b_skip = 0

            for msg in non_empty:
                last_seen_id = max(last_seen_id, int(msg.id))
                media = getattr(msg, "video", None) or getattr(msg, "document", None)
                if media is None:
                    b_skip += 1
                    continue
                mime = getattr(media, "mime_type", "") or ""
                fname = getattr(media, "file_name", "") or getattr(msg, "caption", "") or ""
                if not fname:
                    b_skip += 1
                    continue
                if not (
                    mime.startswith("video/")
                    or any(fname.lower().endswith(ext) for ext in (".mkv", ".mp4", ".avi", ".mov", ".webm"))
                ):
                    b_skip += 1
                    continue
                res = await self.index_item(
                    RawMediaItem(
                        source_type="telegram",
                        source_ref=f"{chat_id}:{msg.id}",
                        file_unique_id=str(media.file_unique_id),
                        file_name=fname,
                        file_size=int(getattr(media, "file_size", 0) or 0),
                        mime_type=mime or "video/x-matroska",
                        duration_sec=int(getattr(media, "duration", 0) or 0),
                    )
                )
                if res["status"] == "indexed":
                    b_idx += 1
                else:
                    b_dup += 1

            indexed += b_idx
            duplicates += b_dup
            skipped += b_skip
            await self._save_checkpoint(
                chat_id, last_seen_id, "running", b_idx, b_dup, b_skip
            )
            await asyncio.sleep(0.05)  # Yield to event loop so streaming stays responsive

        await self._save_checkpoint(chat_id, last_seen_id, "completed")
        return {
            "chat_id": chat_id,
            "status": "completed",
            "last_message_id": last_seen_id,
            "indexed": indexed,
            "duplicates": duplicates,
            "skipped": skipped,
        }

    def start_background_index(
        self,
        client: Any,
        channels: List[int],
        start_id: Optional[int] = None,
        end_id: int = 100000,
    ) -> bool:
        """Start resumable indexing in the background so HTTP requests never time out."""
        if self.is_running:
            return False
        self._stop_requested = False

        async def _runner() -> None:
            for cid in channels:
                if self._stop_requested:
                    break
                await self.index_telegram_channel(
                    client, cid, start_id=start_id, end_id=end_id
                )

        self._bg_task = asyncio.create_task(_runner())
        return True
