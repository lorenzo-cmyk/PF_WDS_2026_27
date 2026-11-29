"""
Reading and writing the snapshot's bookkeeping files: atomic file writes and provenance
sidecars (.json). The raw pages themselves are written by the commands, as bytes.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def write_atomic(path: Path, data: bytes) -> None:
    """Write `data` via a .part file, so an interrupted write never leaves a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_meta(path: Path, meta: dict) -> None:
    """Write a provenance sidecar (indented JSON)."""
    write_atomic(path, (json.dumps(meta, indent=1, ensure_ascii=False) + "\n").encode())


def read_meta(path: Path) -> dict | None:
    """Read a provenance sidecar; None if it is missing or unreadable.

    The page is then treated as not saved and downloaded again."""
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.debug("no usable provenance in %s: %s", path, e)
        return None
    return meta if isinstance(meta, dict) else None
