"""
Recognizers for what notebookcheck.net serves: whether a response is the page asked for or a
block page, and how many notebooks the library says it holds.

No parsing of the library happens here or anywhere in the scraper; these checks only decide
whether a response is worth saving.
"""

from __future__ import annotations

import re

_TITLE_RE = re.compile(r"<title[^>]*>\s*Sorting by manufacturer\b", re.I)
_CANONICAL_RE = re.compile(
    r'<link\s+rel="canonical"\s+href="[^"]*\.(\d+)\.0\.html"', re.I
)  # the address a notebook's page says it has
_PAGE_ID_RE = re.compile(r"\.(\d+)\.0\.html(?:$|[?#])")
_COUNT_RE = re.compile(r"(\d[\d.,]*)\s+notebooks found", re.I)
# what a rate limit, a bot challenge or an access error says; real pages are far bigger
_BLOCK_WORDS = (
    "too many requests",
    "just a moment",
    "attention required",
    "access denied",
    "cf-chl",
    "error 1020",
    "verify you are human",
)


def is_library_index(html: str) -> bool:
    """Tell whether `html` is the Notebook Library index ('Sorting by manufacturer'): its
    title, and the count of notebooks it lists."""
    return _TITLE_RE.search(html) is not None and notebook_count(html) is not None


def notebook_count(html: str) -> int | None:
    """The number the library announces ('17753 notebooks found'), or None if it does not."""
    found = _COUNT_RE.search(html)
    if not found:
        return None
    digits = re.sub(r"\D", "", found.group(1))
    return int(digits) if digits else None


def is_blocked(html: str) -> bool:
    """Tell whether `html` is a rate-limit / bot-challenge page.

    Those pages are small; the library index is megabytes and never matches."""
    if len(html) > 20000 or is_library_index(html):
        return False
    low = html.lower()
    return any(word in low for word in _BLOCK_WORDS)


def page_id(url: str) -> int | None:
    """The number of a page address ('.../Acemagic-AX15.815767.0.html' -> 815767), or None."""
    found = _PAGE_ID_RE.search(url)
    return int(found.group(1)) if found else None


def canonical_id(html: str) -> int | None:
    """The number in the address a page says it has (its canonical link), or None."""
    found = _CANONICAL_RE.search(html)
    return int(found.group(1)) if found else None


def is_notebook_page(html: str) -> bool:
    """Tell whether `html` is a page of the site that has a heading and says which address
    it is: a notebook's page, and not a block page or an error. Whose page it is, is for
    `canonical_id` to say (the site redirects an address it no longer knows)."""
    return canonical_id(html) is not None and "<h1" in html
