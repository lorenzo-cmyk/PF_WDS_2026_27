#!/usr/bin/env python3
"""
Local snapshot of the raw GSMArena datasheet page + main picture of every phone
announced in a year range (default 2023-2026). Python 3.10+, standard library only.
No datasheet parsing: the deliverable is the bytes exactly as served.

    python3 scrape.py discover                 # every listing page -> data/phones.tsv
    python3 scrape.py discover --heuristic     # fewer pages, stopping by announcement year
    python3 scrape.py discover --brand realme  # only some brands
    python3 scrape.py --offline discover       # re-derive everything from saved pages
    python3 scrape.py fetch                    # every phone in data/phones.tsv (+ its picture)
    python3 scrape.py fetch --limit 50         # ...or a few at a time
    python3 scrape.py fetch realme_c01-15025   # ...or specific slugs / URLs / files of them
    python3 scrape.py status                   # what is saved, from where, what is missing

Discovery. Reads the brand index, then every page of each brand's listing (50
devices a page). The page bar rounds the count down, leaving the last page unlinked
(a brand with 1,472 devices links 29 pages; the 30th holds 22), so the page count
also comes from the index total. With --heuristic, a brand is paged only until a page
has nothing in range and something older (listings run roughly newest-first), plus a
safety page, and its tail is then read backwards, because the last page collects
stragglers out of date order. A brand's pages are taken from gsmarena.com in one pass
(a listing shifts by one slot whenever a phone is announced). Each device's type comes
from the listing blurb ("... Android smartphone. Announced Oct 2026. ..."); some
watches are described as phones, so names with Watch/Band, and plain-"phone" devices
on the brand's smartwatch filter, count as watches. Every device read goes into
all_devices.tsv; those announced in the year range into phones.tsv. Tablets and
watches are listed but never fetched.

Datasheet pages, per phone:
  1. Look up the newest successful (HTTP 200) Wayback Machine capture. Use it if it
     is a real GSMArena spec page and either
       - recent: <= 30 days old (--max-age), or
       - settled: taken at least one year after the phone was announced (month from
         phones.tsv, counted from the end of that month).
  2. Otherwise download it from gsmarena.com.
Picture: the main image linked from the spec page (fdn2.gsmarena.com/vv/bigpic/...),
from gsmarena's CDN, falling back to the Wayback Machine.

Layout:
    data/phones.tsv              devices announced in the range: slug, brand, kind,
                                 announced, name, type (only kind=phone is fetched)
    data/all_devices.tsv         every device on the listing pages read, any year
    data/phones/<slug>.html      raw datasheet page (bytes as received)
    data/phones/<slug>.json      provenance: source, snapshot, sha256, picture file, ...
    data/images/<file>           raw main pictures (original file names; shared by variants)
    data/listings/<page>.html    raw brand index / listing pages used for discovery (+ .json)
    data/failed.tsv              what could not be fetched, and why (appended per run)

A saved file is never downloaded again unless you pass --refresh; every command
resumes where the last one stopped; --offline never contacts any endpoint. Requests
are sequential and throttled per host. If gsmarena answers 429 or 403 during `fetch`,
the run carries on with Wayback-only pages and leaves the rest for later; a 429 from
the Wayback Machine stops the run.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

BASE = "https://www.gsmarena.com/"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK_RAW = "https://web.archive.org/web/{ts}id_/{url}"     # id_ = bytes as archived

DATA = Path(__file__).resolve().parent / "data"
PHONES_DIR = DATA / "phones"
IMAGES_DIR = DATA / "images"
LISTINGS_DIR = DATA / "listings"
PHONES_TSV = DATA / "phones.tsv"
ALL_DEVICES_TSV = DATA / "all_devices.tsv"
FAILED_TSV = DATA / "failed.tsv"
TSV_COLUMNS = ["slug", "brand", "kind", "announced", "name", "type"]

DELAYS = {"live": 6.0, "wayback": 4.5, "cdx": 2.0, "cdn": 1.5}   # seconds between requests

BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
LIVE_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip",
    "Referer": BASE,
}
CDN_HEADERS = {"User-Agent": BROWSER_UA, "Accept": "image/*,*/*;q=0.8", "Referer": BASE}
ARCHIVE_HEADERS = {"User-Agent": "gsmarena-snapshot/1.0 (personal archive; python-urllib)",
                   "Accept-Encoding": "gzip"}


def log(msg: str):
    print(msg, file=sys.stderr, flush=True)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class WaybackRateLimited(Exception):
    pass


class LiveBlocked(Exception):
    """gsmarena answered 429/403 or a block page (or --wayback-only): no more gsmarena
    requests this run."""


class Unavailable(Exception):
    """No source produced a valid file (reason in args[0])."""


class Offline(Exception):
    """--offline and the file is not on disk (url in args[0])."""


# --------------------------------------------------------------------------
# Page checks (no parsing beyond these, the brand listings and the picture URL)
# --------------------------------------------------------------------------

def text(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def is_blocked(html: str) -> bool:
    """Rate-limit / bot-gateway pages are tiny; real pages are 25 KB+ and never match."""
    if len(html) > 15000 or is_phone_page(html):
        return False
    low = html.lower()
    return "too many requests" in low or "tollbit" in low


def is_image(b: bytes) -> bool:
    return b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" \
        or b[:4] == b"GIF8" or (b[:4] == b"RIFF" and b[8:12] == b"WEBP")


def is_phone_page(html: str) -> bool:
    return 'id="specs-list"' in html and "specs-phone-name-title" in html


def is_listing_page(html: str) -> bool:
    if is_phone_page(html) or is_blocked(html):
        return False
    brand_page = 'class="makers"' in html          # may be empty (e.g. a filter with no devices)
    brand_index = re.search(r"<span>\d+ devices</span>", html) is not None
    return brand_page or brand_index


def picture_url(html: str) -> str | None:
    m = re.search(r'class="specs-photo-main">.*?<img[^>]*?\ssrc=["\']?([^"\'\s>]+)', html, re.S)
    if not m:
        return None
    url = unescape(m.group(1))
    return "https:" + url if url.startswith("//") else url


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class Net:
    def __init__(self, wayback_only: bool = False, offline: bool = False):
        self.offline = offline
        self.wayback_only = wayback_only
        self.live_blocked = wayback_only
        self._last = dict.fromkeys(DELAYS, 0.0)

    def _throttle(self, host: str):
        wait = DELAYS[host] - (time.time() - self._last[host])
        if wait > 0:
            time.sleep(wait + random.uniform(0.2, 1.0))
        self._last[host] = time.time()

    def _open(self, host: str, url: str, headers: dict, timeout: int = 60):
        """-> (bytes, final url). Raises HTTPError for 4xx; retries network errors and 5xx."""
        if self.offline:
            raise Offline(url)
        for attempt in range(4):
            self._throttle(host)
            try:
                with urlopen(Request(url, headers=headers), timeout=timeout) as resp:
                    data = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        data = gzip.decompress(data)
                    return data, resp.geturl()
            except HTTPError as e:
                if e.code < 500:
                    raise
                err = f"HTTP {e.code}"
            except (URLError, TimeoutError, ConnectionError, OSError) as e:
                err = type(e).__name__
            backoff = 15 * 2 ** attempt
            log(f"    {host}: {err}, retrying in {backoff}s")
            time.sleep(backoff)
        raise Unavailable(f"{host} unreachable")

    # --- gsmarena.com ---
    def live(self, url: str) -> bytes:
        if self.live_blocked:
            raise LiveBlocked()
        try:
            data, _ = self._open("live", url, LIVE_HEADERS, timeout=30)
        except HTTPError as e:
            if e.code in (403, 429):              # rate limit / bot challenge: stop asking
                self.live_blocked = True
                raise LiveBlocked()
            raise Unavailable(f"gsmarena HTTP {e.code}")
        if is_blocked(text(data)):
            self.live_blocked = True
            raise LiveBlocked()
        return data

    # --- Wayback Machine ---
    def newest_capture(self, url: str) -> datetime | None:
        """Timestamp of the newest HTTP-200 HTML capture of `url`, or None."""
        q = (f"{CDX}?url={quote(url, safe='')}&output=json&fl=timestamp"
             f"&filter=statuscode:200&filter=mimetype:text/html&limit=-1")
        try:
            data, _ = self._open("cdx", q, ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited()
            return None
        except Unavailable:
            log("    wayback index unreachable; using gsmarena")
            return None
        try:
            rows = json.loads(data or b"[]")
        except json.JSONDecodeError:
            return None
        if len(rows) < 2:                       # first row is the header
            return None
        return datetime.strptime(rows[-1][0], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)

    def wayback(self, url: str, ts: str) -> tuple[bytes, str]:
        try:
            data, final = self._open("wayback", WAYBACK_RAW.format(ts=ts, url=url), ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited()
            raise Unavailable(f"wayback HTTP {e.code}")
        return data, final

    # --- pictures ---
    def picture(self, url: str) -> tuple[bytes, str]:
        """-> (bytes, source). gsmarena CDN first (unless --wayback-only), then Wayback."""
        if not self.wayback_only:
            try:
                data, _ = self._open("cdn", url, CDN_HEADERS, timeout=30)
                if is_image(data):
                    return data, "cdn"
                log("    picture: CDN returned something that is not an image, trying Wayback")
            except (HTTPError, Unavailable) as e:
                log(f"    picture: CDN failed ({e}), trying Wayback")
        try:
            data, _ = self._open("wayback", WAYBACK_RAW.format(ts="29991231000000", url=url),
                                 ARCHIVE_HEADERS)
        except HTTPError as e:
            if e.code == 429:
                raise WaybackRateLimited()
            raise Unavailable(f"picture not available (wayback HTTP {e.code})")
        if not is_image(data):
            raise Unavailable("picture not available (no valid image from CDN or Wayback)")
        return data, "wayback"


def write_atomic(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_meta(path: Path, meta: dict):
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
        b = brands.setdefault(bid, {"brand": href.split("-phones-")[0], "id": bid,
                                    "name": unescape(name).strip(), "url": href, "devices": None})
        if count and b["devices"] is None:
            b["devices"] = int(count)
    return sorted(brands.values(), key=lambda b: b["name"].lower())


def classify(blurb: str, name: str = "") -> tuple[str, str]:
    """('phone'|'tablet'|'watch', device word) from the blurb's first sentence, e.g.
    'Realme C01 Android smartphone.' -> ('phone', 'smartphone'),
    'Nokia 105 4G (2023) feature phone.' -> ('phone', 'feature phone'),
    'Nokia 110 4G (2024) phone.' -> ('phone', 'phone').
    Some watches are described as phones ('Huawei Watch Fit 4 phone.'), so a device
    named "... Watch ..." or "... Band ..." is a watch whatever the blurb says."""
    first = blurb.split(". Announced")[0].split(". ")[0].strip().rstrip(".")
    words = first.split()                                   # name first, device word last
    if words[-1:] == ["phone"]:                             # "feature phone", "(2024) phone"
        type_words = "feature phone" if words[-2:-1] == ["feature"] else "phone"
    else:
        type_words = " ".join(words[-1:])
    low = type_words.lower()
    if "tablet" in low:
        return "tablet", type_words
    if "watch" in low or re.search(r"\b(watch|band)\b", name, re.I):
        return "watch", "watch" if "watch" not in low else type_words
    return "phone", type_words


# Slugs become file names: anything gsmarena uses (e.g. samsung_ch@t_333-5634,
# vivo_y51_(2020,_december)-10621) except path separators, quotes, spaces and "..".
SLUG_RE = re.compile(r"""[^\s/\\"'<>|?#]+-\d+""")


