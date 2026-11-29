"""
A small, forgiving HTML tree (standard library only) for the page parser.

Notebookcheck's markup is not well formed (a `<p>` inside a `<p>`, unclosed tags), so this builds
the tree itself on top of `html.parser`: void elements have no children, an end tag closes the
nearest open element of that name (and whatever is open inside it), a stray end tag is ignored.
The text of `<script>` and `<style>` is kept apart (`Node.raw`), never as text nodes.

Text nodes can be marked as placed, so a parser can report which text of the page it never used.
"""

from __future__ import annotations

import html
from html.parser import HTMLParser
from typing import Iterator

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
RAW = {"script", "style"}


class Text:
    """A text node (entities decoded); `placed` is set once a parser has used it."""

    __slots__ = ("text", "placed", "parent")

    def __init__(self, text: str, parent: "Node"):
        self.text = text
        self.placed = False
        self.parent = parent


class Node:
    """An element: tag, attributes, children (Node or Text) and, for script/style, the raw text."""

    __slots__ = ("tag", "attrs", "children", "parent", "raw")

    def __init__(self, tag: str, attrs: dict[str, str], parent: "Node | None" = None):
        self.tag = tag
        self.attrs = attrs
        self.children: list[Node | Text] = []
        self.parent = parent
        self.raw = ""

    def classes(self) -> set[str]:
        """The class names of the element."""
        return set(self.attrs.get("class", "").split())

    def has_class(self, name: str) -> bool:
        """True if the element has this class."""
        return name in self.classes()

    def elements(self) -> Iterator["Node"]:
        """The element children."""
        return (c for c in self.children if isinstance(c, Node))

    def descendants(self) -> Iterator["Node"]:
        """Every element below, in document order."""
        for child in self.elements():
            yield child
            yield from child.descendants()

    def texts(self) -> Iterator[Text]:
        """Every text node below, in document order."""
        for child in self.children:
            if isinstance(child, Text):
                yield child
            else:
                yield from child.texts()

    def find_all(self, tag: str | None = None, cls: str | None = None) -> list["Node"]:
        """Descendants with this tag and/or class."""
        return [
            n
            for n in self.descendants()
            if (tag is None or n.tag == tag) and (cls is None or n.has_class(cls))
        ]

    def find(self, tag: str | None = None, cls: str | None = None) -> "Node | None":
        """The first descendant with this tag and/or class."""
        found = self.find_all(tag, cls)
        return found[0] if found else None

    def ancestors(self) -> Iterator["Node"]:
        """The parents, nearest first."""
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)

    def handle_endtag(self, tag):
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.cur = node.parent

    def handle_data(self, data):
        if self.cur.tag in RAW:
            self.cur.raw += data
        elif data:
            self.cur.children.append(Text(data, self.cur))


def parse(source: str) -> Node:
    """The tree of a page."""
    builder = _Builder()
    builder.feed(source)
    builder.close()
    return builder.root


def clean(text: str) -> str:
    """Spaces (also no-break ones) collapsed to one, ends trimmed."""
    return " ".join(html.unescape(text).replace("\xa0", " ").split())
