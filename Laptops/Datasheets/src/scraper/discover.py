"""
`discover`: download the raw Notebook Library index (https://www.notebookcheck.net/Sorting-by-
manufacturer.2670.0.html), the page that lists every notebook with a review by manufacturer
and series. This page, and only this one, is what the command reads.

  1. The page is requested from notebookcheck.net (through the --socks5 proxies if given).
  2. If the site blocks us, or fails, or answers something that is not the library index, the
     newest Wayback Machine capture that is the library index is used instead (never with
     --no-wayback). The page keeps the age of that capture in its provenance file.
  3. With --wayback-only step 1 is skipped.

The page is saved as it was received (data/library/sorting-by-manufacturer.html) with a
provenance sidecar (.json): where it came from, when, its sha256, the notebooks it lists.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from .checks import is_library_index, notebook_count
from .config import CAPTURE_TRIES, DATA, INDEX_FILE, INDEX_URL, LIBRARY_DIR
from .errors import LiveBlocked, Unavailable
from .net import Net
from .rules import capture_problem
from .store import read_meta, write_atomic, write_meta
from .util import iso, sha256, text, utcnow

logger = logging.getLogger(__name__)


def from_live(net: Net) -> tuple[bytes, dict]:
    """The library index from notebookcheck.net, with its provenance.

    Raises LiveBlocked if the site refuses us, Unavailable if it fails or answers something
    that is not the library index."""
    data = net.live(INDEX_URL, is_library_index)
    if not is_library_index(text(data)):
        raise Unavailable("notebookcheck returned something that is not the library index")
    return data, {"url": INDEX_URL, "source": "live", "snapshot": None}


def from_wayback(net: Net) -> tuple[bytes, dict]:
    """The newest Wayback capture of the library index that is usable, with its provenance.

    The newest CAPTURE_TRIES captures are tried, newest first; one that cannot be had or is
    not the page is skipped (and named in `wayback_skipped`). Raises Unavailable, with every
    reason, if none is usable."""
    captures = net.captures(INDEX_URL, CAPTURE_TRIES)
    if not captures:
        raise Unavailable("no wayback capture")
    skipped: list[str] = []
    for captured in captures:
        try:
            data, final = net.wayback(INDEX_URL, captured.strftime("%Y%m%d%H%M%S"))
        except Unavailable as e:
            skipped.append(f"capture {iso(captured)}: {e}")
            continue
        served = re.search(r"/web/(\d{14})id_/", final)
        if served:  # Wayback may serve a neighbouring capture: that is the one to check
            captured = datetime.strptime(served.group(1), "%Y%m%d%H%M%S").replace(
                tzinfo=timezone.utc
            )
        problem = capture_problem(text(data), captured)
        if problem:
            skipped.append(problem)
            continue
        meta = {
            "url": INDEX_URL,
            "source": "wayback",
            "snapshot": iso(captured),
            "snapshot_url": final.replace("id_/", "/", 1),
        }
        if skipped:
            meta["wayback_skipped"] = skipped
        return data, meta
    raise Unavailable("; ".join(skipped))


def fetch_index(net: Net) -> tuple[bytes, dict]:
    """Get the library index: from the site, and when that does not work from Wayback.

    Returns (page, provenance); a page from Wayback says in `live_note` why the site was not
    used. Raises LiveBlocked if the site is blocking us and Wayback cannot help (it is not
    allowed, or has nothing), Unavailable if nothing gave the page."""
    if net.wayback_only:
        data, meta = from_wayback(net)
        return data, {**meta, "live_note": "--wayback-only"}
    try:
        return from_live(net)
    except (LiveBlocked, Unavailable) as live:
        note = str(live) or "notebookcheck is blocking us"
        if net.no_wayback:
            raise
        logger.warning("    live page not available (%s): trying Wayback", note)
        try:
            data, meta = from_wayback(net)
        except Unavailable as wayback:
            if isinstance(live, LiveBlocked):  # the page can wait: a later run may get through
                raise LiveBlocked(f"the library index ({wayback})") from wayback
            raise Unavailable(f"{note}; wayback: {wayback}") from wayback
        return data, {**meta, "live_note": note}


def is_saved() -> bool:
    """Tell whether the library index and its provenance are saved."""
    return (LIBRARY_DIR / f"{INDEX_FILE}.html").exists() and (
        read_meta(LIBRARY_DIR / f"{INDEX_FILE}.json") is not None
    )


def cmd_discover(net: Net, args) -> None:
    """Run `discover`: save the library index (unless it is saved, or `--refresh`).

    An old page is replaced only when the new download succeeds."""
    page, meta_file = LIBRARY_DIR / f"{INDEX_FILE}.html", LIBRARY_DIR / f"{INDEX_FILE}.json"
    if is_saved() and not args.refresh:
        logger.info("library index already saved (%s); --refresh downloads it again", page)
        return
    logger.info("downloading the library index %s", INDEX_URL)
    data, meta = fetch_index(net)
    meta.update(
        downloaded_at=iso(utcnow()),
        sha256=sha256(data),
        bytes=len(data),
        notebooks_found=notebook_count(text(data)),
    )
    write_atomic(page, data)  # the page first: a provenance without a page is not a snapshot
    write_meta(meta_file, meta)
    where = f"wayback capture of {meta['snapshot'][:10]}" if meta["source"] == "wayback" else "site"
    logger.info(
        "saved %s: %d KB from the %s, the page announces %s notebooks",
        page.relative_to(DATA.parent),
        len(data) // 1024,
        where,
        meta["notebooks_found"],
    )
