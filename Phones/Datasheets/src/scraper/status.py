"""`status`: what is saved, from where, and what is missing."""

from __future__ import annotations

import logging
from collections import Counter

from .config import DATA, FAILED_TSV, PHONES_DIR
from .net import Net
from .store import read_failed, read_meta, read_tsv

logger = logging.getLogger(__name__)


def cmd_status(_net: Net, _args) -> None:
    """Run `status`: print how many phone pages are saved (by source), how many are
    missing or lack a picture, and the missing ones by brand. Reads files only."""
    rows = read_tsv()
    phones = {s: r for s, r in rows.items() if r.get("kind", "phone") == "phone"}
    src: Counter[str] = Counter()
    no_pic, missing = [], []
    for s in phones:
        meta = read_meta(PHONES_DIR / f"{s}.json")
        if meta is None or not (PHONES_DIR / f"{s}.html").exists():
            missing.append(s)
            continue
        src[meta.get("source", "live")] += 1
        if not meta.get("picture") or not (DATA / meta["picture"].get("file", "")).is_file():
            no_pic.append(s)
    others = len(rows) - len(phones)
    logger.info(
        "devices listed: %d (%d phones, %d tablets/watches not fetched)",
        len(rows),
        len(phones),
        others,
    )
    logger.info(
        "phone pages saved: %d (Wayback %d, gsmarena %d), missing %d, saved without picture %d",
        len(phones) - len(missing),
        src["wayback"],
        src["live"],
        len(missing),
        len(no_pic),
    )
    failed = read_failed()
    if failed:
        logger.info("failing: %d (see %s)", len(failed), FAILED_TSV.relative_to(DATA.parent))
    by_brand: dict[str, int] = {}
    for s in missing:
        by_brand[phones[s]["brand"]] = by_brand.get(phones[s]["brand"], 0) + 1
    if by_brand:
        top = sorted(by_brand.items(), key=lambda x: -x[1])[:15]
        logger.info("missing by brand: %s", ", ".join(f"{b} {n}" for b, n in top))
