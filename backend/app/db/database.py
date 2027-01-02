"""Async SQLite connection manager with WAL, FTS5, and 1 GB size guard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

import aiosqlite

SCHEMA_PATH = Path(__file__).parent / "schema.sql"


class Database:
    """Embedded SQLite 3 + FTS5 manager enforcing <= 1 GB hard cap."""

    def __init__(self, db_path: str, max_page_count: int = 230000) -> None:
        self.db_path = db_path
        self.max_page_count = max_page_count
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self) -> aiosqlite.Connection:
        if self._conn is not None:
            return self._conn

        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        conn = await aiosqlite.connect(self.db_path)
        conn.row_factory = aiosqlite.Row
        await self._apply_pragmas(conn)
        await self._run_migrations(conn)
        self._conn = conn
        await self._ensure_fts_synced()
        return conn

    async def _ensure_fts_synced(self) -> None:
        """Auto-rebuild media_fts on startup if out of sync with titles."""
        cur_t = await self.conn.execute("SELECT COUNT(*) FROM titles;")
        t_count = (await cur_t.fetchone())[0]
        cur_f = await self.conn.execute("SELECT COUNT(*) FROM media_fts;")
        f_count = (await cur_f.fetchone())[0]
        if t_count != f_count:
            cur_ids = await self.conn.execute("SELECT tmdb_id FROM titles;")
            for r in await cur_ids.fetchall():
                await self.rebuild_fts_for_title(int(r["tmdb_id"]))

    async def _apply_pragmas(self, conn: aiosqlite.Connection) -> None:
        # Must set auto_vacuum before creating tables on a fresh DB
        await conn.execute("PRAGMA auto_vacuum = INCREMENTAL;")
        await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.execute("PRAGMA synchronous = NORMAL;")
        await conn.execute("PRAGMA temp_store = MEMORY;")
        await conn.execute("PRAGMA mmap_size = 268435456;")  # 256 MB
        await conn.execute("PRAGMA cache_size = -64000;")  # 64 MB
        await conn.execute("PRAGMA foreign_keys = ON;")
        await conn.execute(f"PRAGMA max_page_count = {int(self.max_page_count)};")
        await conn.commit()

    async def _run_migrations(self, conn: aiosqlite.Connection) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        await conn.executescript(schema_sql)
        # Idempotent column migration for existing databases
        cur = await conn.execute("PRAGMA table_info(app_releases);")
        cols = {r["name"] for r in await cur.fetchall()}
        if "file_size_bytes" not in cols:
            await conn.execute(
                "ALTER TABLE app_releases ADD COLUMN file_size_bytes INTEGER NOT NULL DEFAULT 0;"
            )
        await conn.commit()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected. Call await db.connect() first.")
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def get_size_stats(self) -> Dict[str, Any]:
        """Return current DB size vs hard max_page_count cap."""
        cur = await self.conn.execute("PRAGMA page_count;")
        page_count = (await cur.fetchone())[0]
        cur = await self.conn.execute("PRAGMA page_size;")
        page_size = (await cur.fetchone())[0]
        cur = await self.conn.execute("PRAGMA max_page_count;")
        max_pages = (await cur.fetchone())[0]
        cur = await self.conn.execute("PRAGMA journal_mode;")
        journal_mode = (await cur.fetchone())[0]

        used_bytes = page_count * page_size
        max_bytes = max_pages * page_size
        usage_pct = round((used_bytes / max_bytes) * 100, 2) if max_bytes > 0 else 0.0
        return {
            "page_count": page_count,
            "page_size": page_size,
            "max_page_count": max_pages,
            "used_bytes": used_bytes,
            "max_bytes": max_bytes,
            "usage_percent": usage_pct,
            "journal_mode": journal_mode,
        }

    async def maintenance(self) -> None:
        """Prune expired sessions, run incremental vacuum, and optimize FTS5."""
        await self.conn.execute(
            "DELETE FROM sessions WHERE revoked_at IS NOT NULL AND revoked_at < datetime('now', '-30 days');"
        )
        await self.conn.execute("PRAGMA incremental_vacuum;")
        await self.conn.execute("INSERT INTO media_fts(media_fts) VALUES('optimize');")
        await self.conn.commit()

    async def rebuild_fts_for_title(self, tmdb_id: int) -> None:
        """Keep media_fts synchronized for a specific title and its indexed media_files."""
        cur = await self.conn.execute(
            "SELECT tmdb_id, title, original_title, cast_json FROM titles WHERE tmdb_id = ?;",
            (tmdb_id,),
        )
        row = await cur.fetchone()
        if row is None:
            return

        cur_files = await self.conn.execute(
            "SELECT file_name FROM media_files WHERE tmdb_id = ?;",
            (tmdb_id,),
        )
        file_names = " ".join(r["file_name"] for r in await cur_files.fetchall())

        try:
            cast_list = json.loads(row["cast_json"] or "[]")
            cast_text = " ".join(
                item.get("name", str(item)) if isinstance(item, dict) else str(item)
                for item in cast_list
            )
        except Exception:
            cast_text = ""

        await self.conn.execute("DELETE FROM media_fts WHERE tmdb_id = ?;", (tmdb_id,))
        await self.conn.execute(
            "INSERT INTO media_fts (tmdb_id, title, original_title, cast_text, file_names) VALUES (?, ?, ?, ?, ?);",
            (tmdb_id, row["title"], row["original_title"], cast_text, file_names),
        )
        await self.conn.commit()