def valid_slug(slug: str) -> bool:
    return bool(SLUG_RE.fullmatch(slug)) and ".." not in slug and not slug.startswith(".")


def phones_from_listing(html: str) -> tuple[list[dict], int]:
    """All devices on one listing page, plus the highest page number the bar links to."""
    phones = []
    for m in re.finditer(r'<li><a href="([^"]+?)\.php">(<img[^>]*>)<strong><span>(.*?)</span>', html, re.S):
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
        kind, type_words = classify(blurb, name) if blurb else ("phone", "")
        phones.append({
            "slug": slug, "name": name, "kind": kind, "type": type_words,
            "year": int(ann.group(2)) if ann else None,
            "announced": f"{ann.group(2)} {ann.group(1) or ''}".strip() if ann else "",
        })
    nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
    pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
    return phones, max(pages, default=1)


def read_tsv(path: Path = PHONES_TSV) -> dict[str, dict]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    header = lines[0].split("\t")
    return {r["slug"]: r for r in (dict(zip(header, ln.split("\t"))) for ln in lines[1:] if ln)}


def write_tsv(rows: dict[str, dict], path: Path = PHONES_TSV):
    out = ["\t".join(TSV_COLUMNS)]
    for r in sorted(rows.values(), key=lambda r: (r["brand"], r["slug"])):
        out.append("\t".join(str(r.get(c, "")).replace("\t", " ") for c in TSV_COLUMNS))
    write_atomic(path, ("\n".join(out) + "\n").encode())


