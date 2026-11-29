"""
Helpers shared by the page parser's modules: numbers and dates as the page writes them, and the
text of a node taken as placed (so a parser can report the text it never used).
"""

from __future__ import annotations

import html
import re
from datetime import datetime

from .htmltree import Node, Text, clean

PAGE_ID_RE = re.compile(r"\.(\d+)\.0\.html$")


BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "li"}
DATE_RE = re.compile(r"\b\d\d/\d\d/\d{4}\b")


NUM = r"(\d+(?:\.\d+)?)"


def number(value: str) -> int | float:
    """A number as written: '256' stays 256, '6.7' stays 6.7."""
    return float(value) if "." in value else int(value)


def iso_date(us_date: str) -> str | None:
    """'03/06/2026' (month first, as the page writes it) -> '2026-03-06'."""
    try:
        return datetime.strptime(us_date, "%m/%d/%Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def mark(node: Node) -> None:
    """Take every text of the subtree as placed."""
    for text in node.texts():
        text.placed = True


def words(node: Node, sep: str = "") -> str:
    """The cleaned text of a node, taking it as placed."""
    parts = []
    for text in node.texts():
        text.placed = True
        parts.append(text.text)
    return clean(sep.join(parts)) if sep else clean("".join(parts))


def words_except(node: Node, *skipped: Node | None) -> str:
    """The cleaned text of a node without the text of the `skipped` nodes (None is ignored),
    taking all of it as placed; the skipped ones are left for the caller."""
    inside = {id(t) for other in skipped if other is not None for t in other.texts()}
    parts = []
    for text in node.texts():
        if id(text) not in inside:
            text.placed = True
            parts.append(text.text)
    return clean("".join(parts))


def take(node: Node | Text) -> None:
    """Take a node (text or element) as placed."""
    if isinstance(node, Text):
        node.placed = True
    else:
        mark(node)


def a_text(anchor: Node) -> str:
    """The text of an anchor."""
    return "".join(t.text for t in anchor.texts())


def link_of(anchor: Node) -> dict:
    """{'text', 'url'} of an `a` element."""
    return {"text": words(anchor), "url": anchor.attrs.get("href", "")}


def page_id(url: str) -> int | None:
    """The id in the address of a page, if it is one."""
    found = PAGE_ID_RE.search(url)
    return int(found.group(1)) if found else None


def first(pattern: str, text: str, flags: int = 0) -> re.Match | None:
    """re.search."""
    return re.search(pattern, text, flags)


def squash(text: str) -> str:
    """Every kind of space removed: what the check compares."""
    return re.sub(r"\s+", "", html.unescape(text).replace("\xa0", " "))


def nearest_block(node: Node) -> Node:
    """The closest paragraph-like ancestor."""
    for parent in node.ancestors():
        if parent.tag in BLOCK_TAGS:
            return parent
    return node.parent or node


def where(node: Node) -> str:
    """A short path of an element, for reports."""
    parts = []
    for item in [node, *list(node.ancestors())[:2]]:
        name = item.tag + "".join("." + c for c in sorted(item.classes())[:1])
        parts.append(name)
    return " < ".join(parts)
