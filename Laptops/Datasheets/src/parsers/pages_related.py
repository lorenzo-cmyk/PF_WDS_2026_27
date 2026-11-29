"""
What a page links to: the device's article list and series ('More articles related to this
device'), 'Related Articles', and the devices it suggests ('Devices with the same GPU').
"""

from __future__ import annotations

from .htmltree import Node, Text, clean
from .pagetools import a_text, first, iso_date, link_of, mark, page_id, words, words_except


def series_of(block: Node) -> dict:
    """The device named at the top of the block and its series (a link, or a name in
    parentheses)."""
    out: dict = {}
    anchors = [c for c in block.children if isinstance(c, Node) and c.tag == "a"]
    if anchors:
        out["device_name"] = words(anchors[0])
        if len(anchors) > 1:
            out["series_name"] = words(anchors[1])
            if "href" in anchors[1].attrs:
                out["series"] = link_of(anchors[1])
        else:
            tail = clean("".join(t.text for t in block.children if isinstance(t, Text)))
            if found := first(r"^\((.*)\)$", tail):
                out["series_name"] = found.group(1)
        for child in block.children:
            if isinstance(child, Text):
                child.placed = True
    return out


def with_url(entry: dict, anchor: Node | None) -> dict:
    """`entry` with the address of the anchor, when there is an anchor that has one."""
    if anchor is not None and anchor.attrs.get("href"):
        entry["url"] = anchor.attrs["href"]
    return entry


def article_lines(block: Node) -> tuple[list[dict], bool]:
    """The article lines (type, title, address) and whether the list ends with '...'. A line
    without a link keeps its text as the title and has no address."""
    more = False
    for item in block.find_all("div", "linkedart_type"):
        if item.parent.has_class("linkedart_list") and clean(a_text(item)) == "...":
            more = True
            mark(item)
    articles = []
    for line in block.find_all("div", "linkedart_line"):
        anchor = line.find("a")
        kind = line.find("div", "linkedart_type")
        title = words(anchor) if anchor is not None else words_except(line, kind)
        articles.append(
            with_url({"type": words(kind) if kind is not None else "", "title": title}, anchor)
        )
        mark(line)
    for between in block.find_all("div", "linkedart_linebetween"):
        mark(between)
    return articles, more


def related_entries(block: Node) -> list[dict]:
    """The lines of 'Related Articles'. A line without a link keeps its text as the title."""
    entries = []
    for item in block.find_all("li", "related_li"):
        anchor = item.find("a")
        spans = [
            (key, item.find("span", cls))
            for key, cls in (
                ("page_type", "related_pagetype"),
                ("language", "related_language"),
                ("date", "related_date"),
            )
        ]
        title = words(anchor) if anchor is not None else words_except(item, *[n for _, n in spans])
        entry = with_url({"title": title}, anchor)
        for key, node in spans:
            if node is None or not words(node):
                continue
            if key != "date":
                entry[key] = words(node)
            elif iso := iso_date(words(node)):
                entry["date"] = iso
        entries.append(entry)
        mark(item)
    return entries


def similar_devices(content: Node) -> list[dict]:
    """The suggested devices, each with the sentence above its list (when it has one). A device
    without a link keeps its text as the name."""
    similar = []
    holders = {id(i.parent): i.parent for i in content.find_all("div", "errelated_item")}
    for holder in holders.values():
        group = ""
        for child in holder.children:
            if isinstance(child, Node) and child.tag == "p":
                group = words(child)
            elif isinstance(child, Node) and child.has_class("errelated_item"):
                anchor = child.find("a")
                specs = child.find("span", "errelated_specs")
                name = words(anchor) if anchor is not None else words_except(child, specs)
                item = with_url({"name": name}, anchor)
                if group:
                    item = {"group": group, **item}
                if "url" in item and page_id(item["url"]):
                    item["id"] = page_id(item["url"])
                if specs:
                    item["specs"] = words(specs)
                mark(child)
                similar.append(item)
    return similar


def parse_related(content: Node) -> dict:
    """The device's article list, the related articles and the suggested devices."""
    related: dict = {}
    block = content.find("div", "tx-nbc2fe-relatedarticles")
    if block is not None:
        related.update(series_of(block))
        articles, more = article_lines(block)
        for key, value in (
            ("articles", articles),
            ("articles_more", more),
            ("related_articles", related_entries(block)),
        ):
            if value:
                related[key] = value
    if similar := similar_devices(content):
        related["similar_devices"] = similar
    return related
