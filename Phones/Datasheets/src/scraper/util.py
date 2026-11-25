"""Small helpers shared by the scraper's modules."""

from __future__ import annotations

import hashlib
import logging
import sys
from datetime import datetime, timezone


def configure_logging(level: int = logging.INFO) -> None:
    """Send log records to stderr as bare messages (stdout is left free for real output).

    Called once, by the command-line entry points; the modules only log."""
    logging.basicConfig(level=level, format="%(message)s", stream=sys.stderr)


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
