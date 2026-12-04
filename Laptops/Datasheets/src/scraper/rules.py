"""
The rule that decides whether a Wayback Machine capture of a page may be used. Pure
functions: no network, no files.

Wayback is the fallback for when the site itself refuses or fails (see discover.py). The
library index is a living list, so any capture of it is better than none, and its age is
recorded beside the page; what a capture must be is the page asked for, listing notebooks.
"""

from __future__ import annotations

from datetime import datetime

from .checks import canonical_id, is_library_index, is_notebook_page, notebook_count
from .util import iso


def capture_problem(html: str, captured: datetime) -> str | None:
    """Return why a downloaded capture taken at `captured` can't be used, or None if it can."""
    if not is_library_index(html):
        return f"wayback served capture {iso(captured)}, not the library index"
    if not notebook_count(html):
        return f"wayback capture {iso(captured)} lists no notebooks"
    return None


def page_capture_problem(html: str, captured: datetime, nbc_id: int) -> str | None:
    """Return why a capture of notebook `nbc_id`'s page, taken at `captured`, can't be used, or
    None if it can: it must be that page (a capture of a page that was since moved or removed
    can be another's). Its age is recorded beside the page, not judged: reviews do not change."""
    if not is_notebook_page(html):
        return f"wayback served capture {iso(captured)}, not a notebook page"
    other = canonical_id(html)
    if other != nbc_id:
        return f"wayback capture {iso(captured)} is the page of {other}"
    return None
