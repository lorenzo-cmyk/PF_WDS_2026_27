"""
The description under a product's title ("Notebook AI, 16 Pollici, WUXGA, Formato immagine 16:10,
Processore AMD Ryzen AI 7 350, RAM 32 GB, Dimensione SSD 1.000 GB, Windows 11 Home, 2,1 kg")
parsed into typed fields, and rebuilt from them.

The items are comma-separated, in a fixed order, and any of them can be missing: a notebook
idealo knows little about has "Notebook gaming, 16 Pollici, Formato immagine 16:10, 2,2 kg" and
nothing else. The first item is the category. Most of the others carry a label ("RAM", "Scheda
video", "Autonomia della batteria"); two do not, and are told apart by what they look like: the
display resolution ("Full HD", "WUXGA", "Retina") and the operating system ("Windows 11 Home",
"macOS Tahoe", "senza"). `rebuild` is the check of the parse: if the text it produces differs from
the page's, something was lost, misread or in another order than the one known.
"""

from __future__ import annotations

import re

from .text import it_format, it_number

NUMBER = r"\d+(?:[.,]\d+)*"
SIZE_UNITS = "MB|GB|TB"
RESOLUTION_RE = re.compile(
    r"^(?:(?:Full |Quad |Ultra )?HD(?: Ready)?\+?|F?HD\+?|UHD\+?|qHD|W?QHD\+?|Retina"
    r"|\d(?:[.,]\d)?K\+?(?:\dK)?|W?[HQSUX]*(?:XGA|VGA)\+?)$"
)
OS_RE = re.compile(
    r"^(?:Windows|macOS|Mac OS X|Chrome ?OS|Free ?DOS|Linux|Ubuntu|Googlebook OS|Android|iPadOS"
    r"|senza)\b"
)
INCHES_RE = re.compile(rf"^({NUMBER}) Pollici$")
ASPECT_RE = re.compile(r"^Formato immagine (\d+:\d+)$")
HZ_RE = re.compile(rf"^Frequenza d'aggiornamento ({NUMBER}) Hz$")
PROCESSOR_RE = re.compile(r"^Processore (.+)$")
RAM_RE = re.compile(rf"^RAM ({NUMBER}) ({SIZE_UNITS})$")
SSD_RE = re.compile(rf"^Dimensione SSD ({NUMBER}) ({SIZE_UNITS})$")
HDD_RE = re.compile(rf"^Capacità hard-disk ({NUMBER}) ({SIZE_UNITS})$")
GRAPHICS_RE = re.compile(r"^Scheda video (.+)$")
VIDEO_MEMORY_RE = re.compile(rf"^Memoria video ({NUMBER}) ({SIZE_UNITS})$")
VIDEO_MEMORY_KIND_RE = re.compile(r"^Memoria video (.+)$")  # 'Memoria condivisa', 'Unified Memory'
AI_RE = re.compile(r"^Intelligenza artificiale integrata (.+)$")
BATTERY_RE = re.compile(rf"^Autonomia della batteria ({NUMBER}) h$")
WEIGHT_RE = re.compile(rf"^({NUMBER}) kg$")


def split_items(description: str) -> list[str]:
    """The comma-separated items of a description."""
    return [item for item in description.split(", ") if item]


def _size(match: re.Match) -> dict:
    return {"amount": it_number(match.group(1)), "unit": match.group(2)}


def _item(  # pylint: disable=too-many-return-statements,too-many-branches
    specs: dict, display: dict, item: str
) -> bool:
    """Put one recognized item into `specs`/`display`; False when it is not one."""
    if match := INCHES_RE.match(item):
        display["inches"] = it_number(match.group(1))
    elif match := ASPECT_RE.match(item):
        display["aspect_ratio"] = match.group(1)
    elif match := HZ_RE.match(item):
        display["hz"] = it_number(match.group(1))
    elif match := PROCESSOR_RE.match(item):
        specs["processor"] = match.group(1)
    elif match := RAM_RE.match(item):
        specs["ram"] = _size(match)
    elif match := SSD_RE.match(item):
        specs["ssd"] = _size(match)
    elif match := HDD_RE.match(item):
        specs["hdd"] = _size(match)
    elif match := GRAPHICS_RE.match(item):
        specs["graphics"] = match.group(1)
    elif match := VIDEO_MEMORY_RE.match(item):
        specs["video_memory"] = _size(match)
    elif match := VIDEO_MEMORY_KIND_RE.match(item):
        specs["video_memory_kind"] = match.group(1)
    elif match := AI_RE.match(item):
        specs["ai"] = match.group(1)
    elif match := BATTERY_RE.match(item):
        specs["battery_hours"] = it_number(match.group(1))
    elif match := WEIGHT_RE.match(item):
        specs["weight_kg"] = it_number(match.group(1))
    elif RESOLUTION_RE.match(item):
        display["resolution"] = item
    elif OS_RE.match(item):
        specs["os"] = item
    else:
        return False
    return True


def parse_specs(description: str) -> dict:
    """The typed fields of a description (what it does not say is absent)."""
    specs: dict = {}
    display: dict = {}
    other: list[str] = []
    for index, item in enumerate(split_items(description)):
        if index == 0 and not _item({}, {}, item):
            specs["category"] = item
        elif not _item(specs, display, item):
            other.append(item)
    if display:
        specs["display"] = display
    if other:
        specs["other"] = other
    return specs


def _size_text(size: dict) -> str:
    return f"{it_format(size['amount'])} {size['unit']}"


def rebuild(specs: dict) -> str:
    """The description the parsed fields say, in the order the page uses."""
    display = specs.get("display", {})
    items = [
        specs.get("category"),
        f"{it_format(display['inches'])} Pollici" if "inches" in display else None,
        display.get("resolution"),
        f"Formato immagine {display['aspect_ratio']}" if "aspect_ratio" in display else None,
        f"Frequenza d'aggiornamento {it_format(display['hz'])} Hz" if "hz" in display else None,
        f"Processore {specs['processor']}" if "processor" in specs else None,
        f"RAM {_size_text(specs['ram'])}" if "ram" in specs else None,
        f"Capacità hard-disk {_size_text(specs['hdd'])}" if "hdd" in specs else None,
        f"Dimensione SSD {_size_text(specs['ssd'])}" if "ssd" in specs else None,
        f"Scheda video {specs['graphics']}" if "graphics" in specs else None,
        f"Memoria video {_size_text(specs['video_memory'])}" if "video_memory" in specs else None,
        f"Memoria video {specs['video_memory_kind']}" if "video_memory_kind" in specs else None,
        specs.get("os"),
        f"Intelligenza artificiale integrata {specs['ai']}" if "ai" in specs else None,
        (
            f"Autonomia della batteria {it_format(specs['battery_hours'])} h"
            if "battery_hours" in specs
            else None
        ),
        f"{it_format(specs['weight_kg'])} kg" if "weight_kg" in specs else None,
        *specs.get("other", []),
    ]
    return ", ".join(item for item in items if item)
