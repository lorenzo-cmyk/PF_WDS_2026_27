#!/usr/bin/env python3
"""
Local snapshot of the raw GSMArena datasheet page + main picture of every phone
announced in a year range (default 2023-2026). Python 3.10+, standard library only.
No datasheet parsing: the deliverable is the bytes exactly as served. Brand pages are
parsed only as far as the filters need (slug, kind, announcement date); the full,
validated parses of the saved pages are in parsers/: listings.py (brand pages) and
datasheets.py (spec pages).

    python3 src/scraper/scrape.py discover                 # every listing page -> data/phones.tsv
    python3 src/scraper/scrape.py discover --heuristic     # fewer pages, by announcement year
    python3 src/scraper/scrape.py discover --brand realme  # only some brands
    python3 src/scraper/scrape.py --offline discover       # re-derive everything from saved pages
    python3 src/scraper/scrape.py fetch                    # every phone in phones.tsv + picture
    python3 src/scraper/scrape.py fetch --limit 50         # ...or a few at a time
    python3 src/scraper/scrape.py fetch realme_c01-15025   # ...or specific slugs / URLs / files
    python3 src/scraper/scrape.py fetch --socks5 prox.txt  # all traffic via SOCKS5 proxies
    python3 src/scraper/scrape.py fetch --no-wayback       # everything straight from gsmarena
    python3 src/scraper/scrape.py status                   # saved / missing, by source and brand
    python3 src/scraper/scrape.py combos                   # CA / EN-DC combos list -> data/combos/

Discovery. Reads the brand index, then every page of each brand's listing (50
devices a page; see BrandReader for the unlinked last page and --heuristic). A brand's
pages are taken from gsmarena.com in one pass (a listing shifts by one slot whenever
a phone is announced). Each device's type comes from the listing blurb ("... Android
smartphone. Announced Oct 2026. ..."); some watches are described as phones, so names
with Watch/Band, and plain-"phone" devices on the brand's smartwatch filter, count as
watches. Devices announced in the year range go into phones.tsv (rumored, undated ones
are skipped). Tablets and watches are listed but never fetched.

Datasheet pages, per phone:
  1. Look up the newest successful (HTTP 200) Wayback Machine capture. Use it if it
     is a real GSMArena spec page taken at least 1 month after the phone's release:
     the "Released ..." date in that page's Status, counted from the end of the day,
     month, quarter or year it gives. A page with no release date (coming soon,
     cancelled, ...) is not used. Captures taken less than 1 month after the
     announcement (phones.tsv) are rejected without downloading them.
  2. Otherwise download it from gsmarena.com.
Picture: the main image linked from the spec page (fdn2.gsmarena.com/vv/bigpic/...),
from gsmarena's CDN, falling back to the Wayback Machine.

Layout:
    data/phones.tsv              devices announced in the range: slug, brand, kind,
                                 announced (only kind=phone is fetched)
    data/phones/<slug>.html      raw datasheet page (bytes as received)
    data/phones/<slug>.json      provenance: source, snapshot, sha256, picture file, ...
    data/images/<file>           raw main pictures (original file names; shared by variants)
    data/listings/<page>.html    raw brand index / listing pages used for discovery (+ .json)
    data/failed.tsv              phones that could not be fetched, and why (latest
                                 failure per phone; cleared when it succeeds)
    data/combos/<file>           raw CA / EN-DC combos list (aizhen-93's Taiwan list, + .json)

A saved file is never downloaded again unless you pass --refresh; commands resume
where they stopped; --offline never contacts any endpoint. Requests are sequential
and throttled per host. --socks5 sends them through SOCKS5 proxies instead: the first
proxy is used until it stops answering or requests start failing in a row, then the
next one, and so on (if they all fail, the run stops). --no-wayback skips the Wayback
Machine entirely: pages and pictures come straight from gsmarena.

If gsmarena answers 429 or 403 during `fetch`, the run carries on with Wayback-only
pages, leaves the rest for later and exits with status 2 so you know to re-run; a 429
from the Wayback Machine stops the run. With --socks5 both blocks only swap the proxy
(the rate limit is on the proxy's IP, not the whole run), and the run stops when none
is left.
"""

# pylint: disable=too-many-lines  # one stdlib-only file by design (see pyproject.toml)

from __future__ import annotations

import argparse
import calendar
import gzip
import hashlib
import json
import random
import re
import socket
import struct
import sys
import time
from datetime import datetime, timedelta, timezone
from html import unescape
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPHandler, HTTPSHandler, ProxyHandler, Request, build_opener, urlopen

BASE = "https://www.gsmarena.com/"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK_RAW = "https://web.archive.org/web/{ts}id_/{url}"  # id_ = bytes as archived

DATA = Path(__file__).resolve().parents[2] / "data"
PHONES_DIR = DATA / "phones"
IMAGES_DIR = DATA / "images"
LISTINGS_DIR = DATA / "listings"
PHONES_TSV = DATA / "phones.tsv"
FAILED_TSV = DATA / "failed.tsv"
TSV_COLUMNS = ["slug", "brand", "kind", "announced"]
FAILED_COLUMNS = ["failed_at", "slug", "reason"]
COMBOS_DIR = DATA / "combos"
# Per-phone LTE CA / EN-DC combos measured on Taiwan's networks (a JS file of data)
COMBOS_URL = "https://aizhen-93.github.io/Telecom/SpectrumInfo466_v1/phone-combo-data.js"

# seconds between requests
DELAYS = {"live": 6.0, "wayback": 4.5, "cdx": 2.0, "cdn": 1.5, "web": 1.0}
# attempts per request on network errors / 5xx (backoff 15 s, 30 s, ...). The CDX index
# is only a lookup: when it is down, fall back to gsmarena quickly instead of waiting.
ATTEMPTS = {"live": 4, "wayback": 4, "cdx": 2, "cdn": 3, "web": 3}
# with --socks5, a proxy is dropped after this many requests failing in a row
SOCKS_FAILS = 2
# with --socks5, seconds to reach a proxy and finish the SOCKS5 handshake (the site
# requests themselves use their own timeout on the same socket)
PROXY_TIMEOUT = 15

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
LIVE_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip",
    "Referer": BASE,
}
CDN_HEADERS = {"User-Agent": BROWSER_UA, "Accept": "image/*,*/*;q=0.8", "Referer": BASE}
ARCHIVE_HEADERS = {
    "User-Agent": "gsmarena-snapshot/1.0 (personal archive; python-urllib)",
    "Accept-Encoding": "gzip",
}


def log(msg: str):
    """Progress goes to stderr."""
    print(msg, file=sys.stderr, flush=True)


