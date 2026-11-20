"""
Shared helpers of the field parsers: splitting that respects parentheses, items, scopes,
dates, sizes.
"""

from __future__ import annotations

import calendar
import re

from .text import num, split_top

BASE = "https://www.gsmarena.com/"


NUM = r"\d+(?:\.\d+)?"


MONTHS = {
    m: i
    for i, m in enumerate(
        "January February March April May June July August September October November "
        "December".split(),
        1,
    )
}


def n(s: str) -> int | float:
    """'1,000' / '6.70' -> number."""
    return num(s.replace(",", ""))


def split_outside(s: str, pattern: str) -> list[str]:
    """Split `s` on every match of the regex `pattern` that is outside parentheses:
    'A (x/y) / B' on r'\\s*/\\s*' -> ['A (x/y)', 'B']. An unclosed parenthesis is ignored."""
    rx = re.compile(pattern)
    out, depth, start, i = [], 0, 0, 0
    while i < len(s):
        ch = s[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0 and (m := rx.match(s, i)) and m.end() > i:
            out.append(s[start:i])
            start = i = m.end()
            continue
        i += 1
    return out + [s[start:]]


def items_of(s: str, seps=", ") -> list[str]:
    """Top-level comma items (parentheses kept together); a separator left at an end
    ('PDAF,' before a line break, 'Black, ') is dropped, and so are empty items. A custom
    `seps` (a regex) is read as a comma too, but only outside parentheses."""
    if seps != ", ":
        s = ", ".join(split_outside(s, seps))
    return [i.strip(" ,") for i in split_top(s) if i.strip(" ,")]


def item(s: str) -> dict:
    """'Fingerprint (under display, optical)' -> {name, detail}; several trailing
    parentheses are joined: 'Glass front (Gorilla Glass 2) (folded)' -> '...2; folded'."""
    groups, rest = [], s.rstrip()
    while rest.endswith(")"):
        depth = 0
        for i in range(len(rest) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(rest[i], 0)
            if depth == 0:
                break
        if depth:
            break
        groups.insert(0, rest[i + 1 : -1])
        rest = rest[:i].rstrip()
    if groups and rest:
        return {"name": rest, "detail": "; ".join(groups)}
    return {"name": s}


def _aperture_range(left: str, right: str) -> bool:
    """'... f/1.6' | '2.4, ...': the ' - ' of an aperture range, not of a scope."""
    return bool(re.search(r"f/?\d[\d.]*$", left) and re.match(r"(?:f/)?\d[\d.]*\s*(?:,|$)", right))


def scoped(s: str) -> tuple[str, str | None]:
    """'... - International' -> ('...', 'International'): the last ' - ' outside
    parentheses ('PDAF (10cm - ∞)' is not scoped, nor is a numeric range, 'f/1.6 - 2.4')."""
    depth, cut = 0, None
    for i, ch in enumerate(s):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if (
            depth == 0
            and s.startswith(" - ", i)
            and i > 0
            and i + 3 < len(s)
            and not _aperture_range(s[:i], s[i + 3 :])
        ):
            cut = i
    return (s[:cut].strip(), s[cut + 3 :].strip()) if cut is not None else (s, None)


def date(s: str) -> tuple[dict | None, str]:
    """Leading '2025, February 19' / '2025, Q1' / '2025' -> (date, rest)."""
    m = re.match(r"(\d{4})(?!\d)(?:,\s*(?:Q([1-4])|([A-Z][a-z]+)(?:\s+(\d{1,2}))?))?", s)
    if not m or (m.group(3) and m.group(3) not in MONTHS):
        return None, s
    if (
        m.group(4)
        and not 1 <= int(m.group(4)) <= calendar.monthrange(int(m.group(1)), MONTHS[m.group(3)])[1]
    ):  # 'February 30': not a date
        return None, s
    d = {"year": int(m.group(1))}
    if m.group(2):
        d["quarter"] = int(m.group(2))
    if m.group(3):
        d["month"] = MONTHS[m.group(3)]
    if m.group(4):
        d["day"] = int(m.group(4))
    return d, s[m.end() :].strip(" .")


def presence(word: str) -> bool | None:
    """Yes / No; None for anything else."""
    return {"yes": True, "no": False}.get(word.strip().lower())


def split_or(s: str) -> list[str]:
    """'A (x) or B (y, z)' -> ['A (x)', 'B (y, z)']: ' or ' outside parentheses."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(s):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0 and s.startswith(" or ", i):
            out.append(s[start:i])
            start = i + 4
    return out + [s[start:]]


def size(s: str) -> dict | None:
    """'256GB' -> {amount, unit}."""
    m = re.fullmatch(rf"({NUM}) ?(KB|MB|GB|TB)", s)
    return {"amount": n(m.group(1)), "unit": m.group(2)} if m else None


PAGE_PATH = re.compile(r"[^\s/]+\.php[0-9]?(\?[^\s]*)?(#\S*)?")  # as PagePath in the models


def page_path(href: str) -> str | None:
    """Return a link to a gsmarena page as the path the models want ('x-review-1.php').

    'https://www.gsmarena.com/x.php', the http and protocol-relative forms and '/x.php' are
    accepted; a link to another site, to a subdirectory or to something that is not a .php
    page gives None."""
    h = href.strip()
    for prefix in (BASE, BASE.replace("https:", "http:"), "//www.gsmarena.com/", "/"):
        if h.startswith(prefix):
            h = h[len(prefix) :]
            break
    return h if PAGE_PATH.fullmatch(h) else None
