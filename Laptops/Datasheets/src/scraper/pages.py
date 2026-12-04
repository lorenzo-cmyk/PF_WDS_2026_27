"""
`pages`: download the raw page of each notebook asked for (data/pages/<id>.html), the page that
holds its specifications and links to its reviews.

Which pages: the ones named on the command line, as addresses, numbers (the id in an address,
`Name.815767.0.html`) or lists that have them in the first column, such as the `pages.tsv`
that `../Prices` writes next to its matches. There is no default: the library lists
every reviewed device and
only the ones idealo sells are wanted.

Per page:
  1. The page is requested from notebookcheck.net (through the --socks5 proxies if given). It
     must say that it is that notebook's (the site redirects an address it no longer knows).
  2. If the site blocks us, fails, or serves something else, the newest Wayback Machine capture
     that is that page is used instead (never with --no-wayback); its age is kept in the
     provenance. With --wayback-only step 1 is skipped.

A page that cannot be had is named in data/failed.tsv (with the reason) and the run goes on; a
page left for later because the site blocks us (and Wayback has none) ends the run with status 2.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from .checks import canonical_id, is_notebook_page, page_id
from .config import BASE, CAPTURE_TRIES, DATA, FAILED_TSV, PAGES_DIR
from .errors import LiveBlocked, ProxiesExhausted, Unavailable
from .net import Net
from .parallel import net_for, run_parallel, workers_alive
from .rules import page_capture_problem
from .store import read_failed, read_meta, write_atomic, write_failed, write_meta
from .util import iso, sha256, text, utcnow

logger = logging.getLogger(__name__)

# an address the site redirects to the real one, for a number that comes without its name
BARE_URL = f"{BASE}Notebook.{{id}}.0.html"


def url_of(item: str) -> tuple[int, str] | None:
    """A page address or a number -> (id, address to request); None if it is neither."""
    item = item.strip()
    if item.isdigit():
        return int(item), BARE_URL.format(id=item)
    found = page_id(item)
    if found is None or not item.startswith(BASE):
        return None
    return found, item


def targets_from_args(items: list[str]) -> list[tuple[int, str]]:
    """The pages named on the command line, without duplicates, in the order given.

    Each item is an address, a number, or a file listing them (one per line, the first column
    of a tab-separated line; blank lines and `#` comments are skipped). What is none of
    those is skipped with a message."""
    raw: list[str] = []
    for item in items:
        path = Path(item)
        if not item.strip().isdigit() and path.is_file():  # a number is a page, never a file
            raw += [
                line.split("\t")[0]
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")
            ]
        else:
            raw.append(item)
    found: dict[int, str] = {}
    for item in raw:
        target = url_of(item)
        if target is None:
            logger.warning("  skipping (not a notebookcheck page): %r", item)
        else:
            found.setdefault(*target)
    return list(found.items())


def from_live(net: Net, nbc_id: int, url: str) -> tuple[bytes, dict]:
    """A notebook's page from notebookcheck.net, with its provenance.

    Raises LiveBlocked if the site refuses us, Unavailable if it fails or serves something
    that is not that notebook's page."""
    data = net.live(url, is_notebook_page)
    html = text(data)
    if not is_notebook_page(html):
        raise Unavailable("notebookcheck returned something that is not a notebook page")
    served = canonical_id(html)
    if served != nbc_id:
        raise Unavailable(f"notebookcheck served the page of {served}")
    return data, {"url": url, "source": "live", "snapshot": None}


def from_wayback(net: Net, nbc_id: int, url: str) -> tuple[bytes, dict]:
    """The newest Wayback capture of a notebook's page that is usable, with its provenance
    (see Net.capture)."""
    return net.capture(
        url, CAPTURE_TRIES, lambda html, taken: page_capture_problem(html, taken, nbc_id)
    )


def fetch_page(net: Net, nbc_id: int, url: str) -> tuple[bytes, dict]:
    """A notebook's page: from the site, and when that does not work from Wayback
    (see Net.live_or_wayback)."""
    return net.live_or_wayback(
        f"page {nbc_id}",
        lambda: from_live(net, nbc_id, url),
        lambda: from_wayback(net, nbc_id, url),
    )


def is_saved(nbc_id: int) -> bool:
    """Tell whether a notebook's page and its provenance are saved."""
    return (PAGES_DIR / f"{nbc_id}.html").exists() and (
        read_meta(PAGES_DIR / f"{nbc_id}.json") is not None
    )


