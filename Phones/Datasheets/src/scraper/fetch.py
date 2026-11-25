"""
`fetch`: download the raw spec page and main picture of each phone.

Per phone:
  1. Look up the newest successful (HTTP 200) Wayback Machine capture. Use it if it is a
     real spec page that passes the rule in rules.py (taken at least 1 month after the
     release). Captures taken less than 1 month after the announcement (phones.tsv) are
     rejected without downloading them.
  2. Otherwise download the page from gsmarena.com.
The picture is the main image linked from the spec page (fdn2.gsmarena.com/vv/bigpic/...),
from gsmarena's CDN, falling back to the Wayback Machine.

The page is saved first (data/phones/<slug>.html + .json), the picture after it: the page
is the priority, so a phone whose picture fails is reported as failed but keeps its page.
"""

from __future__ import annotations

import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .checks import is_phone_page, norm_brand, page_slug, picture_url, to_slug, valid_file_name
from .config import BASE, DATA, FAILED_TSV, IMAGES_DIR, PHONES_DIR
from .errors import LiveBlocked, Unavailable
from .net import Net
from .rules import SETTLE, announced_start, capture_problem, released, too_early_for_announcement
from .store import read_failed, read_meta, read_tsv, write_atomic, write_failed, write_meta
from .util import iso, sha256, text, utcnow

logger = logging.getLogger(__name__)


def slug_of(url: str) -> str:
    """'https://www.gsmarena.com/acme_one-1.php' -> 'acme_one-1'."""
    return url.removeprefix(BASE).removesuffix(".php")


def another_phone(html: str, slug: str) -> str | None:
    """The slug of the phone a spec page says it is, when that is not `slug` (a redirect to
    another phone's page); None when it is this phone's, or cannot tell (no canonical link)."""
    other = page_slug(html)
    return other if other not in (None, slug) else None