def listing(net: Net, path: str, name: str, refresh: bool) -> str:
    f = LISTINGS_DIR / f"{name}.html"
    if f.exists() and not refresh:
        return text(f.read_bytes())
    url = BASE + path
    data = net.live(url)
    if not is_listing_page(text(data)):
        raise Unavailable(f"{url}: unexpected page")
    write_atomic(f, data)
    write_meta(f.with_suffix(".json"), {"url": url, "source": "live",
                                        "downloaded_at": iso(utcnow()), "sha256": sha256(data)})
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
    return [p for p in phones
            if p["year"] is not None and args.from_year <= p["year"] <= args.to_year]


def page_path(b: dict, page: int) -> str:
    return b["url"] if page == 1 else f'{b["brand"]}-phones-f-{b["id"]}-0-p{page}.php'


def read_brand(net: Net, b: dict, args, refresh: bool) -> tuple[list[dict], str, str | None]:
    """Every device on the pages read for one brand, a note of which pages, and the
    URL of the first page that was not available (--offline), if any.

    The page bar rounds the page count down: a brand with 1,472 devices links 29 pages
    and leaves the 30th (22 devices) unlinked. So the count is taken from the brand
    index too. --heuristic stops paging once a page has nothing in range and something
    older (plus a safety page), then reads the tail backwards, because the last page
    collects stragglers out of date order."""
    seen: list[dict] = []
    first, linked = phones_from_listing(listing(net, page_path(b, 1), f'{b["brand"]}-p1', refresh))
    pages = max(linked, -(-(b["devices"] or 0) // 50))

    def read(page: int) -> list[dict] | None:
        """Devices on `page`; None if it is an unlinked page that does not exist."""
        try:
            html = listing(net, page_path(b, page), f'{b["brand"]}-p{page}', refresh)
        except Unavailable:
            if page > linked:
                return None
            raise
        return phones_from_listing(html)[0]

    missing, head = None, None
    page, misses, phones = 1, 0, first
    try:
        while True:
            seen += phones
            in_range = in_year_range(phones, args)
            older = any(p["year"] and p["year"] < args.from_year for p in phones)
            misses = misses + 1 if (not in_range and older) else 0
            if (args.heuristic and misses == 2) or page == pages:  # stop page + safety page
                break
            page += 1
            phones = read(page)
            if phones is None:                  # the index total was off: no such page
                pages = page = page - 1
                break
        head, tail = page, pages
        while args.heuristic and tail > head:
            phones = read(tail)
            if phones is not None:
                seen += phones
                if not in_year_range(phones, args):
                    break
            tail -= 1
    except Offline as e:
        missing = str(e.args[0])
        if head is None:                        # failed while paging forward: no tail read
            head, tail = page - 1, pages + 1
        else:                                   # failed in the tail: tail..pages not read
            tail += 1
    note = f"{head} of {pages}"
    if args.heuristic and head < tail <= pages:
        note += f", tail p{tail}-p{pages}"
    if pages > linked:
        note += f" (p{linked + 1}-p{pages} not linked by gsmarena)"
    return list({p["slug"]: p for p in seen}.values()), note, missing


def cmd_discover(net: Net, args):
    brands = brands_from_index(listing(net, "makers.php3", "makers", args.refresh and not net.offline))
    if args.brand:
        want = {b.lower() for b in args.brand}
        brands = [b for b in brands if b["brand"] in want or b["name"].lower() in want]
        if not brands:
            sys.exit(f"no such brand(s): {' '.join(args.brand)}")
    rows, catalog = read_tsv(PHONES_TSV), read_tsv(ALL_DEVICES_TSV)
    mode = "heuristic (stop early by announcement year)" if args.heuristic else "all pages"
    log(f"{len(brands)} brand(s), mode: {mode}; keeping devices announced "
        f"{args.from_year}-{args.to_year} (rumored, not-yet-announced devices are skipped)")
    incomplete, short = [], []
    for b in brands:
        # A brand's pages are only reused from disk if the whole brand finished in one
        # pass (marker file); otherwise all of them are downloaded again, together.
        marker = LISTINGS_DIR / f'{b["brand"]}.done'
        refresh = (args.refresh or not marker.exists()) and not net.offline
        if refresh:          # dropped first: an interrupted refresh must not mix old and new
            marker.unlink(missing_ok=True)
        try:
            devices, note, missing = read_brand(net, b, args, refresh)
        except Offline as e:                    # not even page 1 is saved
            incomplete.append(f'{b["name"]}: {e.args[0]}')
            log(f'  {b["name"]}: skipped, page 1 not saved locally')
            continue
        if missing:
            # Keep the marker: once online, only the missing page needs downloading (pages
            # read after the others can only repeat a device, never miss one).
            incomplete.append(f'{b["name"]}: {missing}')
            note += f"; INCOMPLETE, not saved locally: {missing}"
        kept = in_year_range(devices, args)
        in_range_slugs = {p["slug"] for p in kept}
        # A plain "phone" blurb can hide a watch (e.g. Xiaomi Black Shark GS3): check
        # those against the brand's smartwatch filter. Only in-range devices trigger the
        # extra request; older plain-"phone" devices are feature phones (checked by hand).
        if any(p["kind"] == "phone" and p["type"] == "phone" for p in kept):
            watches = smartwatch_slugs(net, b, refresh)
            if watches is None:
                incomplete.append(f'{b["name"]}: smartwatch filter page missing offline')
            for p in devices:
                if watches and p["kind"] == "phone" and p["slug"] in watches:
                    p["kind"], p["type"] = "watch", "watch"
        # The brand was read in full: its rows are replaced, so devices that left the
        # listing or the year range don't linger.
        rows = {k: v for k, v in rows.items() if v["brand"] != b["brand"]}
        catalog = {k: v for k, v in catalog.items() if v["brand"] != b["brand"]}
        for p in devices:
            row = {"slug": p["slug"], "brand": b["brand"], "kind": p["kind"],
                   "announced": p["announced"], "name": p["name"], "type": p["type"]}
            catalog[p["slug"]] = row
            if p["slug"] in in_range_slugs:
                rows[p["slug"]] = row
        write_tsv(rows, PHONES_TSV)
        write_tsv(catalog, ALL_DEVICES_TSV)
        if not missing:
            marker.write_text(f"{iso(utcnow())}\tpages read: {note}\n")
        if not args.heuristic and not missing and b["devices"] is not None \
                and len(devices) != b["devices"]:
            short.append(f'{b["name"]} {len(devices)}/{b["devices"]}')
        counts = {k: sum(p["kind"] == k for p in kept) for k in ("phone", "tablet", "watch")}
        log(f'  {b["name"]}: {counts["phone"]} phones, {counts["tablet"]} tablets, '
            f'{counts["watch"]} watches in range; {len(devices)} devices read; pages read: {note}')
    phones = sum(r["kind"] == "phone" for r in rows.values())
    log(f"data/phones.tsv: {len(rows)} devices in range, {phones} phones")
    log(f"data/all_devices.tsv: {len(catalog)} devices of any year"
        + (" (partial: --heuristic skips pages)" if args.heuristic else ""))
    if short:
        log("devices read differ from the brand index count: " + ", ".join(short))
    if incomplete:
        log(f"{len(incomplete)} item(s) need the network:")
        for i in incomplete:
            log(f"  {i}")


# --------------------------------------------------------------------------
# Datasheet pages + pictures
# --------------------------------------------------------------------------

MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def settled_after(announced: str) -> datetime | None:
    """One year after the END of the announcement period: '2023 Mar' -> 2024-04-01,
    '2023 Q2' -> 2024-07-01, '2023' -> 2025-01-01. Unknown -> None."""
    parts = (announced or "").split()
    if not parts or not parts[0].isdigit():
        return None
    year = int(parts[0])
    period = parts[1] if len(parts) > 1 else ""
    quarter = re.fullmatch(r"Q([1-4])|([1-4])Q", period)
    if period in MONTHS or quarter:
        last = MONTHS[period] if period in MONTHS else 3 * int(quarter.group(1) or quarter.group(2))
        month = last + 1
        year, month = (year + 1, 1) if month == 13 else (year, month)
    else:
        year, month = year + 1, 1
    return datetime(year + 1, month, 1, tzinfo=timezone.utc)


def fetch_page(net: Net, slug: str, announced: str, max_age: timedelta) -> tuple[bytes, dict]:
    url = f"{BASE}{slug}.php"
    settled = settled_after(announced)

    def acceptable(ts: datetime) -> str | None:
        if utcnow() - ts <= max_age:
            return f"capture <= {max_age.days} days old"
        if settled and ts >= settled:
            return f"capture taken >= 1 year after announcement ({announced})"
        return None

    ts = net.newest_capture(url)
    note = "no wayback capture"
    if ts:
        age, why = utcnow() - ts, acceptable(ts)
        if why:
            stamp = ts.strftime("%Y%m%d%H%M%S")
            try:
                data, final = net.wayback(url, stamp)
            except Unavailable as e:
                data, note = None, str(e)
            served = re.search(r"/web/(\d{14})id_/", final) if data is not None else None
            if served:                                # Wayback may serve a neighbouring capture
                ts = datetime.strptime(served.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                why = acceptable(ts)
            if data is not None and why and is_phone_page(text(data)):
                return data, {"url": url, "source": "wayback", "snapshot": iso(ts),
                              "snapshot_url": final.replace("id_/", "/", 1),
                              "accepted_because": why}
            if data is not None:
                note = (f"wayback served capture {iso(ts)}, "
                        + ("not a spec page" if why else "which fails the age rules"))
        else:
            note = (f"newest wayback capture is {age.days} days old (limit {max_age.days})"
                    + (f" and was taken before {settled:%Y-%m-%d}, < 1 year after announcement"
                       if settled else "; announcement date unknown, so the 1-year rule can't apply"))
    data = net.live(url)
    if not is_phone_page(text(data)):
        raise Unavailable(f"{note}; gsmarena returned something that is not a spec page")
    return data, {"url": url, "source": "live", "snapshot": None, "wayback_note": note}


def ensure_picture(net: Net, slug: str, html: str, meta: dict, refresh: bool) -> str:
    """Download the spec page's main picture if needed; updates `meta`. -> status word."""
    url = picture_url(html)
    if not url:
        meta["picture"] = None
        return "no picture on page"
    name = Path(urlsplit(url).path).name or f"{slug}.jpg"
    f = IMAGES_DIR / name
    if not f.exists() or refresh:
        data, source = net.picture(url)
        write_atomic(f, data)
        write_meta(IMAGES_DIR / f"{name}.json", {"url": url, "source": source,
                                                "downloaded_at": iso(utcnow()),
                                                "sha256": sha256(data), "bytes": len(data)})
        status = f"picture {len(data) // 1024} KB ({source})"
    else:
        status = "picture already saved"
    meta["picture"] = {"url": url, "file": f"images/{name}"}
    return status


def to_slug(s: str) -> str:
    s = s.strip().split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1].removesuffix(".php")
    if not valid_slug(s):
        raise ValueError(s)
    return s


def targets_from_args(items: list[str]) -> list[str]:
    raw = []
    for it in items:
        p = Path(it)
        if p.is_file():
            raw += [ln for ln in p.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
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


def cmd_fetch(net: Net, args):
    known = read_tsv()
    if args.targets:
        slugs = targets_from_args(args.targets)
    else:
        if not known:
            sys.exit("data/phones.tsv is empty: run `scrape.py discover` first (or pass slugs).")
        rows = [r for r in known.values() if r.get("kind", "phone") == "phone"]
        if args.brand:
            want = {b.lower() for b in args.brand}
            rows = [r for r in rows if r["brand"] in want]
        # oldest first: they are the likeliest to have a settled Wayback capture
        far = datetime.max.replace(tzinfo=timezone.utc)
        rows.sort(key=lambda r: (settled_after(r.get("announced", "")) or far, r["slug"]))
        slugs = [r["slug"] for r in rows]

    def done(s):
        return (PHONES_DIR / f"{s}.html").exists() and (PHONES_DIR / f"{s}.json").exists() \
            and "picture" in json.loads((PHONES_DIR / f"{s}.json").read_text())

    pending = [s for s in slugs if args.refresh or not done(s)]
    todo = pending[: args.limit] if args.limit else pending
    log(f"{len(slugs)} phones, {len(slugs) - len(pending)} complete, {len(pending)} pending, "
        f"working on {len(todo)}")
    max_age = timedelta(days=args.max_age)
    stats = {"wayback": 0, "live": 0, "failed": 0, "deferred": 0}
    failures = []
    try:
        for i, slug in enumerate(todo, 1):
            tag = f"  [{i}/{len(todo)}] {slug}"
            page_f, meta_f = PHONES_DIR / f"{slug}.html", PHONES_DIR / f"{slug}.json"
            try:
                if page_f.exists() and meta_f.exists() and not args.refresh:
                    data, meta, src = page_f.read_bytes(), json.loads(meta_f.read_text()), "page already saved"
                else:
                    data, meta = fetch_page(net, slug, known.get(slug, {}).get("announced", ""), max_age)
                    meta.update(downloaded_at=iso(utcnow()), sha256=sha256(data), bytes=len(data))
                    write_atomic(page_f, data)
                    write_meta(meta_f, meta)       # saved before the picture: page is the priority
                    stats[meta["source"]] += 1
                    src = (f'wayback {meta["snapshot"][:10]}' if meta["source"] == "wayback"
                           else "gsmarena")
                pic = ensure_picture(net, slug, text(data), meta, args.refresh)
                write_meta(meta_f, meta)
                log(f"{tag}: {src}, {pic}")
            except LiveBlocked:
                stats["deferred"] += 1
                if stats["deferred"] == 1:
                    why = ("--wayback-only and no acceptable capture" if net.wayback_only
                           else "gsmarena is blocking us")
                    log(f"{tag}: {why}; leaving such phones for later, continuing with Wayback")
            except Unavailable as e:
                stats["failed"] += 1
                failures.append((slug, str(e)))
                log(f"{tag}: FAILED ({e})")
    finally:
        log(f"\nthis run: {stats['wayback']} pages from Wayback, {stats['live']} from gsmarena, "
            f"{stats['failed']} failed, {stats['deferred']} left for later (needed gsmarena)")
        if failures:
            with FAILED_TSV.open("a", encoding="utf-8") as fh:
                for slug, why in failures:
                    fh.write(f"{iso(utcnow())}\t{slug}\t{why}\n")
            log(f"failures appended to {FAILED_TSV.relative_to(DATA.parent)}")


def cmd_status(net, args):
    rows = read_tsv()
    phones = {s: r for s, r in rows.items() if r.get("kind", "phone") == "phone"}
    src = {"wayback": 0, "live": 0}
    no_pic, missing = [], []
    for s in phones:
        mf = PHONES_DIR / f"{s}.json"
        if not (PHONES_DIR / f"{s}.html").exists() or not mf.exists():
            missing.append(s)
            continue
        m = json.loads(mf.read_text())
        src[m.get("source", "live")] += 1
        if not m.get("picture") or not (DATA / m["picture"]["file"]).exists():
            no_pic.append(s)
    others = len(rows) - len(phones)
    log(f"devices listed: {len(rows)} ({len(phones)} phones, {others} tablets/watches not fetched)")
    log(f"phone pages saved: {len(phones) - len(missing)} (Wayback {src['wayback']}, "
        f"gsmarena {src['live']}), missing {len(missing)}, saved without picture {len(no_pic)}")
    by_brand: dict[str, int] = {}
    for s in missing:
        by_brand[phones[s]["brand"]] = by_brand.get(phones[s]["brand"], 0) + 1
    if by_brand:
        top = sorted(by_brand.items(), key=lambda x: -x[1])[:15]
        log("missing by brand: " + ", ".join(f"{b} {n}" for b, n in top))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wayback-only", action="store_true",
                    help="fetch: never contact gsmarena (pages and pictures from Wayback only)")
    ap.add_argument("--offline", action="store_true",
                    help="never contact any endpoint; work only from files already saved")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("discover", help="find devices in the year range -> data/phones.tsv")
    p.add_argument("--from", dest="from_year", type=int, default=2023)
    p.add_argument("--to", dest="to_year", type=int, default=2026)
    p.add_argument("--brand", nargs="+")
    p.add_argument("--refresh", action="store_true", help="re-download listing pages")
    p.add_argument("--heuristic", action="store_true",
                   help="read fewer listing pages: stop once pages hold only devices announced "
                        "before --from (plus the tail); default: read every page")
    p = sub.add_parser("fetch", help="download raw phone pages and their main picture")
    p.add_argument("targets", nargs="*", help="slugs, URLs or files of them (default: data/phones.tsv)")
    p.add_argument("--brand", nargs="+")
    p.add_argument("--limit", type=int)
    p.add_argument("--max-age", type=int, default=30, help="max Wayback capture age, days (30)")
    p.add_argument("--refresh", action="store_true", help="re-download files already saved")
    sub.add_parser("status", help="summary of what is saved and missing")
    args = ap.parse_args()

    for d in (PHONES_DIR, IMAGES_DIR, LISTINGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    if args.wayback_only and args.cmd == "discover":
        sys.exit("discover reads brand listings from gsmarena only; drop --wayback-only.")
    net = Net(args.wayback_only, args.offline)
    try:
        globals()[f"cmd_{args.cmd}"](net, args)
    except WaybackRateLimited:
        log("\nThe Wayback Machine is rate-limiting us (HTTP 429). Re-run later to resume.")
        sys.exit(2)
    except LiveBlocked:
        log("\ngsmarena is blocking us (HTTP 429/403). Saved files are kept; re-run later.")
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
