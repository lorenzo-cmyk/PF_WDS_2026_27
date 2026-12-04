"""
Constants of the scraper: endpoints, where the snapshot lives on disk, request pacing
and the HTTP headers sent to each kind of server.

Requests are labelled by the *kind of server* they go to; the labels are the keys of
DELAYS and ATTEMPTS:

    live      www.notebookcheck.net (pages)
    cdx       the Wayback Machine's capture index (a lookup)
    wayback   the Wayback Machine's archived pages
    web       any other site
"""

from pathlib import Path

BASE = "https://www.notebookcheck.net/"
# The Notebook Library: every notebook with a review, by manufacturer and series
INDEX_URL = f"{BASE}Sorting-by-manufacturer.2670.0.html"
CDX = "https://web.archive.org/cdx/search/cdx"
WAYBACK_RAW = "https://web.archive.org/web/{ts}id_/{url}"  # id_ = bytes as archived

# The snapshot: Datasheets/data/ (not in git)
DATA = Path(__file__).resolve().parents[2] / "data"
LIBRARY_DIR = DATA / "library"
PAGES_DIR = DATA / "pages"  # a notebook's page: <id>.html, its provenance <id>.json
FAILED_TSV = DATA / "failed.tsv"  # the pages that could not be had, as of the last run
INDEX_FILE = "sorting-by-manufacturer"  # the page is saved as <name>.html, its provenance as .json

# seconds between two requests to the same kind of server
DELAYS = {"live": 6.0, "wayback": 4.5, "cdx": 2.0, "web": 1.0}
# attempts per request on HTTP 5xx, and on network errors without --socks5 (backoff 15 s, 30 s,
# ...; with --socks5 a network error is the proxy's, see transport.py). The CDX index is only
# a lookup: when it is down, the page is not looked for there, instead of waiting.
ATTEMPTS = {"live": 4, "wayback": 4, "cdx": 2, "web": 3}
# the Wayback fallback tries this many of the newest captures of a page before giving up (a
# capture can be unusable: not the page, or in an encoding this Python cannot read)
CAPTURE_TRIES = 3
# seconds a socket may stay silent while a page of the site is read (the library index is
# about 6 MB: it arrives in many reads, each well inside this)
LIVE_TIMEOUT = 60
# with --socks5, a proxy is dropped after this many requests failing in a row
SOCKS_FAILS = 2
# with --socks5, seconds to reach a proxy and finish the SOCKS5 handshake (the site
# requests themselves use their own timeout on the same socket)
PROXY_TIMEOUT = 2.5
# with --socks5, seconds to wait after a proxy was dropped because a site blocked its IP,
# so that the whole list is not burnt in seconds
PROXY_COOLDOWN = 30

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
ARCHIVE_HEADERS = {
    "User-Agent": "notebookcheck-snapshot/1.0 (personal archive; python-urllib)",
    "Accept-Encoding": "gzip",
}