def from_wayback(net: Net, url: str, announced: str) -> tuple[bytes | None, dict | str]:
    """Try the newest Wayback capture of a spec page.

    Returns (page, provenance) if the capture passes the rule, else (None, why not).
    `announced` is the phone's announcement from phones.tsv. With --no-wayback nothing is
    requested."""
    if net.no_wayback:
        return None, "wayback skipped (--no-wayback)"
    ts = net.newest_capture(url)
    if not ts:
        logger.debug("no wayback capture of %s", url)
        return None, "no wayback capture"
    if too_early_for_announcement(announced, ts):
        return None, f"newest wayback capture ({iso(ts)}) is < {SETTLE} after announcement"
    try:
        data, final = net.wayback(url, ts.strftime("%Y%m%d%H%M%S"))
    except Unavailable as e:
        return None, str(e)
    served = re.search(r"/web/(\d{14})id_/", final)
    if served:  # Wayback may serve a neighbouring capture: check that one
        ts = datetime.strptime(served.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    other = another_phone(text(data), slug_of(url))
    problem = capture_problem(text(data), ts) or (other and f"the capture is the page of {other}")
    if problem:
        return None, problem
    return data, {
        "url": url,
        "source": "wayback",
        "snapshot": iso(ts),
        "snapshot_url": final.replace("id_/", "/", 1),
        "accepted_because": f"capture taken >= {SETTLE} after release "
        f"({released(text(data))[1]})",
    }


def fetch_page(net: Net, slug: str, announced: str) -> tuple[bytes, dict]:
    """Return a phone's spec page and its provenance.

    From Wayback if a capture passes the rule, else from gsmarena (which may raise
    LiveBlocked). Raises Unavailable if gsmarena returns something that is not a spec page."""
    url = f"{BASE}{slug}.php"
    data, meta = from_wayback(net, url, announced)
    if data is not None:
        return data, meta
    data = net.live(url, is_phone_page)
    if not is_phone_page(text(data)):
        raise Unavailable(f"{meta}; gsmarena returned something that is not a spec page")
    other = another_phone(text(data), slug)
    if other:  # a redirect to another phone's page: not saved as this one
        raise Unavailable(f"{meta}; gsmarena served the page of {other}")
    return data, {"url": url, "source": "live", "snapshot": None, "wayback_note": meta}


def ensure_picture(net: Net, slug: str, html: str, meta: dict) -> str:
    """Download the spec page's main picture if it is not saved; update `meta`.

    The file name comes from the picture's URL, so a saved file is the same picture
    (--refresh downloads pages again, not pictures: delete a picture to get it again).
    Returns a status word for the log."""
    url = picture_url(html)
    if not url:
        meta["picture"] = None
        return "no picture on page"
    name = Path(urlsplit(url).path).name
    if not valid_file_name(name):
        name = f"{slug}.jpg"
    f = IMAGES_DIR / name
    if not f.exists():
        data, source = net.picture(url)
        write_atomic(f, data)
        write_meta(
            IMAGES_DIR / f"{name}.json",
            {
                "url": url,
                "source": source,
                "downloaded_at": iso(utcnow()),
                "sha256": sha256(data),
                "bytes": len(data),
            },
        )
        status = f"picture {len(data) // 1024} KB ({source})"
    else:
        status = "picture already saved"
    meta["picture"] = {"url": url, "file": f"images/{name}"}
    return status


def is_complete(slug: str) -> bool:
    """Tell whether the page, its provenance and its picture (or a note that the page
    has none) are saved."""
    meta = read_meta(PHONES_DIR / f"{slug}.json")
    return (PHONES_DIR / f"{slug}.html").exists() and meta is not None and "picture" in meta


def fetch_one(net: Net, slug: str, announced: str, refresh: bool) -> tuple[str | None, str]:
    """Save one phone's page (unless saved, or `refresh`) and its picture.

    Returns (source of the page if it was downloaded now, log text). An old page is
    replaced only when the new download succeeds."""
    page_f, meta_f = PHONES_DIR / f"{slug}.html", PHONES_DIR / f"{slug}.json"
    source, meta = None, read_meta(meta_f)
    if page_f.exists() and meta is not None and not refresh:
        data, src = page_f.read_bytes(), "page already saved"
    else:
        data, meta = fetch_page(net, slug, announced)
        meta.update(downloaded_at=iso(utcnow()), sha256=sha256(data), bytes=len(data))
        write_atomic(page_f, data)
        write_meta(meta_f, meta)  # saved before the picture: the page is the priority
        source = meta["source"]
        src = f'wayback {meta["snapshot"][:10]}' if source == "wayback" else "gsmarena"
    pic = ensure_picture(net, slug, text(data), meta)
    write_meta(meta_f, meta)
    return source, f"{src}, {pic}"


def targets_from_args(items: list[str]) -> list[str]:
    """Return the slugs named on the command line, without duplicates.

    Each item is a slug, a spec page URL, or a file listing them (one per line; `#` comments
    allowed; text after a tab is ignored, so a list whose first column is the slug, like
    phones.tsv, works). Items that are not phone pages are skipped with a message."""
    raw = []
    for it in items:
        p = Path(it)
        if p.is_file():
            raw += [
                ln
                for ln in p.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")
            ]
        else:
            raw.append(it)
    out = []
    for r in raw:
        try:
            s = to_slug(r.split("\t")[0])
        except ValueError:
            logger.warning("  skipping (not a phone page): %r", r)
            continue
        if s not in out:
            out.append(s)
    return out


def select_slugs(args, known: dict[str, dict]) -> list[str]:
    """Return the phones to fetch: the targets given, or the phones in data/phones.tsv,
    oldest announcement first (the likeliest to have a Wayback capture taken long after
    release). `known` is phones.tsv; `args` carries targets and brand."""
    if args.targets and args.brand:
        sys.exit("--brand selects phones from data/phones.tsv; it can't be combined with targets")
    if args.targets:
        return targets_from_args(args.targets)
    if not known:
        sys.exit(
            "data/phones.tsv is empty: run `uv run python -m src.scraper discover` first "
            "(or pass slugs)."
        )
    rows = [r for r in known.values() if r.get("kind", "phone") == "phone"]
    if args.brand:
        want = {norm_brand(b) for b in args.brand}
        rows = [r for r in rows if norm_brand(r["brand"]) in want]
    far = datetime.max.replace(tzinfo=timezone.utc)
    rows.sort(key=lambda r: (announced_start(r.get("announced", "")) or far, r["slug"]))
    return [r["slug"] for r in rows]


class FetchRun:
    """The bookkeeping of one `fetch` run: counts per outcome, and failed.tsv."""

    def __init__(self) -> None:
        """Start with zero counts and the failures saved by earlier runs."""
        self.stats = {"wayback": 0, "live": 0, "failed": 0, "deferred": 0}
        self.failed = read_failed()  # {slug: latest failure}, as saved by earlier runs

    def phone(self, net: Net, tag: str, slug: str, announced: str, refresh: bool) -> None:
        """Fetch one phone and record the outcome; `tag` prefixes its log lines."""
        try:
            source, msg = fetch_one(net, slug, announced, refresh)
        except LiveBlocked:
            self.stats["deferred"] += 1
            why = "no acceptable wayback capture" + (
                " (--wayback-only)" if net.wayback_only else ", gsmarena is blocking us"
            )
            logger.warning("%s: left for later: %s", tag, why)
        except Unavailable as e:
            self.stats["failed"] += 1
            self.failed[slug] = {"failed_at": iso(utcnow()), "slug": slug, "reason": str(e)}
            logger.error("%s: FAILED (%s)", tag, e)
        else:
            if source:
                self.stats[source] += 1
            self.failed.pop(slug, None)
            logger.info("%s: %s", tag, msg)

    def finish(self) -> None:
        """Print the summary and rewrite failed.tsv (also after an interrupted run)."""
        logger.info(
            "this run: %d pages from Wayback, %d from gsmarena, %d failed, "
            "%d left for later (needed gsmarena)",
            self.stats["wayback"],
            self.stats["live"],
            self.stats["failed"],
            self.stats["deferred"],
        )
        write_failed(self.failed)
        if self.failed:
            logger.warning(
                "%d phone(s) failing, see %s", len(self.failed), FAILED_TSV.relative_to(DATA.parent)
            )


def cmd_fetch(net: Net, args) -> None:
    """Run `fetch`: download the raw spec page and main picture of each phone.

    Raises LiveBlocked at the end if some phones were left for later (they needed gsmarena
    and it was blocking us), so that the run exits with status 2."""
    known = read_tsv()
    slugs = select_slugs(args, known)
    pending = [s for s in slugs if args.refresh or not is_complete(s)]
    todo = pending[: args.limit] if args.limit else pending
    logger.info(
        "%d phones, %d complete, %d pending, working on %d",
        len(slugs),
        len(slugs) - len(pending),
        len(pending),
        len(todo),
    )
    run = FetchRun()
    try:
        for i, slug in enumerate(todo, 1):
            announced = known.get(slug, {}).get("announced", "")
            run.phone(net, f"  [{i}/{len(todo)}] {slug}", slug, announced, args.refresh)
    finally:
        run.finish()
    if run.stats["deferred"]:
        raise LiveBlocked(f"{run.stats['deferred']} phone(s) left for later")
