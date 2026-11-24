"""
Recognizers for what gsmarena serves: which kind of page (or picture) a response is, the
main picture's URL, and which slugs and file names are safe to use on disk.

No datasheet parsing happens here or anywhere in the scraper; the full parsers are in
src/parsers/. These checks only decide whether a response is worth saving.
"""

from __future__ import annotations

import re
from html import unescape

# Slugs become file names: anything gsmarena uses (e.g. samsung_ch@t_333-5634,
# vivo_y51_(2020,_december)-10621) except path separators, quotes, spaces and "..".
# Same rule as the Slug type in parsers/base_models.py (kept here so the scraper has no
# dependencies).
SLUG_RE = re.compile(r"""[^\s/\\"'<>|?#]+-\d+""")
_FILE_NAME_RE = re.compile(r"[^/\\\x00]+")


def is_phone_page(html: str) -> bool:
    """Tell whether `html` is a real gsmarena spec page."""
    return 'id="specs-list"' in html and "specs-phone-name-title" in html


_CANONICAL_RE = re.compile(r'<link rel="canonical" href="https://www\.gsmarena\.com/([^"/]+)\.php"')


def page_slug(html: str) -> str | None:
    """The slug of the phone a spec page says it is (its canonical link), or None when it has
    none (old pages) and cannot tell."""
    m = _CANONICAL_RE.search(html)
    return unescape(m.group(1)) if m else None


def is_blocked(html: str) -> bool:
    """Tell whether `html` is a rate-limit / bot-gateway page.

    Those pages are tiny; real pages are 25 KB+ and never match."""
    if len(html) > 15000 or is_phone_page(html):
        return False
    low = html.lower()
    return "too many requests" in low or "tollbit" in low


def is_listing_page(html: str) -> bool:
    """Tell whether `html` is a brand listing page or the brand index."""
    if is_phone_page(html) or is_blocked(html):
        return False
    brand_page = 'class="makers"' in html  # may be empty (e.g. a filter with no devices)
    brand_index = re.search(r"<span>\d+ devices</span>", html) is not None
    return brand_page or brand_index


def is_image(data: bytes) -> bool:
    """Tell whether `data` is a JPEG, PNG, GIF or WebP image, by its magic bytes."""
    return (
        data[:3] == b"\xff\xd8\xff"
        or data[:8] == b"\x89PNG\r\n\x1a\n"
        or data[:4] == b"GIF8"
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def picture_url(html: str) -> str | None:
    """Return the URL of the spec page's main picture, or None if the page has none. Only an
    image inside the photo block counts (up to its </div>): one further down the page is an ad
    or another phone's."""
    m = re.search(
        r'class="specs-photo-main">(?:(?!</div>).)*?<img[^>]*?\ssrc=["\']?([^"\'\s>]+)', html, re.S
    )
    if not m:
        return None
    url = unescape(m.group(1))
    return "https:" + url if url.startswith("//") else url


def valid_slug(slug: str) -> bool:
    """Tell whether `slug` ('realme_c01-15025') is safe to use as a file name."""
    return bool(SLUG_RE.fullmatch(slug)) and ".." not in slug and not slug.startswith(".")


def valid_file_name(name: str) -> bool:
    """Tell whether `name` is safe to use as a file name in a flat directory."""
    return bool(_FILE_NAME_RE.fullmatch(name)) and not name.startswith(".")


def norm_brand(name: str) -> str:
    """Normalise a brand for comparison: lower case, letters and digits only, so that the
    slug 'sony_ericsson' and the name 'Sony Ericsson' are the same brand."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def to_slug(item: str) -> str:
    """Return the slug in a slug, a spec page URL or a file name.

    Raises ValueError if `item` is not a phone page."""
    s = item.strip().split("#")[0].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    s = s.removesuffix(".php")
    if not valid_slug(s):
        raise ValueError(s)
    return s
