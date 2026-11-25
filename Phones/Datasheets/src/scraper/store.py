"""
Reading and writing the snapshot's bookkeeping files: atomic file writes, provenance
sidecars (.json), phones.tsv (the devices in range) and failed.tsv (the phones that could
not be fetched). The raw pages themselves are written by the commands, as bytes.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .config import FAILED_COLUMNS, FAILED_TSV, PHONES_TSV, TSV_COLUMNS

logger = logging.getLogger(__name__)


def _cell(value) -> str:
    """A TSV cell: tabs and line breaks (an error message can have them) become spaces."""
    return " ".join(str(value).split())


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

    The phone is then treated as not saved and downloaded again."""
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.debug("no usable provenance in %s: %s", path, e)
        return None
    return meta if isinstance(meta, dict) else None


def read_tsv(path: Path = PHONES_TSV) -> dict[str, dict]:
    """Read a TSV with a header line into {slug: row}; {} if it is missing or empty."""
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return {}
    header = lines[0].split("\t")
    rows = (dict(zip(header, ln.split("\t"))) for ln in lines[1:] if ln)
    out = {}
    for n, r in enumerate(rows, 2):
        if r.get("slug"):
            out[r["slug"]] = r
        else:
            logger.warning("%s line %d has no slug: skipped", path.name, n)
    return out


def write_tsv(rows: dict[str, dict], path: Path = PHONES_TSV) -> None:
    """Write phones.tsv: TSV_COLUMNS, rows sorted by brand and slug."""
    out = ["\t".join(TSV_COLUMNS)]
    for r in sorted(rows.values(), key=lambda r: (r["brand"], r["slug"])):
        out.append("\t".join(_cell(r.get(c, "")) for c in TSV_COLUMNS))
    write_atomic(path, ("\n".join(out) + "\n").encode())


def read_failed() -> dict[str, dict]:
    """Read failed.tsv into {slug: latest failure} (old append-only files are read too)."""
    if not FAILED_TSV.exists():
        return {}
    out = {}
    for ln in FAILED_TSV.read_text(encoding="utf-8").splitlines():
        parts = ln.split("\t", 2)
        if len(parts) == 3 and parts[0] != FAILED_COLUMNS[0]:
            out[parts[1]] = dict(zip(FAILED_COLUMNS, parts))
    return out


def write_failed(failed: dict[str, dict]) -> None:
    """Rewrite failed.tsv; the file is removed when nothing is failing."""
    if not failed:
        FAILED_TSV.unlink(missing_ok=True)
        return
    lines = ["\t".join(FAILED_COLUMNS)]
    lines += ["\t".join(_cell(f[c]) for c in FAILED_COLUMNS) for f in failed.values()]
    write_atomic(FAILED_TSV, ("\n".join(lines) + "\n").encode())
