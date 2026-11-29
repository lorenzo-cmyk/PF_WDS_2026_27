"""`status`: what is saved, from where, and how old it is."""

from __future__ import annotations

import logging

from .config import DATA, INDEX_FILE, LIBRARY_DIR
from .net import Net
from .store import read_meta

logger = logging.getLogger(__name__)


def cmd_status(_net: Net, _args) -> None:
    """Run `status`: say whether the library index is saved, and where it came from.
    Reads files only."""
    page = LIBRARY_DIR / f"{INDEX_FILE}.html"
    meta = read_meta(LIBRARY_DIR / f"{INDEX_FILE}.json")
    if meta is None or not page.exists():
        logger.info("library index: not saved (run `discover`)")
        return
    source = meta.get("source", "live")
    origin = f"Wayback capture of {meta['snapshot'][:10]}" if source == "wayback" else "the site"
    logger.info(
        "library index: saved %s from %s (%d KB, the page announces %s notebooks), %s",
        meta.get("downloaded_at", "?")[:10],
        origin,
        meta.get("bytes", 0) // 1024,
        meta.get("notebooks_found", "?"),
        page.relative_to(DATA.parent),
    )
    if source == "wayback":
        logger.info(
            "  the site was not used: %s; `discover --refresh` tries it again",
            meta.get("live_note"),
        )
