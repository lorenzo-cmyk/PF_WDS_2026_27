"""
`combos`: download the CA / EN-DC combos list -> data/combos/.

The list is aizhen-93's data of what each phone aggregates on Taiwan's networks, a JS file
kept as received (+ a provenance .json). parsers/combos.py turns it into
data/parsed/combos.jsonl.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

from .config import COMBOS_DIR, COMBOS_URL, DATA
from .errors import Unavailable
from .net import Net
from .store import write_atomic, write_meta
from .util import iso, sha256, utcnow

logger = logging.getLogger(__name__)


def cmd_combos(net: Net, args) -> None:
    """Run `combos`: download the list once; again with --refresh. Raises Unavailable if
    the download is not the combos list."""
    path = COMBOS_DIR / urlsplit(COMBOS_URL).path.rsplit("/", 1)[-1]
    if path.exists() and not args.refresh:
        logger.info(
            "%s already saved (--refresh to download it again)", path.relative_to(DATA.parent)
        )
        return
    data = net.web(COMBOS_URL)
    if b"phoneComboData" not in data:
        raise Unavailable(f"{COMBOS_URL}: not the combos list")
    write_atomic(path, data)
    write_meta(
        path.with_suffix(".json"),
        {"url": COMBOS_URL, "downloaded_at": iso(utcnow()), "sha256": sha256(data)},
    )
    logger.info("saved %s (%s bytes)", path.relative_to(DATA.parent), f"{len(data):,}")
