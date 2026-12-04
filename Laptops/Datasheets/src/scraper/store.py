"""
Reading and writing the snapshot's bookkeeping files: atomic file writes and provenance
sidecars (.json). The raw pages themselves are written by the commands, as bytes.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .config import FAILED_TSV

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


FAILED_COLUMNS = ("failed_at", "id", "reason")


def read_failed() -> dict[int, dict]:
    """Read failed.tsv into {page id: its latest failure}; {} if there is none."""
    if not FAILED_TSV.exists():
        return {}
    out = {}
    for line in FAILED_TSV.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[1].isdigit():
            out[int(parts[1])] = dict(zip(FAILED_COLUMNS, parts))
    return out


def write_failed(failed: dict[int, dict]) -> None:
    """Rewrite failed.tsv; the file is removed when nothing is failing."""
    if not failed:
        FAILED_TSV.unlink(missing_ok=True)
        return
    lines = ["\t".join(FAILED_COLUMNS)]
    lines += [
        "\t".join(str(f[column]).replace("\t", " ").replace("\n", " ") for column in FAILED_COLUMNS)
        for f in failed.values()
    ]
    write_atomic(FAILED_TSV, ("\n".join(lines) + "\n").encode())
