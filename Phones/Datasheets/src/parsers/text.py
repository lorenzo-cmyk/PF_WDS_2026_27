"""Text and document helpers shared by the parsers."""

from __future__ import annotations


def num(s: str) -> int | float:
    """'6' -> 6, '6.7' -> 6.7."""
    return float(s) if "." in s else int(s)


def tidy(n: float) -> int | float:
    """An integral float as int (1024.0 -> 1024)."""
    return int(n) if n == int(n) else round(n, 6)


def squash(s: str) -> str:
    """Collapse runs of whitespace."""
    return " ".join(s.split())


def split_top(s: str) -> list[str]:
    """Split on ", " outside parentheses: 'Dual: 13 MP (f/2.0, 26mm) primary camera'
    stays one item. An unclosed parenthesis (gsmarena typos) falls back to a plain split."""
    out, depth, cur = [], 0, []
    for part in s.split(", "):
        cur.append(part)
        depth += part.count("(") - part.count(")")
        if depth <= 0:
            out.append(", ".join(cur))
            cur, depth = [], 0
    return out + cur


def prune(v, flags: frozenset[str] | set[str]):
    """Drop what the page does not give: null values, empty lists/objects, and flags
    that are false. A field is either absent or set, never null."""
    if isinstance(v, dict):
        v = {k: prune(x, flags) for k, x in v.items()}
        return {
            k: x
            for k, x in v.items()
            if x is not None and x not in ([], {}) and not (k in flags and x is False)
        }
    if isinstance(v, list):
        return [prune(x, flags) for x in v]
    return v
