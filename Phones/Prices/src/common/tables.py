"""Cells of the CSV tables the matching stages write beside their JSON Lines."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable


def cell(text: str) -> str:
    """A text cell a spreadsheet will not take for a formula ('=', '+', '-', '@' open one)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _size_cell(gb: float) -> str:
    """256 -> '256 GB', 0.5 -> '512 MB', 0.00390625 -> '4 MB'."""
    return f"{gb:g} GB" if gb >= 1 else f"{gb * 1024:g} MB"


def memory_cell(memory: dict | None) -> str:
    """'8/256 GB' (RAM / storage), '512 MB/4 GB' when a size is under 1 GB, '4 MB' (storage
    alone)."""
    if not memory:
        return ""
    storage = memory["storage_gb"]
    if "ram_gb" not in memory:
        return _size_cell(storage)
    ram = memory["ram_gb"]
    if ram >= 1 and storage >= 1:
        return f"{ram:g}/{storage:g} GB"
    return f"{_size_cell(ram)}/{_size_cell(storage)}"


def as_csv(columns: list[str], rows: Iterable[dict]) -> str:
    """The rows as CSV text with a header; a row's missing columns are empty."""
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()
