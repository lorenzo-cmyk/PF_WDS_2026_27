"""
The specifications block of a page: every label/value row as written (`label`, `text`, `links`,
`indicators`), the typed reading of the common rows, and `check_specs`, which writes the block
back from the document and compares it with the page's own markup.
"""

from __future__ import annotations

import re

from .htmltree import Node, Text, clean
from .pagetools import NUM, a_text, first, number, page_id, iso_date, squash, words


def element_text(value: Node) -> tuple[str, list[dict]]:
    """The text of a value (<br> as a newline, the indicator bars dropped) and its indicators."""
    lines: list[list[str]] = [[]]
    indicators = []

    def walk(node: Node) -> None:
        for child in node.children:
            if isinstance(child, Text):
                child.placed = True
                lines[-1].append(child.text)
            elif child.tag == "br":
                lines.append([])
            elif child.has_class("specs_indicator"):
                indicators.append(indicator_of(child))
            else:
                walk(child)

    walk(value)
    out = []
    for line in lines:
        text = re.sub(r"\s+,", ",", clean("".join(line)))
        out.append(text)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out), indicators


def indicator_of(indicator: Node) -> dict:
    """The fill and colour of a `specs_indicator`."""
    out: dict = {}
    for part in indicator.elements():
        style = part.attrs.get("style", "")
        height = re.search(r"height:\s*(\d+(?:\.\d+)?)%", style)
        if part.has_class("specs_indicator_color"):
            if height:
                out["fill_percent"] = number(height.group(1))
            color = re.search(r"background-color:\s*([^;]+)", style)
            if color:
                out["color"] = color.group(1).strip()
    return out


def spec_elements(block: Node) -> list[dict]:
    """Every label/value row of the block, as written."""
    rows = []
    for element in block.find_all("div", "specs_element"):
        label_node = element.find("div", "specs")
        label = words(label_node)
        value = Node("div", {})
        value.children = [child for child in element.children if child is not label_node]
        text, indicators = element_text(value)
        row: dict = {"label": label, "text": text}
        anchors = [a for a in value_descendants(value) if a.tag == "a" and "href" in a.attrs]
        if anchors:
            row["links"] = [{"text": clean(a_text(a)), "url": a.attrs["href"]} for a in anchors]
        if indicators:
            row["indicators"] = indicators
        rows.append(row)
    return rows


def value_descendants(value: Node):
    """The elements below a synthetic value node (its children keep their real parents)."""
    for child in value.children:
        if isinstance(child, Node):
            yield child
            yield from child.descendants()


def typed_cpu(row: dict) -> dict:
    """Processor: name, cores, clocks, power limits."""
    text = row["text"]
    out: dict = {}
    link = (row.get("links") or [None])[0]
    if link:
        out["name"] = link["text"]
        out["url"] = link["url"]
        if page_id(link["url"]):
            out["id"] = page_id(link["url"])
    else:
        name = re.split(r"\s+\d+c/\d+t|, ", text, maxsplit=1)[0].strip()
        if name:
            out["name"] = name
    if found := first(r"(\d+)c/(\d+)t", text):
        out["cores"], out["threads"] = int(found.group(1)), int(found.group(2))
    clocks = [float(g) for g in re.findall(NUM + r"\s*GHz", text)]
    if clocks:
        out["max_ghz"] = number(str(max(clocks)))
    if found := first(NUM + r"\s*W\s*PL1", text):
        out["pl1_w"] = number(found.group(1))
    if found := first(NUM + r"\s*W\s*PL2", text):
        out["pl2_w"] = number(found.group(1))
    return out


def typed_gpu(row: dict) -> dict:
    """Graphics adapter: name, memory, clocks, power."""
    text = row["text"]
    out: dict = {}
    link = (row.get("links") or [None])[0]
    if link:
        out["name"] = link["text"]
        out["url"] = link["url"]
        if page_id(link["url"]):
            out["id"] = page_id(link["url"])
    else:
        name = re.split(r"\s+-\s+\d|, ", text, maxsplit=1)[0].strip()
        if name:
            out["name"] = name
    for key, pattern in (
        ("vram_gb", NUM + r"\s*GB\s*VRAM"),
        ("core_mhz", r"Core:\s*" + NUM + r"\s*MHz"),
        ("memory_mhz", r"RAM:\s*" + NUM + r"\s*MHz"),
        ("tdp_w", NUM + r"\s*W\s*TDP"),
    ):
        if found := first(pattern, text):
            out[key] = number(found.group(1))
    return out