def utcnow() -> datetime:
    """Current time, UTC."""
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    """'2026-11-14T12:00:00Z'."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(b: bytes) -> str:
    """Hex SHA-256 of the bytes."""
    return hashlib.sha256(b).hexdigest()


class WaybackRateLimited(Exception):
    """The Wayback Machine answered 429: stop the run."""


class LiveBlocked(Exception):
    """gsmarena answered 429/403 or a block page (or --wayback-only): no more gsmarena
    requests this run."""


class Unavailable(Exception):
    """No source produced a valid file (reason in args[0])."""


class Offline(Exception):
    """--offline and the file is not on disk (url in args[0])."""


class ProxiesExhausted(Exception):
    """Every --socks5 proxy was dropped: stop the run."""


class ProxyDead(OSError):
    """A --socks5 proxy is unreachable, refuses the handshake or fails CONNECT."""


# --------------------------------------------------------------------------
# Page checks (no parsing beyond these, the brand listings and the picture URL)
# --------------------------------------------------------------------------


def text(b: bytes) -> str:
    """Bytes as text (for the checks only; files are saved as bytes)."""
    return b.decode("utf-8", errors="replace")


def is_blocked(html: str) -> bool:
    """Rate-limit / bot-gateway pages are tiny; real pages are 25 KB+ and never match."""
    if len(html) > 15000 or is_phone_page(html):
        return False
    low = html.lower()
    return "too many requests" in low or "tollbit" in low


def is_image(b: bytes) -> bool:
    """JPEG, PNG, GIF or WebP, by magic bytes."""
    return (
        b[:3] == b"\xff\xd8\xff"
        or b[:8] == b"\x89PNG\r\n\x1a\n"
        or b[:4] == b"GIF8"
        or (b[:4] == b"RIFF" and b[8:12] == b"WEBP")
    )


def is_phone_page(html: str) -> bool:
    """A real gsmarena spec page."""
    return 'id="specs-list"' in html and "specs-phone-name-title" in html


def is_listing_page(html: str) -> bool:
    """A brand listing page or the brand index."""
    if is_phone_page(html) or is_blocked(html):
        return False
    brand_page = 'class="makers"' in html  # may be empty (e.g. a filter with no devices)
    brand_index = re.search(r"<span>\d+ devices</span>", html) is not None
    return brand_page or brand_index


def picture_url(html: str) -> str | None:
    """URL of the spec page's main picture."""
    m = re.search(r'class="specs-photo-main">.*?<img[^>]*?\ssrc=["\']?([^"\'\s>]+)', html, re.S)
    if not m:
        return None
    url = unescape(m.group(1))
    return "https:" + url if url.startswith("//") else url


# --------------------------------------------------------------------------
# SOCKS5 proxy (--socks5): all traffic goes through one proxy at a time; a
# proxy that stops answering is dropped and the next one takes over.
# --------------------------------------------------------------------------


SOCKS_REP = {
    1: "SOCKS server failure",
    2: "not allowed",
    3: "network unreachable",
    4: "host unreachable",
    5: "connection refused",
    6: "TTL expired",
    7: "command not supported",
    8: "address type not supported",
}


def _split_proxy(ln: str) -> dict:
    """One [user:pass@]host[:port] (host: name, IPv4, [IPv6] or a bare IPv6)."""
    auth, _, addr = ln.rpartition("@")
    if addr.startswith("["):  # [IPv6] or [IPv6]:port
        host, _, port = addr[1:].partition("]")
        port = port.removeprefix(":") or "1080"
    elif addr.count(":") > 1:  # a bare IPv6 address: no port
        host, port = addr, "1080"
    else:
        host, _, port = addr.rpartition(":")
        if not host:
            host, port = port, "1080"
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        sys.exit(f"--socks5: not a [user:pass@]host[:port] proxy: {ln!r}")
    # SOCKS5 sends the host name and the credentials with a one-byte length
    if max(len(host.encode()), *(len(x.encode()) for x in auth.partition(":")[::2])) > 255:
        sys.exit(f"--socks5: host, user name or password over 255 bytes: {host[:40]}")
    return {"host": host, "port": int(port), "auth": auth}


def parse_socks5(spec: str) -> list[dict]:
    """Proxies from --socks5: a file (one [user:pass@]host[:port] per line, # comments
    allowed) or a comma/space-separated list. The port defaults to 1080."""
    p = Path(spec)
    lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else re.split(r"[,\s]+", spec)
    out = []
    for ln in lines:
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        out.append(_split_proxy(re.sub(r"^[a-z0-9]+://", "", ln)))
    if not out:
        sys.exit(f"--socks5: no proxy found in {spec!r}")
    return out


def _recv(sock: socket.socket, n: int) -> bytes:
    """Exactly n bytes, or ProxyDead when the proxy hangs up mid-handshake."""
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ProxyDead("proxy closed the connection mid-handshake")
        data += chunk
    return data


def socks5_connect(proxy: dict, dst_host: str, dst_port: int, timeout: float) -> socket.socket:
    """A TCP socket to dst_host:dst_port through the SOCKS5 proxy (the proxy resolves
    the host name); raises ProxyDead if the proxy is unreachable or refuses us."""
    name = f'{proxy["host"]}:{proxy["port"]}'
    try:
        sock = socket.create_connection((proxy["host"], proxy["port"]), timeout=PROXY_TIMEOUT)
    except OSError as e:
        raise ProxyDead(f"cannot reach proxy {name} ({e})") from e
    try:
        # greeting: no-auth always, username/password too when we have credentials
        methods = b"\x00\x02" if proxy["auth"] else b"\x00"
        sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
        r = _recv(sock, 2)
        if r[0] != 5 or (r[1] != 0 and (r[1] != 2 or not proxy["auth"])):
            raise ProxyDead(f"proxy {name} chose SOCKS method {r[1]}")
        if r[1] == 2:
            user, _, pwd = proxy["auth"].partition(":")
            sock.sendall(
                b"\x01" + bytes([len(user)]) + user.encode() + bytes([len(pwd)]) + pwd.encode()
            )
            if _recv(sock, 2)[1] != 0:
                raise ProxyDead(f"proxy {name}: wrong user/password")
        # CONNECT: send the host name, so the proxy resolves it
        try:
            addr, atyp = socket.inet_aton(dst_host), b"\x01"
        except OSError:  # a host name, not an IPv4 address
            addr = bytes([len(dst_host)]) + dst_host.encode()
            atyp = b"\x03"
        sock.sendall(b"\x05\x01\x00" + atyp + addr + struct.pack(">H", dst_port))
        r = _recv(sock, 4)
        if r[1] != 0:
            raise ProxyDead(
                f"proxy {name}: CONNECT failed ({SOCKS_REP.get(r[1], f'reply {r[1]}')})"
            )
        n = {1: 4, 4: 16}.get(r[3])
        if n is None:  # the bound address is a domain: first a length byte
            n = _recv(sock, 1)[0]
        _recv(sock, n + 2)  # BND.ADDR + BND.PORT, ignored
    except ProxyDead:
        sock.close()
        raise
    except OSError as e:
        sock.close()
        raise ProxyDead(f"proxy {name}: {e}") from e
    sock.settimeout(timeout)  # the site requests use their own timeout from here on
    return sock


