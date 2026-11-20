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


def report_validation(errors: list[str], what: str) -> bool:
    """Print the validation errors of a run (the first twenty); True when there are any."""
    print(f"validation errors ({what}): {len(errors)}")
    for error in errors[:20]:
        print("  ", error)
    if errors:
        print("nothing written")
    return bool(errors)
