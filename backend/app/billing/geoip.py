"""Local MaxMind GeoLite2-Country resolver (zero external IP API calls)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("kirxtv.geoip")

SUPPORTED_COUNTRIES = {"CA", "IN"}


class GeoIPResolver:
    def __init__(self, mmdb_path: str = "") -> None:
        self._reader = None
        if mmdb_path and Path(mmdb_path).is_file():
            try:
                import geoip2.database

                self._reader = geoip2.database.Reader(mmdb_path)
                logger.info("Loaded GeoLite2-Country database from %s", mmdb_path)
            except Exception as exc:
                logger.warning("Failed to load GeoIP DB (%s): %s", mmdb_path, exc)

    def resolve_country(self, ip: Optional[str], hint: Optional[str] = None) -> str:
        """Return 'CA', 'IN', or 'DEFAULT'."""
        if hint and hint.upper() in SUPPORTED_COUNTRIES:
            return hint.upper()
        if not ip or self._reader is None:
            return "DEFAULT"
        try:
            resp = self._reader.country(ip)
            iso = (resp.country.iso_code or "").upper()
            return iso if iso in SUPPORTED_COUNTRIES else "DEFAULT"
        except Exception:
            return "DEFAULT"

    def close(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None
