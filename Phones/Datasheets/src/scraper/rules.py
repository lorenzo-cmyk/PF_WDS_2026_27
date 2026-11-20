"""
The rule that decides whether a Wayback Machine capture of a spec page may be used, and
the date arithmetic behind it. Pure functions: no network, no files.

A capture is used if it is a real spec page taken at least SETTLE_MONTHS after the
phone's release (about the time it takes for the datasheet's errors to be found and
fixed). The release date is the "Released ..." text in the captured page's Status, counted
from the end of the day, month, quarter or year it gives. A capture with no release date
(coming soon, cancelled, ...) is not used.
"""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta, timezone

from .checks import is_phone_page
from .config import SETTLE_MONTHS
from .util import iso

MONTHS = {m: i for i, m in enumerate(calendar.month_abbr) if m}  # "Jan": 1 (C locale)
MONTH_NAMES = {m: i for i, m in enumerate(calendar.month_name) if m}  # "January": 1
SETTLE = f"{SETTLE_MONTHS} month{'s' if SETTLE_MONTHS != 1 else ''}"  # for messages
RELEASED_RE = re.compile(
    r"Released (\d{4})(?:, (?:(Q[1-4])|([A-Z][a-z]+)(?: (\d{1,2}))?))?"
)  # "Released 2025, February 07" / "2025, February" / "2024, Q2" / "2023"


def add_months(dt: datetime, months: int) -> datetime:
    """Return `dt` plus whole months.

    A day the target month lacks becomes the first of the next month (Aug 31 + 6 months
    -> Mar 1), so the result is never early."""
    year, month = divmod(dt.month - 1 + months, 12)
    year += dt.year
    if dt.day > calendar.monthrange(year, month + 1)[1]:
        # only a month under 31 days can lack the day, so the next month is in the same year
        return dt.replace(year=year, month=month + 2, day=1)
    return dt.replace(year=year, month=month + 1)


def period_bounds(year: int, month: int | None, quarter: int | None) -> tuple[datetime, datetime]:
    """Return (start, end) of a month, a quarter or a year; end is the first moment after it."""
    first = month or (3 * quarter - 2 if quarter else 1)
    span = 1 if month else 3 if quarter else 12
    start = datetime(year, first, 1, tzinfo=timezone.utc)
    return start, add_months(start, span)


def announced_start(announced: str) -> datetime | None:
    """Return the start of the announcement period of a phones.tsv value.

    `announced` is '2023 Mar', '2023 Q2', '2023' or ''; the result is None without a year."""
    parts = (announced or "").split()
    if not parts or not parts[0].isdigit():
        return None
    period = parts[1] if len(parts) > 1 else ""
    quarter = re.fullmatch(r"Q([1-4])|([1-4])Q", period)
    q = int(quarter.group(1) or quarter.group(2)) if quarter else None
    return period_bounds(int(parts[0]), MONTHS.get(period), q)[0]


def released(html: str) -> tuple[datetime, str] | None:
    """Return (end of the release day / month / quarter / year, 'Released ...').

    Read from the page's Status field; None if it gives no usable release date ('Coming
    soon. Exp. release ...', or an impossible date such as February 30)."""
    status = re.search(r'data-spec="status"[^>]*>(.*?)</td>', html, re.S)
    m = RELEASED_RE.search(status.group(1)) if status else None
    if not m:
        return None
    year, quarter, month_name, day = m.groups()
    month = MONTH_NAMES.get(month_name or "")
    if month_name and not month:  # 'Released 2025, Soon': not a date, not the whole year
        return None
    if month and day:
        try:
            end = datetime(int(year), month, int(day), tzinfo=timezone.utc) + timedelta(days=1)
        except ValueError:  # "February 30": no usable release date
            return None
    else:
        end = period_bounds(int(year), month, int(quarter[1]) if quarter else None)[1]
    return end, m.group(0)


def too_early_for_announcement(announced: str, captured: datetime) -> bool:
    """Tell whether a capture is certainly too early, from the announcement alone.

    The release follows the announcement, so a capture taken less than SETTLE_MONTHS after
    the start of the announcement period cannot pass the rule: it is rejected without
    being downloaded."""
    start = announced_start(announced)
    return start is not None and captured < add_months(start, SETTLE_MONTHS)


def capture_problem(html: str, captured: datetime) -> str | None:
    """Return why a downloaded capture taken at `captured` can't be used, or None if it can."""
    if not is_phone_page(html):
        return f"wayback served capture {iso(captured)}, not a spec page"
    release = released(html)
    if release is None:
        return f"wayback capture {iso(captured)} gives no release date"
    if captured < add_months(release[0], SETTLE_MONTHS):
        return f"wayback capture {iso(captured)} is < {SETTLE} after release"
    return None
