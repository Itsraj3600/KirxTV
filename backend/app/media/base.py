"""Abstract MediaSource interface + LocalMediaSource + Registry."""

from __future__ import annotations

import mimetypes
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Dict, Optional


@dataclass(frozen=True)
class MediaInfo:
    source_ref: str
    file_size: int
    mime_type: str
    file_name: str


class MediaSource(ABC):
    """Abstract streaming backend (Telegram, Local disk, S3, Storage Box)."""

    source_type: str

    async def start(self) -> None:
        """Initialize connections/clients."""

    async def stop(self) -> None:
        """Gracefully close connections/clients."""

    @abstractmethod
    async def get_info(self, source_ref: str) -> MediaInfo:
        """Return size and mime type for a given source_ref."""

    @abstractmethod
    async def stream_range(
        self, source_ref: str, start: int, end: int
    ) -> AsyncIterator[bytes]:
        """Yield bytes for inclusive byte range [start, end]."""
        yield b""  # pragma: no cover


class LocalMediaSource(MediaSource):
    """Local filesystem MediaSource for dev, testing, and future hot-cache."""

    source_type = "local"

    def __init__(self, root_dir: str, chunk_size: int = 524288) -> None:
        self.root = Path(root_dir).resolve()
        self.chunk_size = chunk_size

    def _resolve_safe(self, source_ref: str) -> Path:
        candidate = (self.root / source_ref).resolve()
        if not str(candidate).startswith(str(self.root)):
            raise PermissionError("Path traversal outside local media root is forbidden")
        if not candidate.is_file():
            raise FileNotFoundError(f"Media file not found: {source_ref}")
        return candidate

    async def get_info(self, source_ref: str) -> MediaInfo:
        path = self._resolve_safe(source_ref)
        mime, _ = mimetypes.guess_type(path.name)
        return MediaInfo(
            source_ref=source_ref,
            file_size=path.stat().st_size,
            mime_type=mime or "application/octet-stream",
            file_name=path.name,
        )

    async def stream_range(
        self, source_ref: str, start: int, end: int
    ) -> AsyncIterator[bytes]:
        path = self._resolve_safe(source_ref)
        remaining = end - start + 1
        with path.open("rb") as fh:
            fh.seek(start)
            while remaining > 0:
                to_read = min(self.chunk_size, remaining)
                chunk = fh.read(to_read)
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk


class MediaRegistry:
    """Maps source_type ('telegram', 'local', 's3') to its MediaSource instance."""

    def __init__(self) -> None:
        self._sources: Dict[str, MediaSource] = {}

    def register(self, source: MediaSource) -> None:
        self._sources[source.source_type] = source

    def get(self, source_type: str) -> Optional[MediaSource]:
        return self._sources.get(source_type)

    async def start_all(self) -> None:
        for src in self._sources.values():
            await src.start()

    async def stop_all(self) -> None:
        for src in self._sources.values():
            await src.stop()