def typed_ram(row: dict) -> dict:
    """Memory: size, type, speed."""
    text = row["text"]
    out: dict = {}
    if found := first(r"^" + NUM + r"\s*GB", text):
        out["size_gb"] = number(found.group(1))
    if found := first(r"\b((?:LP)?DDR\d\w*?)(?:-\d+)?\b", text, re.I):
        out["type"] = found.group(1)
    if found := first(r"DDR\d\w*-(\d{3,5})|(\d{3,5})\s*MT/s", text, re.I):
        out["speed_mts"] = int(found.group(1) or found.group(2))
    if first(r"onboard|soldered", text, re.I):
        out["soldered"] = True
    return out


def typed_storage(row: dict) -> list[dict]:
    """Storage: one drive per line, with its size and free space."""
    drives = []
    for line in row["text"].split("\n"):
        drive: dict = {"text": line}
        size = first(NUM + r"\s*GB(?!\s*free)", line)
        if size:
            drive["size_gb"] = number(size.group(1))
        elif found := first(NUM + r"\s*TB", line):
            drive["size_gb"] = number(str(float(found.group(1)) * 1000).removesuffix(".0"))
        if found := first(NUM + r"\s*GB\s*free", line):
            drive["free_gb"] = number(found.group(1))
        drives.append(drive)
    return [d for d in drives if d["text"]]


def typed_display(row: dict) -> dict:
    """Display: size, resolution, panel, refresh rate."""
    text = row["text"]
    out: dict = {}
    if found := first(r"^" + NUM + r"\s*inch(?:\s+(\d+:\d+))?", text):
        out["diagonal_inches"] = number(found.group(1))
        if found.group(2):
            out["aspect_ratio"] = found.group(2)
    if found := first(r"(\d+)\s*x\s*(\d+)\s*pixel", text):
        out["width_px"], out["height_px"] = int(found.group(1)), int(found.group(2))
    if found := first(r"(\d+)\s*PPI", text):
        out["ppi"] = int(found.group(1))
    for part in text.split(", "):
        if re.match(r"(?:IPS|OLED|AMOLED|TN|VA|WVA|PLS|Mini[ -]?LED|QLED|LED)\b", part, re.I):
            out["panel"] = part
            break
    if found := first(r"glossy:\s*(yes|no)", text, re.I):
        out["glossy"] = found.group(1).lower() == "yes"
    if found := first(NUM + r"\s*Hz", text):
        out["refresh_hz"] = number(found.group(1))
    return out


def typed_battery(row: dict) -> dict:
    """Battery: capacity, chemistry, cells."""
    text = row["text"]
    out: dict = {}
    if found := first(NUM + r"\s*Wh", text):
        out["wh"] = number(found.group(1))
    if found := first(r"Lithium[ -]\w+", text, re.I):
        out["chemistry"] = found.group(0)
    if found := first(r"(\d+)-cell", text):
        out["cells"] = int(found.group(1))
    return out


def typed_weight(row: dict) -> dict:
    """Weight: kilograms (or grams) and the power supply's grams."""
    out: dict = {}
    if found := first(r"^" + NUM + r"\s*kg", row["text"]):
        out["weight_kg"] = number(found.group(1))
    elif found := first(r"^(\d+)\s*g\b", row["text"]):
        out["weight_kg"] = number(f"{int(found.group(1)) / 1000:g}")
    if found := first(r"Power Supply:\s*" + NUM + r"\s*g\b", row["text"]):
        out["power_supply_g"] = number(found.group(1))
    return out


def typed_size(row: dict) -> dict:
    """Size: height x width x depth in millimetres."""
    found = first(r"\(in mm\):\s*" + NUM + r" x " + NUM + r" x " + NUM, row["text"])
    if not found:
        return {}
    names = ("height_mm", "width_mm", "depth_mm")
    return {"dimensions": dict(zip(names, map(number, found.groups())))}


