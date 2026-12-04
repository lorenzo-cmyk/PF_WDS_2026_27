"""
The scraper's HTTP transport: one request at a time, throttled per kind of server, with
retries, optionally through the SOCKS5 proxy pool. It knows nothing about notebookcheck or the
Wayback Machine; net.py layers the sources and their policies on top of it.
"""

from __future__ import annotations

import gzip
import logging
import time
import zlib
from http.client import HTTPException
from random import uniform
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .config import ATTEMPTS, DELAYS, PROXY_COOLDOWN
from .errors import Offline, ProxiesExhausted, Unavailable
from .socks5 import ProxyPool, build_opener, proxy_is_dead, target_unreachable

logger = logging.getLogger(__name__)

# kinds of server that rate-limit by IP address: their 429 means "change proxy"
ARCHIVE_HOSTS = ("cdx", "wayback")
# a response that cannot be read: network error, truncated or corrupt body
READ_ERRORS = (OSError, HTTPException, EOFError, zlib.error)


def decode(data: bytes, encoding: str | None) -> bytes:
    """The body as the site wrote it: gzip is decompressed, and so is zstd where the standard
    library has it (Python 3.14+). The Wayback Machine replays a capture with the encoding the
    site used when it was archived, whatever was asked for; any other encoding is left as it is.

    Raises Unavailable (not retried: asking again would not help) when a zstd body cannot be
    decoded here."""
    if encoding == "gzip":
        return gzip.decompress(data)
    if encoding == "zstd":
        try:
            from compression import zstd  # pylint: disable=import-outside-toplevel
        except ImportError as e:
            raise Unavailable(
                "the response is zstd-compressed and this Python (< 3.14) cannot read it"
            ) from e
        try:
            return zstd.decompress(data)
        except zstd.ZstdError as e:
            raise Unavailable(f"corrupt zstd body ({e})") from e
    return data


