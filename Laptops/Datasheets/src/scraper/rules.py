"""
The rule that decides whether a Wayback Machine capture of a page may be used. Pure
functions: no network, no files.

Wayback is the fallback for when the site itself refuses or fails (see discover.py). The
library index is a living list, so any capture of it is better than none, and its age is
recorded beside the page; what a capture must be is the page asked for, listing notebooks.
"""

from __future__ import annotations

from datetime import datetime

from .checks import is_library_index, notebook_count
from .util import iso


def capture_problem(html: str, captured: datetime) -> str | None:
    """Return why a downloaded capture taken at `captured` can't be used, or None if it can."""
    if not is_library_index(html):
        return f"wayback served capture {iso(captured)}, not the library index"
    if not notebook_count(html):
        return f"wayback capture {iso(captured)} lists no notebooks"
    return None
