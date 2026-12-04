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


class Lines:
    """Where the lines of one review go: its fields, `other` (lines no field could take, as
    written), and the problems found. A line whose field is already taken is never written over
    it: it is kept in `other` and reported."""

    def __init__(self, review: dict, problems: list[str]) -> None:
        """Start with the review being filled and the list the problems go to."""
        self.review = review
        self.other: list[str] = []
        self.problems = problems

    def put(self, fields: dict, text: str) -> None:
        """Set the fields, unless one is already set: then the line goes to `other`."""
        taken = sorted(k for k in fields if k in self.review)
        if taken:
            self.collision(taken, text)
        else:
            self.review.update(fields)

    def collision(self, taken: list[str], text: str) -> None:
        """Keep a line whose fields are taken, and say so."""
        self.other.append(text)
        self.problems.append(
            f"review {self.review.get('title', '?')!r}: a second {'/'.join(taken)} line "
            f"kept in `other`: {text[:60]!r}"
        )


def place_meta(lines: Lines, found: re.Match, text: str) -> None:
    """'Single Review, online available, Short, Date: 06/25/2026'."""
    fields = {k: v for k, v in found.groupdict().items() if v and k != "date"}
    if iso := iso_date(found.group("date")):
        fields["date"] = iso
    lines.put(fields, text)


def place_line(lines: Lines, texts: list[str], index: int, nodes: list) -> None:
    """One line of a review: a field, or the excerpt."""
    review, other = lines.review, lines.other
    text = line_text_peek(nodes)
    if index == 0:
        place_title(review, nodes, other)
    elif text.startswith("Source:"):
        place_source(lines, nodes)
    elif found := META_RE.match(text):
        place_meta(lines, found, text)
        line_text(nodes)
    elif found := TOTAL_RE.match(text):
        lines.put(
            {
                "ratings": {
                    name.strip().lower().replace(" score", ""): number(value)
                    for name, value in RATING_RE.findall(found.group("items"))
                }
            },
            text,
        )
        line_text(nodes)
    elif len(nodes) == 1 and isinstance(nodes[0], Node) and nodes[0].tag == "i":
        verdict = "\n".join(clean(part) for part in a_text(nodes[0]).split("\n") if clean(part))
        lines.put({"verdict": verdict}, verdict)
        mark(nodes[0])
    else:
        texts.append(line_text(nodes))


def parse_review(element: Node, section: str, problems: list[str] | None = None) -> dict:
    """One review: every line is placed in a field or kept in `other`; `problems` (if given)
    gets what could not be placed without writing over a field."""
    review: dict = {"section": section}
    lines = Lines(review, [] if problems is None else problems)
    other = lines.other
    rating = element.find("span", "rating")
    if rating is not None and (found := first(NUM, words(rating))):
        review["rating_percent"] = number(found.group(1))
        if not re.fullmatch(r"\d+(?:\.\d+)?\s*%", words(rating)):
            other.append(words(rating))  # more than a percentage: the rest is kept as written
    video = element.find("iframe")
    if video is not None and video.attrs.get("src"):
        review["video"] = video.attrs["src"]
    texts: list[str] = []
    for index, nodes in enumerate(split_lines(element)):
        nodes = [n for n in nodes if n is not rating]
        if any(not isinstance(n, Text) or n.text.strip() for n in nodes):
            place_line(lines, texts, index, nodes)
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


def place_source_node(lines: Lines, node: Node) -> None:
    """One element of the 'Source:' line: a field, or `other` when the field is taken."""
    review = lines.review
    href = node.attrs.get("href", "")
    text = words(node)
    if node.tag == "a" and clean(a_text(node)).endswith("→EN"):
        fields = {"translate_url": href} if href else {}
        if language := text.split("→", maxsplit=1)[0]:
            fields["translate_from"] = language
        lines.put(fields, text)
    elif node.tag == "a" and "web.archive.org" in href:
        lines.put({"archive_url": href}, text)
        take(node)
    elif node.tag == "a" and "source" not in review:
        review["source"] = text
        if href:
            review["url"] = href
    elif node.tag == "img":
        fields = {}
        if icon := first(r"lang_s_(\d+)\.", node.attrs.get("src", "")):
            fields["language_icon"] = int(icon.group(1))
        if alt := clean(node.attrs.get("alt", "")):
            fields["language"] = alt
        lines.put(fields, f"<img {node.attrs.get('src', '')}>")
    elif node.tag == "i":
        lines.put({"source_detail": text}, text)
    else:
        lines.other.append(text)


def place_source(lines: Lines, nodes: list[Node | Text]) -> None:
    """'Source: <a>name</a> <img flag> <a>DA→EN</a>'."""
    for node in nodes:
        if isinstance(node, Text):
            node.placed = True
            if clean(node.text) not in ("", "Source:", "-"):
                lines.other.append(clean(node.text))
        else:
            place_source_node(lines, node)


def parse_reviews(
    content: Node, order: dict[int, int], problems: list[str] | None = None
) -> list[dict]:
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
        reviews.append(parse_review(element, section, problems))
    return reviews