def fetch_one(net: Net, nbc_id: int, url: str) -> str:
    """Download one page and save it, with its provenance; the old one (if any) is replaced
    only now that the new one is here. Returns the source ('live' or 'wayback')."""
    data, meta = fetch_page(net, nbc_id, url)
    meta.update(id=nbc_id, downloaded_at=iso(utcnow()), sha256=sha256(data), bytes=len(data))
    write_atomic(PAGES_DIR / f"{nbc_id}.html", data)  # the page first: a provenance without a
    write_meta(PAGES_DIR / f"{nbc_id}.json", meta)  # page is not a snapshot
    return meta["source"]


class PagesRun:
    """The bookkeeping of one `pages` run: counts per outcome, and failed.tsv."""

    def __init__(self) -> None:
        """Start with zero counts and the failures saved by earlier runs."""
        self.stats = {"live": 0, "wayback": 0, "failed": 0, "deferred": 0}
        self.failed = read_failed()  # {page id: latest failure}, as saved by earlier runs
        self.lock = threading.Lock()  # the workers of a parallel run share these

    def page(self, net: Net, tag: str, nbc_id: int, url: str) -> None:
        """Fetch one page and record the outcome; `tag` prefixes its log lines."""
        try:
            source = fetch_one(net, nbc_id, url)
        except LiveBlocked:
            with self.lock:
                self.stats["deferred"] += 1
            why = "no usable wayback capture" + (
                " (--wayback-only)" if net.wayback_only else ", notebookcheck is blocking us"
            )
            logger.warning("%s: left for later: %s", tag, why)
        except Unavailable as error:
            with self.lock:
                self.stats["failed"] += 1
                self.failed[nbc_id] = {
                    "failed_at": iso(utcnow()), "id": nbc_id, "reason": str(error)
                }  # fmt: skip
            logger.error("%s: FAILED (%s)", tag, error)
        else:
            with self.lock:
                self.stats[source] += 1
                self.failed.pop(nbc_id, None)
            logger.info("%s: saved from %s", tag, "the site" if source == "live" else "Wayback")

    def finish(self) -> None:
        """Print the summary and rewrite failed.tsv (also after an interrupted run)."""
        logger.info(
            "this run: %d pages from the site, %d from Wayback, %d failed, %d left for later",
            self.stats["live"],
            self.stats["wayback"],
            self.stats["failed"],
            self.stats["deferred"],
        )
        with self.lock:  # a worker may still be recording an outcome
            failed = dict(self.failed)
        write_failed(failed)
        if failed:
            logger.warning(
                "%d page(s) failing, see %s", len(failed), FAILED_TSV.relative_to(DATA.parent)
            )
        if not workers_alive():  # an interrupted write leaves a .part: nobody is writing now
            for part in PAGES_DIR.glob("*.part"):
                part.unlink(missing_ok=True)


def cmd_pages(net: Net, args) -> None:
    """Run `pages`: save the page of each notebook named (unless saved, or `--refresh`).

    Raises LiveBlocked at the end if some pages were left for later (they needed the site and it
    was blocking us), so that the run exits with status 2."""
    targets = targets_from_args(args.targets)
    if not targets:
        raise Unavailable("no page to download: name addresses, numbers or a list of them")
    pending = [(i, u) for i, u in targets if args.refresh or not is_saved(i)]
    todo = pending[: args.limit] if args.limit is not None else pending
    logger.info(
        "%d pages, %d saved, %d pending, working on %d",
        len(targets),
        len(targets) - len(pending),
        len(pending),
        len(todo),
    )
    run = PagesRun()
    left = 0
    try:
        if getattr(args, "workers", 1) > 1:
            left = run_parallel(
                [(n, i, u) for n, (i, u) in enumerate(todo, 1)],
                args.proxies,
                args.workers,
                lambda worker_net, item: run.page(
                    worker_net, f"  [{item[0]}/{len(todo)}] {item[1]}", item[1], item[2]
                ),
                lambda proxy: net_for(net, proxy),
            )
        else:
            for number, (nbc_id, url) in enumerate(todo, 1):
                run.page(net, f"  [{number}/{len(todo)}] {nbc_id}", nbc_id, url)
    finally:
        run.finish()
    if left:
        logger.warning("%d page(s) not done: every proxy was dropped", left)
        raise ProxiesExhausted()
    if run.stats["deferred"]:
        raise LiveBlocked(f"{run.stats['deferred']} page(s) left for later")
