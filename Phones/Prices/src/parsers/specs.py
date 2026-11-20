"""
The description under a product's title ("Smartphone 5G, 6,3 pollici, 120 Hz, 48 MP, RAM 8 GB,
A19, iOS 26, 3.692 mAh") parsed into typed fields, and rebuilt from them.

The items are comma-separated and come in a fixed order (category, market, display, camera,
memory, chipset, operating system, battery, expandable memory); all but the category and the chipset
carry a unit or a keyword that tells what they are. `rebuild` is the check of the parse: if the
text it produces differs from the page's, something was lost or misread.
"""

from __future__ import annotations

import re

from .text import it_format, it_number

NUMBER = r"\d+(?:[.,]\d+)*"
SIZE_UNITS = "MB|GB|TB"
RESOLUTION_RE = re.compile(
    r"^(?:(?:Full |Quad |Ultra )?HD\+?|[2-8]K|qHD|W?QHD\+?|[HQWSX]?XGA|W?VGA|FWVGA)$"
)
OS_RE = re.compile(
    r"^(?P<name>Android|iOS|iPadOS|HarmonyOS|ColorOS|HyperOS|KaiOS|MIUI|OxygenOS|One UI"
    r"|Nokia Series|Symbian|Windows Phone|Tizen|Funtouch OS|Origin OS|MagicOS|RealmeUI"
    r"|EMUI|Mocor OS|Volla OS|Nucleus OS|Ubuntu)"
    r"(?: (?P<version>\d+(?:\.\d+)*\+?))?(?: (?P<edition>Go|Smart Feature|Jelly Bean))?$"
)
NETWORK_RE = re.compile(r"\b([2-5]G)$")
INCHES_RE = re.compile(rf"^({NUMBER}) pollici$")
HZ_RE = re.compile(rf"^({NUMBER}) Hz$")
MP_RE = re.compile(rf"^({NUMBER}) MP$")
RAM_RE = re.compile(rf"^RAM ({NUMBER}) ({SIZE_UNITS})$")
STORAGE_RE = re.compile(rf"^({NUMBER}) ({SIZE_UNITS})$")
MAH_RE = re.compile(rf"^({NUMBER}) mAh$")
MARKET_RE = re.compile(r"^Mercato (.+)$")
EXPANDABLE = "Memoria espandibile"


def split_items(description: str) -> list[str]:
    """The comma-separated items of a description."""
    return [item for item in description.split(", ") if item]


def _size(match: re.Match) -> dict:
    return {"amount": it_number(match.group(1)), "unit": match.group(2)}


def _item(
    specs: dict, display: dict, item: str
) -> bool:  # pylint: disable=too-many-return-statements
    """Put one labelled item into `specs`/`display`; False when it is not one."""
    if match := INCHES_RE.match(item):
        display["inches"] = it_number(match.group(1))
    elif match := HZ_RE.match(item):
        display["hz"] = it_number(match.group(1))
    elif RESOLUTION_RE.match(item):
        display["resolution"] = item
    elif match := MP_RE.match(item):
        specs["camera_mp"] = it_number(match.group(1))
    elif match := RAM_RE.match(item):
        specs["ram"] = _size(match)
    elif match := STORAGE_RE.match(item):
        specs["storage"] = _size(match)
    elif match := MAH_RE.match(item):
        specs["battery_mah"] = it_number(match.group(1))
    elif item == EXPANDABLE:
        specs["expandable_memory"] = True
    elif match := MARKET_RE.match(item):
        specs["market"] = match.group(1)
    elif match := OS_RE.match(item):
        specs["os"] = {k: v for k, v in match.groupdict().items() if v}
    else:
        return False
    return True


def parse_specs(description: str) -> dict:
    """The typed fields of a description (what it does not say is absent)."""
    items = split_items(description)
    specs: dict = {}
    display: dict = {}
    other: list[str] = []
    for index, item in enumerate(items):
        if index == 0 and not _item({}, {}, item):
            specs["category"] = item
            if network := NETWORK_RE.search(item):
                specs["network"] = network.group(1)
        elif not _item(specs, display, item):
            # the one item with no label is the chipset; any further one is not understood
            if "chipset" in specs:
                other.append(item)
            else:
                specs["chipset"] = item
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
    os_ = specs.get("os", {})
    items = [
        specs.get("category"),
        f"Mercato {specs['market']}" if "market" in specs else None,
        f"{it_format(display['inches'])} pollici" if "inches" in display else None,
        display.get("resolution"),
        f"{it_format(display['hz'])} Hz" if "hz" in display else None,
        f"{it_format(specs['camera_mp'])} MP" if "camera_mp" in specs else None,
        f"RAM {_size_text(specs['ram'])}" if "ram" in specs else None,
        _size_text(specs["storage"]) if "storage" in specs else None,
        specs.get("chipset"),
        " ".join(os_[k] for k in ("name", "version", "edition") if k in os_) or None,
        f"{it_format(specs['battery_mah'])} mAh" if "battery_mah" in specs else None,
        EXPANDABLE if specs.get("expandable_memory") else None,
        *specs.get("other", []),
    ]
    return ", ".join(item for item in items if item)
