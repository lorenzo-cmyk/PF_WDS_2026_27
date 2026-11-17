"""
Constants of the scraper: endpoints, where the snapshot lives on disk, request pacing
and the HTTP headers sent to each kind of server.

Requests are labelled by the *kind of server* they go to; the labels are the keys of
DELAYS and ATTEMPTS:

    live      www.gsmarena.com (pages)
    cdn       fdn2.gsmarena.com (pictures)
    cdx       the Wayback Machine's capture index (a lookup)
    wayback   the Wayback Machine's archived pages and pictures
    web       any other site (the combos list)
"""

from pathlib import Path

BASE = "https://www.gsmarena.com/"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK_RAW = "https://web.archive.org/web/{ts}id_/{url}"  # id_ = bytes as archived
# Per-phone LTE CA / EN-DC combos measured on Taiwan's networks (a JS file of data)
COMBOS_URL = "https://aizhen-93.github.io/Telecom/SpectrumInfo466_v1/phone-combo-data.js"

# The snapshot: Datasheets/data/ (not in git)
DATA = Path(__file__).resolve().parents[2] / "data"
PHONES_DIR = DATA / "phones"
IMAGES_DIR = DATA / "images"
LISTINGS_DIR = DATA / "listings"
COMBOS_DIR = DATA / "combos"
PHONES_TSV = DATA / "phones.tsv"
FAILED_TSV = DATA / "failed.tsv"
TSV_COLUMNS = ["slug", "brand", "kind", "announced"]
FAILED_COLUMNS = ["failed_at", "slug", "reason"]

# seconds between two requests to the same kind of server
DELAYS = {"live": 6.0, "wayback": 4.5, "cdx": 2.0, "cdn": 1.5, "web": 1.0}
# attempts per request on HTTP 5xx, and on network errors without --socks5 (backoff 15 s, 30 s,
# ...; with --socks5 a network error is the proxy's, see transport.py). The CDX index is only
# a lookup: when it is down, fall back to gsmarena quickly instead of waiting.
ATTEMPTS = {"live": 4, "wayback": 4, "cdx": 2, "cdn": 3, "web": 3}
# with --socks5, a proxy is dropped after this many requests failing in a row
SOCKS_FAILS = 2
# with --socks5, seconds to reach a proxy and finish the SOCKS5 handshake (the site
# requests themselves use their own timeout on the same socket)
PROXY_TIMEOUT = 2.5
# with --socks5, seconds to wait after a proxy was dropped because a site blocked its IP,
# so that the whole list is not burnt in seconds
PROXY_COOLDOWN = 30

# A Wayback capture is used if it was taken this long (months) after the release: about
# the time it takes for the datasheet's errors to be found and fixed.
SETTLE_MONTHS = 1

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
