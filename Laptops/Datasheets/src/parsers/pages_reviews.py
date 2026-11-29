"""
The reviews listed on a page: Notebookcheck's own, other sites' and the foreign ones. A review is a
few lines separated by <br> (title, source and flag, excerpt, kind/length/date, ratings); every
line is placed in a field or kept as written in `other`.
"""

from __future__ import annotations

import re

from .htmltree import Node, Text, clean
from .pagetools import NUM, a_text, first, iso_date, mark, number, take, words


def split_lines(element: Node) -> list[list[Node | Text]]:
    """The inline children of an element split at <br> (blocks such as the video are skipped)."""
    lines: list[list[Node | Text]] = [[]]
    for child in element.children:
        if isinstance(child, Node) and child.tag == "br":
            lines.append([])
        elif isinstance(child, Node) and child.tag == "div":
            continue
        else:
            lines[-1].append(child)
    return lines


def line_text(nodes: list[Node | Text]) -> str:
    """The text of the inline nodes of a line, taking them as placed."""
    parts = []
    for node in nodes:
        if isinstance(node, Text):
            node.placed = True
            parts.append(node.text)
        else:
            parts.extend(t.text for t in node.texts())
            mark(node)
    return clean("".join(parts))


META_RE = re.compile(
    r"^(?P<kind>[^,]*), (?P<availability>[^,]*), (?P<length>[^,]*), "
    r"Date: (?P<date>\d\d/\d\d/\d{4})$"
)
TOTAL_RE = re.compile(r"^Rating: (?P<items>(?:[\w ]+?: ?\d+(?:\.\d+)? ?%\s*)+)$")
RATING_RE = re.compile(r"([\w ]+?): ?(\d+(?:\.\d+)?) ?%")


def line_text_peek(nodes: list[Node | Text]) -> str:
    """The text of a line without taking it."""
    parts = []
    for node in nodes:
        if isinstance(node, Text):
            parts.append(node.text)
        else:
            parts.extend(t.text for t in node.texts())
    return clean("".join(parts))


def place_meta(review: dict, found: re.Match) -> None:
    """'Single Review, online available, Short, Date: 06/25/2026'."""
    review.update({k: v for k, v in found.groupdict().items() if v and k != "date"})
    if iso := iso_date(found.group("date")):
        review["date"] = iso


def place_line(review: dict, other: list[str], texts: list[str], index: int, nodes: list) -> None:
    """One line of a review: a field, or the excerpt."""
    text = line_text_peek(nodes)
    if index == 0:
        place_title(review, nodes, other)
    elif text.startswith("Source:"):
        place_source(review, nodes, other)
    elif found := META_RE.match(text):
        place_meta(review, found)
        line_text(nodes)
    elif found := TOTAL_RE.match(text):
        review["ratings"] = {
            name.strip().lower().replace(" score", ""): number(value)
            for name, value in RATING_RE.findall(found.group("items"))
        }
        line_text(nodes)
    elif len(nodes) == 1 and isinstance(nodes[0], Node) and nodes[0].tag == "i":
        review["verdict"] = "\n".join(
            clean(part) for part in a_text(nodes[0]).split("\n") if clean(part)
        )
        mark(nodes[0])
    else:
        texts.append(line_text(nodes))


def parse_review(element: Node, section: str) -> dict:
    """One review: every line is placed in a field or kept in `other`."""
    review: dict = {"section": section}
    other: list[str] = []
    rating = element.find("span", "rating")
    if rating is not None and (found := first(NUM, words(rating))):
        review["rating_percent"] = number(found.group(1))
    video = element.find("iframe")
    if video is not None and video.attrs.get("src"):
        review["video"] = video.attrs["src"]
    texts: list[str] = []
    for index, nodes in enumerate(split_lines(element)):
        nodes = [n for n in nodes if n is not rating]
        if any(not isinstance(n, Text) or n.text.strip() for n in nodes):
            place_line(review, other, texts, index, nodes)
        else:
            for node in nodes:
                take(node)
    if texts := [t for t in texts if t]:
        review["text"] = "\n".join(texts)
    if other:
        review["other"] = other
    return review


def place_title(review: dict, nodes: list[Node | Text], other: list[str]) -> None:
    """The first line: the title (a link for Notebookcheck's own reviews, bold for others)."""
    own = review["section"] == "own"
    for node in nodes:
        if isinstance(node, Text):
            node.placed = True
            if clean(node.text) not in ("", "|"):
                other.append(clean(node.text))
        elif node.tag == "a" and own and "title" not in review:
            review["title"] = words(node)
            if node.attrs.get("href"):
                review["url"] = node.attrs["href"]
        elif node.tag == "b" and own and "title" in review and "source" not in review:
            review["source"] = words(node)
        elif node.tag == "b" and not own and "title" not in review:
            review["title"] = words(node)
        else:
            other.append(words(node))


def place_translation(review: dict, node: Node) -> None:
    """The 'DA→EN' link (its address can be empty)."""
    if node.attrs.get("href"):
        review["translate_url"] = node.attrs["href"]
    if language := words(node).split("→", maxsplit=1)[0]:
        review["translate_from"] = language


def place_flag(review: dict, node: Node) -> None:
    """The language flag: its icon number and, when it has one, its name."""
    if icon := first(r"lang_s_(\d+)\.", node.attrs.get("src", "")):
        review["language_icon"] = int(icon.group(1))
    if alt := clean(node.attrs.get("alt", "")):
        review["language"] = alt


def place_source_node(review: dict, node: Node, other: list[str]) -> None:
    """One element of the 'Source:' line."""
    href = node.attrs.get("href", "")
    if node.tag == "a" and clean(a_text(node)).endswith("→EN"):
        place_translation(review, node)
    elif node.tag == "a" and "web.archive.org" in href:
        review["archive_url"] = href
        take(node)
    elif node.tag == "a" and "source" not in review:
        review["source"] = words(node)
        if href:
            review["url"] = href
    elif node.tag == "img":
        place_flag(review, node)
    elif node.tag == "i":
        review["source_detail"] = words(node)
    else:
        other.append(words(node))


def place_source(review: dict, nodes: list[Node | Text], other: list[str]) -> None:
    """'Source: <a>name</a> <img flag> <a>DA→EN</a>'."""
    for node in nodes:
        if isinstance(node, Text):
            node.placed = True
            if clean(node.text) not in ("", "Source:", "-"):
                other.append(clean(node.text))
        else:
            place_source_node(review, node, other)


def parse_reviews(content: Node, order: dict[int, int]) -> list[dict]:
    """The reviews of the page, Notebookcheck's own first, as listed."""
    foreign = [
        order[id(h)] for h in content.find_all("h3") if clean(a_text(h)) == "Foreign Reviews"
    ]
    reviews = []
    for element in content.find_all("div"):
        own = element.has_class("ersingle_erelement_own")
        if not own and not element.has_class("ersingle_erelement"):
            continue
        if own:
            section = "own"
        elif foreign and order[id(element)] > min(foreign):
            section = "foreign"
        else:
            section = "external"
        reviews.append(parse_review(element, section))
    return reviews
