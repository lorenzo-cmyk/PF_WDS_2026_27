"""
The sources the scraper reads from, and the policy for each: notebookcheck.net (pages), the
Wayback Machine (capture index and archived pages) and any other site. Sending the requests
is transport.py's job.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit

from .checks import is_blocked
from .config import ARCHIVE_HEADERS, CDX, LIVE_HEADERS, LIVE_TIMEOUT, WAYBACK_RAW
from .errors import LiveBlocked, Unavailable, WaybackRateLimited
from .transport import Transport
from .util import iso, text

logger = logging.getLogger(__name__)

# with --socks5, how many proxies may return a page that is not the one asked for before it
# is taken for what the site really serves (the caller then rejects it)
MAX_ODD_PAGES = 3


class Net:
    """All network access, by source.

    `wayback_only` (--wayback-only) means the site is never contacted: live() raises
    LiveBlocked at once. `no_wayback` (--no-wayback) means the Wayback Machine is never
    contacted: the callers check it (see discover.py).
    """

    def __init__(self, transport: Transport, wayback_only: bool = False, no_wayback: bool = False):
        """`transport` sends the requests; the flags are --wayback-only and --no-wayback."""
        self.transport = transport
        self.wayback_only = wayback_only
        self.no_wayback = no_wayback
        self.live_blocked = wayback_only  # set once the site refuses us: no more attempts

    @property
    def offline(self) -> bool:
        """True with --offline: nothing is requested, only saved files are used."""
        return self.transport.offline

    # --- notebookcheck.net ---
    def live(self, url: str, expect: Callable[[str], bool] | None = None) -> bytes:
        """Return a page from notebookcheck.net.

        Raises LiveBlocked once the site refuses us (HTTP 429/403 or a block page). With
        --socks5 the block is per IP, so the proxy is swapped and the page requested
        again; only when no proxy is left does the run stop.

        `expect` tells whether the page is the kind asked for. With --socks5 a page that is
        not is more likely a proxy returning junk than what the site serves, so the proxy is
        dropped and the request retried (no pause), up to MAX_ODD_PAGES times. After that, or
        without proxies, the page is returned as it is and the caller rejects it."""
        odd = 0
        while True:
            if self.live_blocked:
                raise LiveBlocked()
            try:
                data, _ = self.transport.open("live", url, LIVE_HEADERS, timeout=LIVE_TIMEOUT)
            except HTTPError as e:
                if e.code not in (403, 429):  # not a rate limit / bot challenge
                    raise Unavailable(f"notebookcheck HTTP {e.code}") from e
                why = f"notebookcheck blocks this IP (HTTP {e.code})"
            else:
                html = text(data)
                if is_blocked(html):
                    why = "notebookcheck block page"
                elif expect is None or expect(html):
                    return data
                else:
                    odd += 1
                    logger.debug("live: %s is not the page asked for (%d)", url, odd)
                    if odd >= MAX_ODD_PAGES or not self.transport.swap_proxy(
                        "live: not the page asked for", pause=False
                    ):
                        return data
                    continue
            if not self.transport.swap_proxy(f"live: {why}"):
                self.live_blocked = True
                raise LiveBlocked()

    # --- Wayback Machine ---
    def captures(self, url: str, count: int = 1) -> list[datetime]:
        """Return the timestamps of the newest `count` HTTP-200 HTML captures of `url`, newest
        first; empty if there are none.

        When the index is down, or answers something else than a capture list (a proxy's
        junk page), the answer is empty too. Raises WaybackRateLimited on HTTP 429."""
        query = (
            f"{CDX}?url={quote(url, safe='')}&output=json&fl=timestamp"
            f"&filter=statuscode:200&filter=mimetype:text/html&limit=-{count}"
        )
        try:
            data, _ = self.transport.open("cdx", query, ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            logger.debug("cdx: HTTP %s for %s", e.code, url)
            return []
        except Unavailable:
            logger.warning("    wayback index unreachable")
            return []
        try:
            rows = json.loads(data or b"[]")  # the first row is the header, then oldest first
            return [
                datetime.strptime(row[0], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                for row in reversed(rows[1:])
            ][
                :count
            ]  # the index was asked for `count`: more is not to be believed
        except (ValueError, TypeError, IndexError, KeyError):  # not what the index returns
            return []

    def wayback(self, url: str, timestamp: str) -> tuple[bytes, str]:
        """Return (bytes as archived, final URL) of the capture of `url` at or near
        `timestamp` ('20260723193754'). Raises Unavailable or WaybackRateLimited."""
        try:
            return self.transport.open(
                "wayback", WAYBACK_RAW.format(ts=timestamp, url=url), ARCHIVE_HEADERS
            )
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            raise Unavailable(f"wayback HTTP {e.code}") from e

    def capture(
        self, url: str, tries: int, problem_of: Callable[[str, datetime], str | None]
    ) -> tuple[bytes, dict]:
        """The newest Wayback capture of `url` that is usable, with its provenance.

        The newest `tries` captures are tried, newest first; one that cannot be had, or that
        `problem_of(html, taken)` says is not the page (it returns why), is skipped and named in
        `wayback_skipped`. Raises Unavailable, with every reason, if none is usable."""
        captures = self.captures(url, tries)
        if not captures:
            raise Unavailable("no wayback capture")
        skipped: list[str] = []
        for captured in captures:
            try:
                data, final = self.wayback(url, captured.strftime("%Y%m%d%H%M%S"))
            except Unavailable as error:
                skipped.append(f"capture {iso(captured)}: {error}")
                continue
            served = re.search(r"/web/(\d{14})id_/", final)
            if served:  # Wayback may serve a neighbouring capture: that is the one to check
                captured = datetime.strptime(served.group(1), "%Y%m%d%H%M%S").replace(
                    tzinfo=timezone.utc
                )
            problem = problem_of(text(data), captured)
            if problem:
                skipped.append(problem)
                continue
            meta = {
                "url": url,
                "source": "wayback",
                "snapshot": iso(captured),
                "snapshot_url": final.replace("id_/", "/", 1),
            }
            if skipped:
                meta["wayback_skipped"] = skipped
            return data, meta
        raise Unavailable("; ".join(skipped))

    def live_or_wayback(
        self, label: str, live: Callable[[], tuple[bytes, dict]],
        wayback: Callable[[], tuple[bytes, dict]],
    ) -> tuple[bytes, dict]:  # fmt: skip
        """Get a page: from the site (`live()`), and when that does not work from Wayback
        (`wayback()`); both return (page, provenance). A page from Wayback says in `live_note`
        why the site was not used. `label` names the page in what is left for later.

        Raises LiveBlocked if the site is blocking us and Wayback cannot help (it is not
        allowed, or has nothing), Unavailable if nothing gave the page."""
        if self.wayback_only:
            data, meta = wayback()
            return data, {**meta, "live_note": "--wayback-only"}
        try:
            return live()
        except (LiveBlocked, Unavailable) as site:
            note = str(site) or "notebookcheck is blocking us"
            if self.no_wayback:
                raise
            logger.warning("    live page not available (%s): trying Wayback", note)
            try:
                data, meta = wayback()
            except Unavailable as archive:
                if isinstance(site, LiveBlocked):  # the page can wait: a later run may get through
                    raise LiveBlocked(f"{label} ({archive})") from archive
                raise Unavailable(f"{note}; wayback: {archive}") from archive
            return data, {**meta, "live_note": note}

    # --- other sites ---
    def web(self, url: str) -> bytes:
        """Return a file from any other site. Raises Unavailable."""
        try:
            data, _ = self.transport.open("web", url, ARCHIVE_HEADERS)
        except HTTPError as e:
            raise Unavailable(f"{urlsplit(url).netloc} HTTP {e.code}") from e
        return data
