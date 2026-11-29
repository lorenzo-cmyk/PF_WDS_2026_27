"""Cells of the CSV tables the matching stage writes beside its JSON Lines."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable


def cell(text: str) -> str:
    """A text cell a spreadsheet will not take for a formula ('=', '+', '-', '@' open one)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def as_csv(columns: list[str], rows: Iterable[dict]) -> str:
    """The rows as CSV text with a header; a row's missing columns are empty."""
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()
