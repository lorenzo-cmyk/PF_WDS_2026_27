"""
The sources the scraper reads from, and the policy for each: gsmarena.com (pages), its
image CDN, the Wayback Machine (capture index, archived pages, pictures) and any other
site (the combos list). Sending the requests is transport.py's job.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit

from .checks import is_blocked, is_image
from .config import ARCHIVE_HEADERS, CDN_HEADERS, CDX, LIVE_HEADERS, WAYBACK_RAW
from .errors import LiveBlocked, Unavailable, WaybackRateLimited
from .transport import Transport
from .util import text

logger = logging.getLogger(__name__)

# with --socks5, how many proxies may return a page that is not the one asked for before it
# is taken for what gsmarena really serves (the caller then rejects it)
MAX_ODD_PAGES = 3


class Net:
    """All network access, by source.

    `wayback_only` (--wayback-only) means gsmarena is never contacted: live() raises
    LiveBlocked at once. `no_wayback` (--no-wayback) means the Wayback Machine is never
    contacted: the callers check it (see fetch.py) and picture() leaves it out.
    """

    def __init__(self, transport: Transport, wayback_only: bool = False, no_wayback: bool = False):
        """`transport` sends the requests; the flags are --wayback-only and --no-wayback."""
        self.transport = transport
        self.wayback_only = wayback_only
        self.no_wayback = no_wayback
        self.live_blocked = wayback_only  # set once gsmarena refuses us: no more attempts

    @property
    def offline(self) -> bool:
        """True with --offline: nothing is requested, only saved files are used."""
        return self.transport.offline

    # --- gsmarena.com ---
    def live(self, url: str, expect: Callable[[str], bool] | None = None) -> bytes:
        """Return a page from gsmarena.com.

        Raises LiveBlocked once gsmarena refuses us (HTTP 429/403 or a block page). With
        --socks5 the block is per IP, so the proxy is swapped and the page requested
        again; only when no proxy is left does the run stop.

        `expect` tells whether the page is the kind asked for (a spec page, a listing).
        With --socks5 a page that is not is more likely a proxy returning junk than what
        gsmarena serves, so the proxy is dropped and the request retried (no pause), up to
        MAX_ODD_PAGES times. After that, or without proxies, the page is returned as it is
        and the caller rejects it."""
        odd = 0
        while True:
            if self.live_blocked:
                raise LiveBlocked()
            try:
                data, _ = self.transport.open("live", url, LIVE_HEADERS, timeout=30)
            except HTTPError as e:
                if e.code not in (403, 429):  # not a rate limit / bot challenge
                    raise Unavailable(f"gsmarena HTTP {e.code}") from e
                why = f"gsmarena blocks this IP (HTTP {e.code})"
            else:
                html = text(data)
                if is_blocked(html):
                    why = "gsmarena block page"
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
    def newest_capture(self, url: str) -> datetime | None:
        """Return the timestamp of the newest HTTP-200 HTML capture of `url`, or None.

        When the index is down, or answers something else than a capture list (a proxy's
        junk page), the answer is None too and gsmarena is used instead. Raises
        WaybackRateLimited on HTTP 429."""
        query = (
            f"{CDX}?url={quote(url, safe='')}&output=json&fl=timestamp"
            f"&filter=statuscode:200&filter=mimetype:text/html&limit=-1"
        )
        try:
            data, _ = self.transport.open("cdx", query, ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            logger.debug("cdx: HTTP %s for %s", e.code, url)
            return None
        except Unavailable:
            logger.warning("    wayback index unreachable; using gsmarena")
            return None
        try:
            rows = json.loads(data or b"[]")
            if len(rows) < 2:  # the first row is the header
                return None
            return datetime.strptime(rows[-1][0], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, IndexError, KeyError):  # not what the index returns
            return None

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

    # --- pictures ---
    def picture(self, url: str) -> tuple[bytes, str]:
        """Return (image bytes, 'cdn' or 'wayback') for a picture URL.

        The gsmarena CDN comes first (unless --wayback-only), then the Wayback Machine
        (unless --no-wayback). Raises Unavailable if neither gives a valid image."""
        if not self.wayback_only:
            try:
                data, _ = self.transport.open("cdn", url, CDN_HEADERS, timeout=30)
                if is_image(data):
                    return data, "cdn"
                logger.warning(
                    "    picture: CDN returned something that is not an image, trying Wayback"
                )
            except (HTTPError, Unavailable) as e:
                logger.warning("    picture: CDN failed (%s), trying Wayback", e)
        if self.no_wayback:
            raise Unavailable("picture not available (CDN failed; --no-wayback skips Wayback)")
        try:
            # the newest capture of the picture, whenever it was taken
            data, _ = self.transport.open(
                "wayback", WAYBACK_RAW.format(ts="29991231000000", url=url), ARCHIVE_HEADERS
            )
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            raise Unavailable(f"picture not available (wayback HTTP {e.code})") from e
        if not is_image(data):
            raise Unavailable("picture not available (no valid image from CDN or Wayback)")
        return data, "wayback"

    # --- other sites ---
    def web(self, url: str) -> bytes:
        """Return a file from any other site (the combos list). Raises Unavailable."""
        try:
            data, _ = self.transport.open("web", url, ARCHIVE_HEADERS)
        except HTTPError as e:
            raise Unavailable(f"{urlsplit(url).netloc} HTTP {e.code}") from e
        return data