class ProxyPool:
    """The --socks5 proxies, used one at a time: each stays in use until it stops
    answering (ProxyDead) or requests fail SOCKS_FAILS times in a row."""

    def __init__(self, proxies: list[dict]):
        self.proxies = proxies
        self.i = 0
        self.fails = 0  # consecutive failures of the current proxy

    def current(self) -> dict | None:
        """The proxy in use; None once the list is empty."""
        return self.proxies[self.i] if self.proxies else None

    def ok(self):
        """A request through the current proxy succeeded."""
        self.fails = 0

    def fail(self, err: str):
        """A request through the current proxy failed at the network level."""
        self.fails += 1
        if self.fails >= SOCKS_FAILS:
            self.drop(f"{self.fails} requests failed in a row ({err})")

    def drop(self, why: str):
        """Stop using the current proxy and move to the next one."""
        p = self.proxies.pop(self.i) if self.proxies else None
        self.fails = 0
        if p:
            left = f", {len(self.proxies)} left" if self.proxies else ", none left"
            log(f"    socks5: dropping {p['host']}:{p['port']} ({why}){left}")
            if self.proxies:
                self.i %= len(self.proxies)


def _proxied_connection(pool: ProxyPool, https: bool):
    """An http.client connection class that tunnels through pool.current()."""
    base = HTTPSConnection if https else HTTPConnection

    class Proxied(base):
        """http.client connection opened over the SOCKS5 tunnel."""

        def connect(self):
            sock = socks5_connect(pool.current(), self.host, self.port, self.timeout or 60)
            if https:
                server = getattr(self, "_dns_host", self.host)
                self.sock = self._context.wrap_socket(sock, server_hostname=server)
            else:
                self.sock = sock

    return Proxied


class Socks5HTTPHandler(HTTPHandler):
    """urllib handler: plain HTTP over the SOCKS5 tunnel (replaces the default)."""

    def __init__(self, pool: ProxyPool):
        super().__init__()
        self.pool = pool

    def http_open(self, req):
        return self.do_open(_proxied_connection(self.pool, False), req)


class Socks5HTTPSHandler(HTTPSHandler):
    """urllib handler: HTTPS over the SOCKS5 tunnel (replaces the default)."""

    def __init__(self, pool: ProxyPool):
        super().__init__()
        self.pool = pool

    def https_open(self, req):
        return self.do_open(_proxied_connection(self.pool, True), req)


def _proxy_dead(e: Exception) -> bool:
    """`e` comes from a dead SOCKS5 proxy rather than from the site itself."""
    return isinstance(e, ProxyDead) or isinstance(getattr(e, "reason", None), ProxyDead)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


