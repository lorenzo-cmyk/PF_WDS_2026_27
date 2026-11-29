"""
Recognizers for what notebookcheck.net serves: whether a response is the page asked for or a
block page, and how many notebooks the library says it holds.

No parsing of the library happens here or anywhere in the scraper; these checks only decide
whether a response is worth saving.
"""

from __future__ import annotations

import re

_TITLE_RE = re.compile(r"<title[^>]*>\s*Sorting by manufacturer\b", re.I)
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
