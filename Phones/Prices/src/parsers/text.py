"""Text and document helpers shared by the parsers."""

from __future__ import annotations


def squash(s: str) -> str:
    """Collapse runs of whitespace (non-breaking spaces included) into single spaces."""
    return " ".join(s.split())


def it_number(s: str) -> int | float:
    """An Italian number: '3.692' -> 3692, '4,96' -> 4.96, '1.299,99' -> 1299.99."""
    s = s.replace(".", "").replace(",", ".")
    return float(s) if "." in s else int(s)


def it_format(n: int | float, decimals: int | None = None) -> str:
    """The inverse of it_number: 3692 -> '3.692', 4.96 -> '4,96'; `decimals` forces the digits."""
    text = f"{n:,.{decimals}f}" if decimals is not None else f"{n:,}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")