class Net:
    """All network access: sequential, throttled per host, with retries; through the
    --socks5 proxies when given."""

    def __init__(
        self,
        wayback_only: bool = False,
        offline: bool = False,
        socks5: str | None = None,
        no_wayback: bool = False,
    ):
        self.offline = offline
        self.wayback_only = wayback_only
        self.no_wayback = no_wayback
        self.live_blocked = wayback_only
        self._last = dict.fromkeys(DELAYS, 0.0)
        self.pool = ProxyPool(parse_socks5(socks5)) if socks5 else None
        if self.pool:
            p = self.pool.current()
            log(
                f"traffic through SOCKS5 proxy {p['host']}:{p['port']} "
                f"(1 of {len(self.pool.proxies)})"
            )
            self._urlopen = build_opener(
                ProxyHandler({}),  # no system env proxies alongside the SOCKS5 tunnel
                Socks5HTTPHandler(self.pool),
                Socks5HTTPSHandler(self.pool),
            ).open
        else:
            self._urlopen = urlopen

    def _throttle(self, host: str):
        wait = DELAYS[host] - (time.time() - self._last[host])
        if wait > 0:
            time.sleep(wait + random.uniform(0.2, 1.0))
        self._last[host] = time.time()

    def _cooldown(self):
        """After a proxy was dropped for a block: wait before the next one takes over, so
        the whole list isn't burnt in seconds (nothing to wait for when none is left)."""
        if self.pool and self.pool.current():
            time.sleep(30)

    def _net_failure(self, host: str, e: Exception) -> tuple[str, bool]:
        """Account a network-level failure. With --socks5 a dead proxy is swapped in
        place. -> (short description, whether the proxy was swapped)."""
        if not self.pool:
            return type(e).__name__, False
        reason = getattr(e, "reason", None)
        err = f"{type(e).__name__}: {reason or e}"
        if _proxy_dead(e):  # the proxy itself is gone: replace it now
            self.pool.drop(f"{host}: {reason or e}")
            return err, True
        self.pool.fail(f"{host}: {err}")
        return err, False

    def _open(self, host: str, url: str, headers: dict, timeout: int = 60):
        """-> (bytes, final url). Raises HTTPError for 4xx; retries network errors and
        5xx. With --socks5, a proxy that dies or fails requests in a row is dropped
        and the request is retried on the next one; none left -> ProxiesExhausted."""
        if self.offline:
            raise Offline(url)
        if self.pool and not self.pool.current():
            raise ProxiesExhausted()
        err = ""
        for attempt in range(ATTEMPTS[host]):
            proxy_died = False
            self._throttle(host)
            try:
                with self._urlopen(Request(url, headers=headers), timeout=timeout) as resp:
                    data = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
                    if self.pool:
                        self.pool.ok()
                    return data, resp.geturl()
            except HTTPError as e:
                if (
                    e.code == 429
                    and host in ("cdx", "wayback")
                    and self.pool
                    and self.pool.current()
                ):
                    # The proxy's IP is the one rate-limited by the Wayback Machine:
                    # swap proxy instead of stopping the run (only with --socks5).
                    self.pool.drop(f"{host}: HTTP 429, wayback rate-limits this IP")
                    proxy_died, err = True, "HTTP 429 (wayback, via proxy)"
                    self._cooldown()
                elif e.code < 500:
                    raise
                else:
                    err = f"HTTP {e.code}"
            except (URLError, TimeoutError, ConnectionError, OSError) as e:
                err, proxy_died = self._net_failure(host, e)
            if self.pool and not self.pool.current():
                raise ProxiesExhausted()
            if attempt + 1 < ATTEMPTS[host] and not proxy_died:
                backoff = 15 * 2**attempt
                log(f"    {host}: {err}, retrying in {backoff}s")
                time.sleep(backoff)
        raise Unavailable(f"{host} unreachable ({err})")

    # --- gsmarena.com ---
    def live(self, url: str) -> bytes:
        """A page from gsmarena.com; LiveBlocked once gsmarena refuses us. With --socks5,
        a blocked or refused IP just moves to the next proxy (the block is per-IP)."""
        if self.live_blocked:
            raise LiveBlocked()
        try:
            data, _ = self._open("live", url, LIVE_HEADERS, timeout=30)
        except HTTPError as e:
            if e.code in (403, 429):  # rate limit / bot challenge
                if self.pool and self.pool.current():
                    self.pool.drop(f"live: gsmarena blocks this IP (HTTP {e.code})")
                    self._cooldown()
                    return self.live(url)  # the request again, on the next proxy
                self.live_blocked = True
                raise LiveBlocked() from e
            raise Unavailable(f"gsmarena HTTP {e.code}") from e
        if is_blocked(text(data)):
            if self.pool and self.pool.current():
                self.pool.drop("live: gsmarena block page")
                self._cooldown()
                return self.live(url)
            self.live_blocked = True
            raise LiveBlocked()
        return data

    # --- Wayback Machine ---
    def newest_capture(self, url: str) -> datetime | None:
        """Timestamp of the newest HTTP-200 HTML capture of `url`, or None."""
        q = (
            f"{CDX}?url={quote(url, safe='')}&output=json&fl=timestamp"
            f"&filter=statuscode:200&filter=mimetype:text/html&limit=-1"
        )
        try:
            data, _ = self._open("cdx", q, ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            return None
        except Unavailable:
            log("    wayback index unreachable; using gsmarena")
            return None
        try:
            rows = json.loads(data or b"[]")
        except json.JSONDecodeError:
            return None
        if len(rows) < 2:  # first row is the header
            return None
        return datetime.strptime(rows[-1][0], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)

    def wayback(self, url: str, ts: str) -> tuple[bytes, str]:
        """(bytes as archived, final URL) of the capture at or near `ts`."""
        try:
            data, final = self._open("wayback", WAYBACK_RAW.format(ts=ts, url=url), ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited() from e
            raise Unavailable(f"wayback HTTP {e.code}") from e
        return data, final

    # --- pictures ---
    def picture(self, url: str) -> tuple[bytes, str]:
        """-> (bytes, source). gsmarena CDN first (unless --wayback-only), then Wayback
        (--no-wayback: the CDN is the only source)."""
        if not self.wayback_only:
            try:
                data, _ = self._open("cdn", url, CDN_HEADERS, timeout=30)
                if is_image(data):
                    return data, "cdn"
                log("    picture: CDN returned something that is not an image, trying Wayback")
            except (HTTPError, Unavailable) as e:
                log(f"    picture: CDN failed ({e}), trying Wayback")
        if self.no_wayback:
            raise Unavailable("picture not available (CDN failed; --no-wayback skips Wayback)")
        try:
            data, _ = self._open(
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
        """A file from any other site."""
        try:
            data, _ = self._open("web", url, ARCHIVE_HEADERS)
        except HTTPError as e:
            raise Unavailable(f"{urlsplit(url).netloc} HTTP {e.code}") from e
        return data


def write_atomic(path: Path, data: bytes):
    """Write via a .part file, so an interrupted write never leaves a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_meta(path: Path, meta: dict):
    """Write a provenance sidecar."""
    write_atomic(path, (json.dumps(meta, indent=1, ensure_ascii=False) + "\n").encode())


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------


def brands_from_index(html: str) -> list[dict]:
    """Brands from makers.php3 with their device count ("N devices"; None if only in
    the menu). Keyed by brand id: the same brand can be linked under two spellings
    (e.g. ulefone-phones-124 in the table, ulefone_-phones-124 in the menu)."""
    brands = {}
    pattern = r'<a href="?([^"\s>]+-phones-(\d+)\.php)"?>([^<]+)(?:<br><span>(\d+) devices)?'
    for m in re.finditer(pattern, html):
        href, bid, name, count = m.groups()
        b = brands.setdefault(
            bid,
            {
                "brand": href.split("-phones-")[0],
                "id": bid,
                "name": unescape(name).strip(),
                "url": href,
                "devices": None,
            },
        )
        if count and b["devices"] is None:
            b["devices"] = int(count)
    return sorted(brands.values(), key=lambda b: b["name"].lower())


def classify(blurb: str, name: str = "") -> tuple[str, str]:
    """('phone'|'tablet'|'watch', device word) from the blurb's first sentence, e.g.
    'Realme C01 Android smartphone.' -> ('phone', 'smartphone'),
    'Nokia 110 4G (2024) phone.' -> ('phone', 'phone').
    Some watches are described as phones ('Huawei Watch Fit 4 phone.'), so a device
    named "... Watch ..." or "... Band ..." is a watch whatever the blurb says.
    (parsers/listings.py classifies the same way and checks it agrees with phones.tsv.)"""
    first = blurb.split(". Announced")[0].split(". ")[0].strip().rstrip(".")
    word = (first.split() or [""])[-1]  # name first, device word last
    if "tablet" in word.lower():
        return "tablet", word
    if "watch" in word.lower() or re.search(r"\b(watch|band)\b", name, re.I):
        return "watch", "watch"
    return "phone", word


# Slugs become file names: anything gsmarena uses (e.g. samsung_ch@t_333-5634,
# vivo_y51_(2020,_december)-10621) except path separators, quotes, spaces and "..".
# Same rule as the Slug type in parsers/base_models.py (kept here so scrape.py has no dependencies).
SLUG_RE = re.compile(r"""[^\s/\\"'<>|?#]+-\d+""")


def valid_slug(slug: str) -> bool:
    """Safe to use as a file name."""
    return bool(SLUG_RE.fullmatch(slug)) and ".." not in slug and not slug.startswith(".")


def phones_from_listing(html: str) -> tuple[list[dict], int]:
    """All devices on one listing page (slug, kind, device word, year, announced), plus
    the highest page number the bar links to."""
    phones = []
    for m in re.finditer(
        r'<li><a href="([^"]+?)\.php">(<img[^>]*>)<strong><span>(.*?)</span>', html, re.S
    ):
        slug, img, name = m.groups()
        slug = unescape(slug)
        if not valid_slug(slug):
            log(f"    skipping unexpected listing link: {slug!r}")
            continue
        name = unescape(re.sub(r"<[^>]+>", " ", name)).strip()
        t = re.search(r'title="([^"]*)"', img)
        blurb = unescape(t.group(1)) if t else ""
        # "Announced Oct 2026." / "Announced Q4 2001." / "Announced  2000." / "Not announced yet."
        ann = re.search(r"Announced\s+(?:([A-Z][a-z]{2}|Q[1-4]|[1-4]Q)\s+)?(\d{4})", blurb)
        kind, type_words = classify(blurb, name)
        phones.append(
            {
                "slug": slug,
                "kind": kind,
                "type": type_words,
                "year": int(ann.group(2)) if ann else None,
                "announced": f"{ann.group(2)} {ann.group(1) or ''}".strip() if ann else "",
            }
        )
    nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
    pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
    return phones, max(pages, default=1)


def read_tsv(path: Path = PHONES_TSV) -> dict[str, dict]:
    """slug -> row of a TSV with a header line."""
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:  # empty file
        return {}
    header = lines[0].split("\t")
    return {r["slug"]: r for r in (dict(zip(header, ln.split("\t"))) for ln in lines[1:] if ln)}


def write_tsv(rows: dict[str, dict], path: Path = PHONES_TSV):
    """Write rows (TSV_COLUMNS), sorted by brand and slug."""
    out = ["\t".join(TSV_COLUMNS)]
    for r in sorted(rows.values(), key=lambda r: (r["brand"], r["slug"])):
        out.append("\t".join(str(r.get(c, "")).replace("\t", " ") for c in TSV_COLUMNS))
    write_atomic(path, ("\n".join(out) + "\n").encode())


def listing(net: Net, path: str, name: str, refresh: bool) -> str:
    """A listing page: from data/listings/<name>.html, or downloaded and saved there."""
    f = LISTINGS_DIR / f"{name}.html"
    if f.exists() and not refresh:
        return text(f.read_bytes())
    url = BASE + path
    data = net.live(url)
    if not is_listing_page(text(data)):
        raise Unavailable(f"{url}: unexpected page")
    write_atomic(f, data)
    write_meta(
        f.with_suffix(".json"),
        {"url": url, "source": "live", "downloaded_at": iso(utcnow()), "sha256": sha256(data)},
    )
    return text(data)


def smartwatch_slugs(net: Net, b: dict, refresh: bool) -> set[str] | None:
    """Slugs on the brand's own "Show only the smartwatches" filter (all its pages);
    None if that page is not available offline."""
    slugs, path, n = set(), f'{b["brand"]}-phones-f-{b["id"]}-20.php', 1
    while path:
        try:
            html = listing(net, path, f'{b["brand"]}-watches-p{n}', refresh)
        except Offline:
            return None
        slugs |= {p["slug"] for p in phones_from_listing(html)[0]}
        nxt = re.search(r'href="([^"]+)" class="prevnextbutton" title="Next page"', html)
        path, n = (nxt.group(1), n + 1) if nxt else (None, n)
    return slugs


def in_year_range(phones: list[dict], args) -> list[dict]:
    """Devices announced in the range. "Not announced yet" rumors (no date) are skipped:
    many are years old and never launched."""
    return [
        p for p in phones if p["year"] is not None and args.from_year <= p["year"] <= args.to_year
    ]


def page_path(b: dict, page: int) -> str:
    """URL path of a brand's listing page."""
    return b["url"] if page == 1 else f'{b["brand"]}-phones-f-{b["id"]}-0-p{page}.php'


class BrandReader:
    """Reads one brand's listing pages.

    The page bar rounds the page count down: a brand with 1,472 devices links 29 pages
    and leaves the 30th (22 devices) unlinked. So the count is taken from the brand
    index too. --heuristic stops paging once a page has nothing in range and something
    older (plus a safety page), then reads the tail backwards, because the last page
    collects stragglers out of date order."""

    def __init__(self, net: Net, b: dict, args, refresh: bool):
        self.html = lambda page: listing(net, page_path(b, page), f'{b["brand"]}-p{page}', refresh)
        self.args = args
        self.seen, self.linked = phones_from_listing(self.html(1))  # Offline if not saved
        self.pages = max(self.linked, -(-(b["devices"] or 0) // 50))
        self.page, self.tail = 1, self.pages

    def _read(self, page: int) -> list[dict] | None:
        """Devices on `page`; None if it is an unlinked page that does not exist."""
        try:
            return phones_from_listing(self.html(page))[0]
        except Unavailable:
            if page > self.linked:
                return None
            raise

    def _forward(self) -> int:
        """Page from the first page on; -> the last page read (the head)."""
        misses, phones = 0, self.seen  # page 1, read by __init__
        while True:
            in_range = in_year_range(phones, self.args)
            older = any(p["year"] and p["year"] < self.args.from_year for p in phones)
            misses = misses + 1 if (not in_range and older) else 0
            if (self.args.heuristic and misses == 2) or self.page == self.pages:
                return self.page  # stop page + safety page, or the end
            self.page += 1
            phones = self._read(self.page)
            if phones is None:  # the index total was off: no such page
                self.pages = self.page = self.page - 1
                return self.page
            self.seen += phones

    def _backward(self, head: int):
        """--heuristic: read the tail backwards until a page has nothing in range."""
        self.tail = self.pages
        while self.args.heuristic and self.tail > head:
            phones = self._read(self.tail)
            if phones is not None:
                self.seen += phones
                if not in_year_range(phones, self.args):
                    break
            self.tail -= 1

    def run(self) -> tuple[list[dict], str, str | None]:
        """(every device on the pages read, a note of which pages, the URL of the first
        page that was not available with --offline, if any)."""
        missing, head = None, None
        try:
            head = self._forward()
            self._backward(head)
        except Offline as e:
            missing = str(e.args[0])
            if head is None:  # failed while paging forward: no tail read
                head, self.tail = self.page - 1, self.pages + 1
            else:  # failed in the tail: tail..pages not read
                self.tail += 1
        note = f"{head} of {self.pages}"
        if self.args.heuristic and head < self.tail <= self.pages:
            note += f", tail p{self.tail}-p{self.pages}"
        if self.pages > self.linked:
            note += f" (p{self.linked + 1}-p{self.pages} not linked by gsmarena)"
        return list({p["slug"]: p for p in self.seen}.values()), note, missing


def mark_smartwatches(net: Net, b: dict, devices: list[dict], refresh: bool) -> bool:
    """A plain "phone" blurb can hide a watch (e.g. Xiaomi Black Shark GS3): devices on
    the brand's smartwatch filter count as watches. -> False if the filter page is not
    available offline."""
    watches = smartwatch_slugs(net, b, refresh)
    for p in devices:
        if watches and p["kind"] == "phone" and p["slug"] in watches:
            p["kind"], p["type"] = "watch", "watch"
    return watches is not None


def discover_brand(net: Net, b: dict, args, rows: dict[str, dict], issues: dict) -> dict:
    """Read one brand and replace its rows in phones.tsv. -> the updated rows."""
    # A brand's pages are only reused from disk if the whole brand finished in one pass
    # (marker file); otherwise all of them are downloaded again, together.
    marker = LISTINGS_DIR / f'{b["brand"]}.done'
    refresh = (args.refresh or not marker.exists()) and not net.offline
    if refresh:  # dropped first: an interrupted refresh must not mix old and new
        marker.unlink(missing_ok=True)
    try:
        devices, note, missing = BrandReader(net, b, args, refresh).run()
    except Offline as e:  # not even page 1 is saved
        issues["incomplete"].append(f'{b["name"]}: {e.args[0]}')
        log(f'  {b["name"]}: skipped, page 1 not saved locally')
        return rows
    if missing:
        # Keep the marker: once online, only the missing page needs downloading (pages
        # read after the others can only repeat a device, never miss one).
        issues["incomplete"].append(f'{b["name"]}: {missing}')
        note += f"; INCOMPLETE, not saved locally: {missing}"
    kept = in_year_range(devices, args)
    # Only in-range plain-"phone" devices trigger the smartwatch filter request; older
    # plain-"phone" devices are feature phones (checked by hand).
    if any(p["kind"] == "phone" and p["type"] == "phone" for p in kept):
        if not mark_smartwatches(net, b, devices, refresh):
            issues["incomplete"].append(f'{b["name"]}: smartwatch filter page missing offline')
    # The brand was read in full: its rows are replaced, so devices that left the
    # listing or the year range don't linger.
    rows = {k: v for k, v in rows.items() if v["brand"] != b["brand"]}
    rows.update({p["slug"]: {**p, "brand": b["brand"]} for p in kept})
    write_tsv(rows, PHONES_TSV)
    if not missing and refresh:  # all of the brand's pages were downloaded in this pass
        marker.write_text(f"{iso(utcnow())}\tpages read: {note}\n")
    if not missing and not args.heuristic and b["devices"] not in (None, len(devices)):
        issues["short"].append(f'{b["name"]} {len(devices)}/{b["devices"]}')
    counts = {k: sum(p["kind"] == k for p in kept) for k in ("phone", "tablet", "watch")}
    log(
        f'  {b["name"]}: {counts["phone"]} phones, {counts["tablet"]} tablets, '
        f'{counts["watch"]} watches in range; {len(devices)} devices read; pages read: {note}'
    )
    return rows


def cmd_discover(net: Net, args):
    """Find the devices announced in the year range -> data/phones.tsv."""
    brands = brands_from_index(
        listing(net, "makers.php3", "makers", args.refresh and not net.offline)
    )
    if args.brand:
        want = {b.lower() for b in args.brand}
        brands = [b for b in brands if b["brand"] in want or b["name"].lower() in want]
        if not brands:
            sys.exit(f"no such brand(s): {' '.join(args.brand)}")
    rows = read_tsv(PHONES_TSV)
    mode = "heuristic (stop early by announcement year)" if args.heuristic else "all pages"
    log(
        f"{len(brands)} brand(s), mode: {mode}; keeping devices announced "
        f"{args.from_year}-{args.to_year} (rumored, not-yet-announced devices are skipped)"
    )
    issues = {"incomplete": [], "short": []}
    for b in brands:
        rows = discover_brand(net, b, args, rows, issues)
    phones = sum(r["kind"] == "phone" for r in rows.values())
    log(f"data/phones.tsv: {len(rows)} devices in range, {phones} phones")
    if issues["short"]:
        log("devices read differ from the brand index count: " + ", ".join(issues["short"]))
    if issues["incomplete"]:
        log(f"{len(issues['incomplete'])} item(s) need the network:")
        for i in issues["incomplete"]:
            log(f"  {i}")


# --------------------------------------------------------------------------
# Datasheet pages + pictures
# --------------------------------------------------------------------------

MONTHS = {m: i for i, m in enumerate(calendar.month_abbr) if m}  # "Jan": 1 (C locale)
MONTH_NAMES = {m: i for i, m in enumerate(calendar.month_name) if m}  # "January": 1


# a Wayback capture is used if taken this long after the release: about the time it takes
# for the datasheet's errors to be found and fixed
SETTLE_MONTHS = 1
SETTLE = f"{SETTLE_MONTHS} month{'s' if SETTLE_MONTHS != 1 else ''}"  # for messages
RELEASED_RE = re.compile(
    r"Released (\d{4})(?:, (?:(Q[1-4])|([A-Z][a-z]+)(?: (\d{1,2}))?))?"
)  # "Released 2025, February 07" / "2025, February" / "2024, Q2" / "2023"


def add_months(dt: datetime, months: int) -> datetime:
    """`dt` + whole months; a day the target month lacks becomes the first of the next
    month (Aug 31 + 6 months -> Mar 1), so the result is never early."""
    year, month = divmod(dt.month - 1 + months, 12)
    year += dt.year
    if dt.day > calendar.monthrange(year, month + 1)[1]:
        year, month = (year + 1, 0) if month == 11 else (year, month + 1)
        return dt.replace(year=year, month=month + 1, day=1)
    return dt.replace(year=year, month=month + 1)


def period_bounds(year: int, month: int | None, quarter: int | None) -> tuple[datetime, datetime]:
    """(start, end) of a month, a quarter or a year; end is the first moment after it."""
    first = month or (3 * quarter - 2 if quarter else 1)
    span = 1 if month else 3 if quarter else 12
    start = datetime(year, first, 1, tzinfo=timezone.utc)
    return start, add_months(start, span)


def announced_start(announced: str) -> datetime | None:
    """Start of the announcement period from phones.tsv ('2023 Mar', '2023 Q2', '2023')."""
    parts = (announced or "").split()
    if not parts or not parts[0].isdigit():
        return None
    period = parts[1] if len(parts) > 1 else ""
    quarter = re.fullmatch(r"Q([1-4])|([1-4])Q", period)
    q = int(quarter.group(1) or quarter.group(2)) if quarter else None
    return period_bounds(int(parts[0]), MONTHS.get(period), q)[0]


def released(html: str) -> tuple[datetime, str] | None:
    """(end of the release day / month / quarter / year, 'Released ...') from the page's
    Status field; None if it gives no release date ('Coming soon. Exp. release ...')."""
    status = re.search(r'data-spec="status"[^>]*>(.*?)</td>', html, re.S)
    m = RELEASED_RE.search(status.group(1)) if status else None
    if not m:
        return None
    year, quarter, month_name, day = m.groups()
    month = MONTH_NAMES.get(month_name or "")
    if month and day:
        try:
            end = datetime(int(year), month, int(day), tzinfo=timezone.utc) + timedelta(days=1)
        except ValueError:  # "February 30": no usable release date
            return None
    else:
        end = period_bounds(int(year), month, int(quarter[1]) if quarter else None)[1]
    return end, m.group(0)


def capture_problem(html: str, ts: datetime) -> str | None:
    """Why a downloaded capture taken at `ts` can't be used, or None if it can."""
    if not is_phone_page(html):
        return f"wayback served capture {iso(ts)}, not a spec page"
    release = released(html)
    if release is None:
        return f"wayback capture {iso(ts)} gives no release date"
    if ts < add_months(release[0], SETTLE_MONTHS):
        return f"wayback capture {iso(ts)} is < {SETTLE} after release"
    return None


def from_wayback(net: Net, url: str, announced: str) -> tuple[bytes | None, dict | str]:
    """(page, provenance) from the newest Wayback capture if it was taken at least
    SETTLE_MONTHS after the release, or (None, why not)."""
    if net.no_wayback:
        return None, "wayback skipped (--no-wayback)"
    ts = net.newest_capture(url)
    start = announced_start(announced)
    if ts and start and ts < add_months(start, SETTLE_MONTHS):  # release follows announcement
        return (
            None,
            f"newest wayback capture ({iso(ts)}) is < {SETTLE} after announcement",
        )
    if not ts:
        return None, "no wayback capture"
    try:
        data, final = net.wayback(url, ts.strftime("%Y%m%d%H%M%S"))
    except Unavailable as e:
        return None, str(e)
    served = re.search(r"/web/(\d{14})id_/", final)
    if served:  # Wayback may serve a neighbouring capture: check that one
        ts = datetime.strptime(served.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    problem = capture_problem(text(data), ts)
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
    """A phone's spec page: from Wayback if a capture passes the rule, else gsmarena."""
    url = f"{BASE}{slug}.php"
    data, meta = from_wayback(net, url, announced)
    if data is not None:
        return data, meta
    data = net.live(url)
    if not is_phone_page(text(data)):
        raise Unavailable(f"{meta}; gsmarena returned something that is not a spec page")
    return data, {"url": url, "source": "live", "snapshot": None, "wayback_note": meta}


def ensure_picture(net: Net, slug: str, html: str, meta: dict) -> str:
    """Download the spec page's main picture if it is not saved; updates `meta`. -> status
    word. The file name comes from the picture's URL, so a saved file is the same picture
    (--refresh re-downloads pages, not pictures: delete a picture to get it again)."""
    url = picture_url(html)
    if not url:
        meta["picture"] = None
        return "no picture on page"
    name = Path(urlsplit(url).path).name or f"{slug}.jpg"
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


def to_slug(s: str) -> str:
    """Slug from a slug, URL or file name; ValueError if it is not a phone page."""
    s = s.strip().split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1].removesuffix(".php")
    if not valid_slug(s):
        raise ValueError(s)
    return s


def targets_from_args(items: list[str]) -> list[str]:
    """Slugs from the command line: slugs, URLs, or files listing them (one per line)."""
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
            log(f"  skipping (not a phone page): {r!r}")
            continue
        if s not in out:
            out.append(s)
    return out


def read_failed() -> dict[str, dict]:
    """data/failed.tsv: latest failure per phone (old append-only files are read too)."""
    if not FAILED_TSV.exists():
        return {}
    out = {}
    for ln in FAILED_TSV.read_text(encoding="utf-8").splitlines():
        parts = ln.split("\t", 2)
        if len(parts) == 3 and parts[0] != FAILED_COLUMNS[0]:
            out[parts[1]] = dict(zip(FAILED_COLUMNS, parts))
    return out


def write_failed(failed: dict[str, dict]):
    """Rewrite data/failed.tsv (removed when nothing is failing)."""
    if not failed:
        FAILED_TSV.unlink(missing_ok=True)
        return
    lines = ["\t".join(FAILED_COLUMNS)]
    lines += ["\t".join(f[c].replace("\t", " ") for c in FAILED_COLUMNS) for f in failed.values()]
    write_atomic(FAILED_TSV, ("\n".join(lines) + "\n").encode())


def select_slugs(args, known: dict[str, dict]) -> list[str]:
    """Phones to fetch: the targets given, or the phones in data/phones.tsv, oldest first
    (they are the likeliest to have a Wayback capture taken long after release)."""
    if args.targets and args.brand:
        sys.exit("--brand selects phones from data/phones.tsv; it can't be combined with targets")
    if args.targets:
        return targets_from_args(args.targets)
    if not known:
        sys.exit(
            "data/phones.tsv is empty: run `src/scraper/scrape.py discover` first (or pass slugs)."
        )
    rows = [r for r in known.values() if r.get("kind", "phone") == "phone"]
    if args.brand:
        want = {b.lower() for b in args.brand}
        rows = [r for r in rows if r["brand"] in want]
    far = datetime.max.replace(tzinfo=timezone.utc)
    rows.sort(key=lambda r: (announced_start(r.get("announced", "")) or far, r["slug"]))
    return [r["slug"] for r in rows]


def read_meta(path: Path) -> dict | None:
    """A provenance sidecar; None if it is missing or unreadable (the phone is then
    treated as not saved and downloaded again)."""
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def is_complete(slug: str) -> bool:
    """Page, provenance and picture (or a note that the page has none) are saved."""
    meta = read_meta(PHONES_DIR / f"{slug}.json")
    return (PHONES_DIR / f"{slug}.html").exists() and meta is not None and "picture" in meta


def fetch_one(net: Net, slug: str, announced: str, args) -> tuple[str | None, str]:
    """Save one phone's page (unless saved) and its picture. -> (page source if it was
    downloaded now, log text)."""
    page_f, meta_f = PHONES_DIR / f"{slug}.html", PHONES_DIR / f"{slug}.json"
    source, meta = None, read_meta(meta_f)
    if page_f.exists() and meta is not None and not args.refresh:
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


def cmd_fetch(net: Net, args):
    """Download the raw spec page and main picture of each phone."""
    known = read_tsv()
    slugs = select_slugs(args, known)
    pending = [s for s in slugs if args.refresh or not is_complete(s)]
    todo = pending[: args.limit] if args.limit else pending
    log(
        f"{len(slugs)} phones, {len(slugs) - len(pending)} complete, {len(pending)} pending, "
        f"working on {len(todo)}"
    )
    stats = {"wayback": 0, "live": 0, "failed": 0, "deferred": 0}
    failed = read_failed()
    try:
        for i, slug in enumerate(todo, 1):
            tag = f"  [{i}/{len(todo)}] {slug}"
            try:
                source, msg = fetch_one(net, slug, known.get(slug, {}).get("announced", ""), args)
            except LiveBlocked:
                stats["deferred"] += 1
                why = "no acceptable wayback capture" + (
                    " (--wayback-only)" if net.wayback_only else ", gsmarena is blocking us"
                )
                log(f"{tag}: left for later: {why}")
                continue
            except Unavailable as e:
                stats["failed"] += 1
                failed[slug] = {"failed_at": iso(utcnow()), "slug": slug, "reason": str(e)}
                log(f"{tag}: FAILED ({e})")
                continue
            if source:
                stats[source] += 1
            failed.pop(slug, None)
            log(f"{tag}: {msg}")
    finally:
        log(
            f"\nthis run: {stats['wayback']} pages from Wayback, {stats['live']} from gsmarena, "
            f"{stats['failed']} failed, {stats['deferred']} left for later (needed gsmarena)"
        )
        write_failed(failed)
        if failed:
            log(f"{len(failed)} phone(s) failing, see {FAILED_TSV.relative_to(DATA.parent)}")
    if stats["deferred"]:
        raise LiveBlocked(f"{stats['deferred']} phone(s) left for later")


def cmd_status(_net: Net, _args):
    """What is saved, from where, and what is missing."""
    rows = read_tsv()
    phones = {s: r for s, r in rows.items() if r.get("kind", "phone") == "phone"}
    src = {"wayback": 0, "live": 0}
    no_pic, missing = [], []
    for s in phones:
        m = read_meta(PHONES_DIR / f"{s}.json")
        if m is None or not (PHONES_DIR / f"{s}.html").exists():
            missing.append(s)
            continue
        src[m.get("source", "live")] += 1
        if not m.get("picture") or not (DATA / m["picture"]["file"]).exists():
            no_pic.append(s)
    others = len(rows) - len(phones)
    log(f"devices listed: {len(rows)} ({len(phones)} phones, {others} tablets/watches not fetched)")
    log(
        f"phone pages saved: {len(phones) - len(missing)} (Wayback {src['wayback']}, "
        f"gsmarena {src['live']}), missing {len(missing)}, saved without picture {len(no_pic)}"
    )
    failed = read_failed()
    if failed:
        log(f"failing: {len(failed)} (see {FAILED_TSV.relative_to(DATA.parent)})")
    by_brand: dict[str, int] = {}
    for s in missing:
        by_brand[phones[s]["brand"]] = by_brand.get(phones[s]["brand"], 0) + 1
    if by_brand:
        top = sorted(by_brand.items(), key=lambda x: -x[1])[:15]
        log("missing by brand: " + ", ".join(f"{b} {n}" for b, n in top))


def cmd_combos(net: Net, args):
    """Download the CA / EN-DC combos list (once; again with --refresh)."""
    path = COMBOS_DIR / urlsplit(COMBOS_URL).path.rsplit("/", 1)[-1]
    if path.exists() and not args.refresh:
        log(f"{path.relative_to(DATA.parent)} already saved (--refresh to download it again)")
        return
    data = net.web(COMBOS_URL)
    if b"phoneComboData" not in data:
        raise Unavailable(f"{COMBOS_URL}: not the combos list")
    write_atomic(path, data)
    write_meta(
        path.with_suffix(".json"),
        {"url": COMBOS_URL, "downloaded_at": iso(utcnow()), "sha256": sha256(data)},
    )
    log(f"saved {path.relative_to(DATA.parent)} ({len(data):,} bytes)")


def _parser() -> argparse.ArgumentParser:
    """The command line parser (built separately from main(), which is long enough)."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--wayback-only",
        action="store_true",
        help="fetch: never contact gsmarena (pages and pictures from Wayback only)",
    )
    ap.add_argument(
        "--no-wayback",
        action="store_true",
        help="fetch: never contact the Wayback Machine (pages and pictures from gsmarena only)",
    )
    ap.add_argument(
        "--offline",
        action="store_true",
        help="never contact any endpoint; work only from files already saved",
    )
    ap.add_argument(
        "--socks5",
        metavar="FILE|LIST",
        help="route all traffic through SOCKS5 proxies: a file with one "
        "[user:pass@]host[:port] per line (# comments ok) or a comma-separated list; "
        "the first proxy is used until it stops answering or requests start failing "
        "in a row, then the next one",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _globals(p):
        """The global flags again, accepted after the subcommand too; the SUPPRESS
        defaults don't overwrite the values given before it."""
        p.add_argument(
            "--wayback-only", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS
        )
        p.add_argument(
            "--no-wayback", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS
        )
        p.add_argument(
            "--offline", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS
        )
        p.add_argument(
            "--socks5", metavar="FILE|LIST", default=argparse.SUPPRESS, help=argparse.SUPPRESS
        )

    p = sub.add_parser("discover", help="find devices in the year range -> data/phones.tsv")
    _globals(p)
    p.add_argument("--from", dest="from_year", type=int, default=2023)
    p.add_argument("--to", dest="to_year", type=int, default=2026)
    p.add_argument("--brand", nargs="+")
    p.add_argument("--refresh", action="store_true", help="re-download listing pages")
    p.add_argument(
        "--heuristic",
        action="store_true",
        help="read fewer listing pages: stop once pages hold only devices announced "
        "before --from (plus the tail); default: read every page",
    )
    p = sub.add_parser("fetch", help="download raw phone pages and their main picture")
    _globals(p)
    p.add_argument(
        "targets", nargs="*", help="slugs, URLs or files of them (default: data/phones.tsv)"
    )
    p.add_argument("--brand", action="append", help="only this brand (repeat for more)")
    p.add_argument("--limit", type=int)
    p.add_argument(
        "--refresh",
        action="store_true",
        help="download the pages again (pictures only if missing); an old page is replaced "
        "only when the new download succeeds",
    )
    st = sub.add_parser("status", help="summary of what is saved and missing")
    _globals(st)
    p = sub.add_parser("combos", help="download the CA / EN-DC combos list -> data/combos/")
    _globals(p)
    p.add_argument("--refresh", action="store_true", help="download it again")
    return ap


def main():
    """Command line."""
    ap = _parser()
    args = ap.parse_args()

    for d in (PHONES_DIR, IMAGES_DIR, LISTINGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    if args.wayback_only and args.no_wayback:
        sys.exit("--wayback-only and --no-wayback exclude each other.")
    if args.wayback_only and args.cmd == "discover":
        sys.exit("discover reads brand listings from gsmarena only; drop --wayback-only.")
    net = Net(args.wayback_only, args.offline, args.socks5, args.no_wayback)
    try:
        globals()[f"cmd_{args.cmd}"](net, args)
    except WaybackRateLimited:
        log("\nThe Wayback Machine is rate-limiting us (HTTP 429). Re-run later to resume.")
        sys.exit(2)
    except ProxiesExhausted:
        log(
            "\nEvery --socks5 proxy was dropped (not answering or failing). Saved files "
            "are kept; re-run later, or with a fresher proxy list."
        )
        sys.exit(2)
    except LiveBlocked as e:
        why = "--wayback-only" if net.wayback_only else "gsmarena is blocking us (HTTP 429/403)"
        left = f": {e.args[0]}" if e.args else ""
        log(f"\n{why}{left}. Saved files are kept; re-run later.")
        sys.exit(2)
    except Offline as e:
        log(f"\n--offline: stopped before requesting {e.args[0]}")
        sys.exit(3)
    except Unavailable as e:
        log(f"\n{e}")
        sys.exit(1)
    except KeyboardInterrupt:
        log("\nInterrupted. Saved files are kept; re-run the same command to resume.")
        sys.exit(130)


if __name__ == "__main__":
    main()
