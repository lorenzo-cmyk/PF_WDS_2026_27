"""Small helpers shared by the scraper's modules."""

from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timezone


def log(msg: str) -> None:
    """Print a progress message to stderr (stdout is left free)."""
    print(msg, file=sys.stderr, flush=True)


def utcnow() -> datetime:
    """Current time, UTC, timezone-aware."""
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    """Format a datetime as '2026-11-14T12:00:00Z'."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(data: bytes) -> str:
    """Hex SHA-256 of the bytes."""
    return hashlib.sha256(data).hexdigest()


def text(data: bytes) -> str:
    """Decode bytes as text, for the page checks only (files are always saved as bytes)."""
    return data.decode("utf-8", errors="replace")