class Transport:
    """Send requests politely and retry them.

    * Requests are sequential and at least DELAYS[kind] seconds apart per kind of server.
    * Without proxies, network errors and HTTP 5xx are retried ATTEMPTS[kind] times with a
      15 s, 30 s, ... backoff; other HTTP errors are raised as HTTPError for the caller to
      decide. HTTP 5xx is retried that way with proxies too.
    * With a ProxyPool, every connection goes through its current proxy, and a network error
      is the proxy's problem: it is retried at once, on the same proxy the first time and
      on the next one after the proxy is dropped (unreachable, refusing the handshake, TLS
      check failing, or SOCKS_FAILS requests failing in a row). These retries do not use up
      the attempts: the request only ends when it succeeds or no proxy is left
      (ProxiesExhausted). A proxy that says the site is unreachable (CONNECT: network or
      host unreachable, refused, TTL expired) is not to blame: that is an attempt, as
      without proxies, and ends in Unavailable, so a caller can fall back.
    * With `offline`, nothing is ever requested: Offline is raised instead.
    """

    def __init__(self, offline: bool = False, pool: ProxyPool | None = None):
        """`offline`: never request anything. `pool`: the --socks5 proxies, or None."""
        self.offline = offline
        self.pool = pool
        self._last = dict.fromkeys(DELAYS, 0.0)  # time of the last request, per kind
        self._urlopen = build_opener(pool) if pool else urlopen

    def throttle(self, kind: str) -> None:
        """Sleep until DELAYS[kind] seconds (plus a little jitter) passed since the last
        request to that kind of server, then mark one as sent."""
        wait = DELAYS[kind] - (time.time() - self._last[kind])
        if wait > 0:
            time.sleep(wait + uniform(0.2, 1.0))
        self._last[kind] = time.time()

    def swap_proxy(self, why: str, pause: bool = True) -> bool:
        """Drop the current proxy because of what it returned, and (with `pause`) wait a
        while, as after a block, so that the whole list is not burnt in seconds.

        Returns False (and does nothing) without --socks5. With it, True means "try the
        request again": the next call to open() uses the next proxy, or raises
        ProxiesExhausted when that was the last one."""
        if not self.pool or not self.pool.current():
            return False
        self.pool.drop(why)
        if pause and self.pool.current():  # nothing to wait for when none is left
            time.sleep(PROXY_COOLDOWN)
        return True

    def open(self, kind: str, url: str, headers: dict, timeout: int = 60) -> tuple[bytes, str]:
        """GET `url` and return (body, final URL after redirects).

        `kind` is the kind of server (see config.py) and selects delay and attempts.
        Raises Offline, ProxiesExhausted, HTTPError (4xx), or Unavailable when the attempts
        ran out (on network errors or HTTP 5xx). A request that failed because its proxy
        did (dead, or intercepting HTTPS) is retried at once, without the delay."""
        if self.offline:
            raise Offline(url)
        self._require_proxy()
        logger.debug("GET %s (%s)", url, kind)
        err, attempt, spare = "", 0, False
        while attempt < ATTEMPTS[kind]:
            if not spare:  # the delay protects the site: a request it never saw costs none
                self.throttle(kind)
            spare = False
            try:
                return self._get(url, headers, timeout)
            except HTTPError as e:
                err, swapped = self._http_failure(kind, e)
            except READ_ERRORS as e:
                err, swapped = self._network_failure(kind, e)
                spare = swapped and proxy_is_dead(e)  # the proxy failed before the site
            self._require_proxy()
            if swapped:  # retried at once: the proxy is to blame, not the request
                continue
            attempt += 1
            if attempt < ATTEMPTS[kind]:
                backoff = 15 * 2 ** (attempt - 1)
                logger.warning("    %s: %s, retrying in %ds", kind, err, backoff)
                time.sleep(backoff)
        raise Unavailable(f"{kind} unreachable ({err})")

    def _get(self, url: str, headers: dict, timeout: int) -> tuple[bytes, str]:
        """One request: (body, final URL); a gzip or zstd body is decompressed."""
        with self._urlopen(Request(url, headers=headers), timeout=timeout) as resp:
            data = decode(resp.read(), resp.headers.get("Content-Encoding"))
            if self.pool:
                self.pool.ok()
            return data, resp.geturl()

    def _require_proxy(self) -> None:
        """Raise ProxiesExhausted if --socks5 was given and every proxy was dropped."""
        if self.pool is not None and not self.pool.current():
            raise ProxiesExhausted()

    def _http_failure(self, kind: str, error: HTTPError) -> tuple[str, bool]:
        """Handle an HTTP error status; return (description, whether the proxy was swapped).

        Re-raises it unless it is retryable: a 5xx, or (with --socks5) a Wayback 429,
        which is the proxy's IP being rate-limited, not the whole run."""
        if error.code == 429 and kind in ARCHIVE_HOSTS:
            if self.swap_proxy(f"{kind}: HTTP 429, wayback rate-limits this IP"):
                error.close()
                return "HTTP 429 (wayback, via proxy)", True
        if error.code < 500:
            raise error
        error.close()  # the response is not read: release the connection
        return f"HTTP {error.code}", False

    def _network_failure(self, kind: str, error: Exception) -> tuple[str, bool]:
        """Account a network-level failure; return (description, whether to retry at once).

        Without --socks5 the answer is no: the caller backs off and counts an attempt. With
        it the proxy is to blame: it is dropped if it is dead (or intercepts HTTPS), else it
        is charged one failure (dropped at SOCKS_FAILS) and the request is retried at once.
        Except when the proxy says the site is unreachable (TargetUnreachable): that is the
        site's failure, an attempt like without --socks5, and the proxy keeps its place."""
        if not self.pool:
            return type(error).__name__, False
        reason = getattr(error, "reason", None)
        err = f"{type(error).__name__}: {reason or error}"
        if target_unreachable(error):
            return err, False
        if proxy_is_dead(error):
            self.pool.drop(f"{kind}: {reason or error}")
        else:
            self.pool.fail(f"{kind}: {err}")
        return err, True