def typed_price(row: dict) -> dict:
    """Price: an amount and the currency as written."""
    found = first(r"^([\d.,]+)\s*([A-Za-z$€£]+)$", row["text"])
    amount = found.group(1).replace(",", "") if found else ""
    if found and re.fullmatch(r"\d+(?:\.\d+)?", amount):
        return {"price": {"amount": number(amount), "currency": found.group(2)}}
    return {}


def typed_amazon(row: dict) -> dict:
    """Amazon: the price shown and the affiliate link."""
    out = {"amazon_price": row["text"]}
    if row.get("links"):
        out["amazon_url"] = row["links"][0]["url"]
    return out


def typed_networking(row: dict) -> dict:
    """Networking: the Bluetooth version."""
    found = first(r"Bluetooth\s+(\d+(?:\.\d+)?)", row["text"])
    return {"bluetooth": found.group(1)} if found else {}


# row label -> reader giving {field: value}
READERS = {
    "Processor": lambda row: {"cpu": typed_cpu(row)},
    "Graphics adapter": lambda row: {"gpu": typed_gpu(row)},
    "Memory": lambda row: {"ram": typed_ram(row)},
    "Storage": lambda row: {"storage": typed_storage(row)},
    "Display": lambda row: {"display": typed_display(row)},
    "Battery": lambda row: {"battery": typed_battery(row)},
    "Weight": typed_weight,
    "Size": typed_size,
    "Operating System": lambda row: {"os": row["text"]},
    "Price": typed_price,
    "Amazon": typed_amazon,
    "Released": lambda row: {"released": iso_date(row["text"])},
    "Networking": typed_networking,
}


def typed_specs(rows: list[dict]) -> dict:
    """The typed reading of the common rows (only what the text lets us read; the first row of
    a label is the one read)."""
    out: dict = {}
    for label in dict.fromkeys(row["label"] for row in rows):
        if label in READERS:
            row = next(r for r in rows if r["label"] == label)
            out.update({key: value for key, value in READERS[label](row).items() if value})
    return out


def parse_specs(block: Node) -> dict:
    """The specifications block: header, rows as written, typed reading."""
    header_node = block.find("div", "specs_header")
    header = words(header_node)
    specs: dict = {"header": header}
    anchor = header_node.find("a")
    if anchor is not None and "href" in anchor.attrs:
        series: dict = {"name": clean(a_text(anchor)), "url": anchor.attrs["href"]}
        if page_id(anchor.attrs["href"]):
            series["id"] = page_id(anchor.attrs["href"])
        specs["series"] = series
    specs["elements"] = spec_elements(block)
    specs.update(typed_specs(specs["elements"]))
    return specs


def rebuild(specs: dict) -> str:
    """The text of the specifications block, written back from the document."""
    parts = [specs["header"]]
    for row in specs["elements"]:
        parts.append(row["label"])
        parts.append(row["text"])
    return "\n".join(parts)


def block_text(source: str) -> tuple[str, list[str], int]:
    """The specifications block read straight from the markup, not through the tree:
    its text, the addresses of its links and the number of indicator bars."""
    start = source.find('<div class="specs_whole')
    end = source.find('<p style="font-size:1px', start)
    raw = source[start:end]
    links = [m[1] for m in re.findall(r"<a\s[^>]*href=([\"'])(.*?)\1", raw)]
    bars = len(re.findall(r'class="specs_indicator"', raw))
    raw = re.sub(r'<div class="specs_indicator">.*?</div></div>', "", raw, flags=re.S)
    return squash(re.sub(r"<[^>]+>", " ", raw)), links, bars


def check_specs(specs: dict, source: str) -> list[str]:
    """Problems found comparing the document's block with the page's own."""
    text, links, bars = block_text(source)
    problems = []
    if squash(rebuild(specs)) != text:
        problems.append("the specifications do not rebuild from the document")
    linked = [specs["series"]["url"]] if "series" in specs else []
    linked += [link["url"] for r in specs["elements"] for link in r.get("links", [])]
    if [u.replace("&amp;", "&") for u in links] != linked:
        problems.append("the links in the specifications differ")
    if sum(len(r.get("indicators", [])) for r in specs["elements"]) != bars:
        problems.append("the number of indicator bars in the specifications differs")
    return problems
