"""When a Wayback capture of the library index may be used (rules.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check
from datetime import datetime, timezone

from src.scraper.rules import capture_problem

from .support import library_page

WHEN = datetime(2026, 7, 23, 19, 37, 54, tzinfo=timezone.utc)


def test_a_capture_that_is_the_library_index_is_usable_whatever_its_age():
    assert capture_problem(library_page(), WHEN) is None
    assert capture_problem(library_page(), datetime(2012, 1, 1, tzinfo=timezone.utc)) is None


def test_a_capture_that_is_another_page_is_refused():
    why = capture_problem("<html>a login wall</html>", WHEN)
    assert why == "wayback served capture 2026-07-23T19:37:54Z, not the library index"


def test_a_capture_that_lists_no_notebooks_is_refused():
    why = capture_problem(library_page(count=0), WHEN)
    assert why == "wayback capture 2026-07-23T19:37:54Z lists no notebooks"
