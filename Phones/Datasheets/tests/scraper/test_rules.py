"""The Wayback acceptance rule: a capture counts only if it is a spec page taken at least
one month after the release, and the date arithmetic behind it."""

from datetime import datetime, timezone

import pytest

from src.scraper import rules

from .support import spec_page


def utc(*ymd, hms=(0, 0, 0)):
    """A UTC datetime."""
    return datetime(*ymd, *hms, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (utc(2025, 1, 15), 1, utc(2025, 2, 15)),
        (utc(2025, 11, 20), 3, utc(2026, 2, 20)),  # across the year end
        (utc(2025, 12, 5), 1, utc(2026, 1, 5)),
        (utc(2025, 8, 31), 6, utc(2026, 3, 1)),  # February has no 31st: never early
        (utc(2025, 1, 31), 1, utc(2025, 3, 1)),
        (utc(2024, 1, 29), 1, utc(2024, 2, 29)),  # a leap year has a 29th
        (utc(2024, 1, 30), 1, utc(2024, 3, 1)),  # ... but not a 30th
        (utc(2025, 3, 31), 1, utc(2025, 5, 1)),  # April has 30 days
        (utc(2025, 10, 31), 1, utc(2025, 12, 1)),  # November has 30 days
    ],
)
def test_add_months(start, months, expected):
    """Months are added whole; a missing day moves to the first of the next month."""
    assert rules.add_months(start, months) == expected


def test_add_months_keeps_the_time_of_day():
    """Only the date changes."""
    assert rules.add_months(utc(2025, 1, 15, hms=(13, 45, 9)), 1) == utc(
        2025, 2, 15, hms=(13, 45, 9)
    )


@pytest.mark.parametrize(
    ("args", "start", "end"),
    [
        ((2025, 2, None), utc(2025, 2, 1), utc(2025, 3, 1)),
        ((2025, 12, None), utc(2025, 12, 1), utc(2026, 1, 1)),
        ((2025, None, 2), utc(2025, 4, 1), utc(2025, 7, 1)),
        ((2025, None, 4), utc(2025, 10, 1), utc(2026, 1, 1)),
        ((2025, None, None), utc(2025, 1, 1), utc(2026, 1, 1)),
    ],
)
def test_period_bounds(args, start, end):
    """A month, a quarter or a year ends at the first moment after it."""
    assert rules.period_bounds(*args) == (start, end)


@pytest.mark.parametrize(
    ("announced", "expected"),
    [
        ("2023 Mar", utc(2023, 3, 1)),
        ("2023 Q2", utc(2023, 4, 1)),
        ("2023 2Q", utc(2023, 4, 1)),
        ("2023", utc(2023, 1, 1)),
        ("2023 Smarch", utc(2023, 1, 1)),  # an unknown period is read as the whole year
    ],
)
def test_announced_start(announced, expected):
    """phones.tsv's announced value gives the start of its month, quarter or year."""
    assert rules.announced_start(announced) == expected


@pytest.mark.parametrize("announced", ["", "Q2", "soon 2023", None])
def test_announced_start_without_a_year(announced):
    """No leading year, no start."""
    assert rules.announced_start(announced) is None


@pytest.mark.parametrize(
    ("status", "end", "label"),
    [
        ("Available. Released 2025, February 07", utc(2025, 2, 8), "Released 2025, February 07"),
        ("Available. Released 2024, December 31", utc(2025, 1, 1), "Released 2024, December 31"),
        ("Available. Released 2025, February", utc(2025, 3, 1), "Released 2025, February"),
        ("Available. Released 2024, Q2", utc(2024, 7, 1), "Released 2024, Q2"),
        ("Available. Released 2023", utc(2024, 1, 1), "Released 2023"),
    ],
)
def test_release_is_counted_from_the_end_of_the_period_given(status, end, label):
    """The release moment is the end of the day, month, quarter or year the page gives."""
    assert rules.released(spec_page(status=status)) == (end, label)


@pytest.mark.parametrize(
    "status",
    [
        "Coming soon. Exp. release 2026, Q1",
        "Cancelled",
        "Available. Released 2025, Soon",  # not a month: not the whole year either
        "Available. Released 2025, February 30",  # impossible date
        "",
    ],
)
def test_no_usable_release_date(status):
    """Unreleased, cancelled or impossible dates give no release."""
    assert rules.released(spec_page(status=status)) is None


def test_release_needs_a_status_cell():
    """A page without the Status cell has no release date."""
    assert rules.released("<html>Released 2025, February 07</html>") is None


@pytest.mark.parametrize(
    ("announced", "captured", "too_early"),
    [
        ("2025 Mar", utc(2025, 3, 31), True),
        ("2025 Mar", utc(2025, 4, 1), False),  # exactly one month after the period start
        ("2025 Q2", utc(2025, 4, 20), True),
        ("2025", utc(2025, 1, 31), True),
        ("", utc(2000, 1, 1), False),  # no announcement known: nothing to say
        ("rumored", utc(2000, 1, 1), False),
    ],
)
def test_too_early_for_announcement(announced, captured, too_early):
    """A capture under a month after the announcement period starts is rejected unread."""
    assert rules.too_early_for_announcement(announced, captured) is too_early


def test_capture_problem_none_when_a_month_has_passed():
    """Released 7 Feb 2025 (counted to the end of the day, 8 Feb): 8 Mar is fine."""
    assert rules.capture_problem(spec_page(), utc(2025, 3, 8)) is None
    assert rules.capture_problem(spec_page(), utc(2026, 1, 1)) is None


def test_capture_problem_too_soon_after_release():
    """A capture one second short of a month after the release is rejected."""
    problem = rules.capture_problem(spec_page(), utc(2025, 3, 7, hms=(23, 59, 59)))
    assert problem == "wayback capture 2025-03-07T23:59:59Z is < 1 month after release"


def test_capture_problem_not_a_spec_page():
    """A capture that is not a spec page (a redirect page, a block) is rejected."""
    problem = rules.capture_problem("<html>moved</html>", utc(2026, 1, 1))
    assert problem == "wayback served capture 2026-01-01T00:00:00Z, not a spec page"


def test_capture_problem_without_release_date():
    """A spec page with no release date (not released yet) cannot be used."""
    problem = rules.capture_problem(spec_page(status="Coming soon"), utc(2026, 1, 1))
    assert problem == "wayback capture 2026-01-01T00:00:00Z gives no release date"
