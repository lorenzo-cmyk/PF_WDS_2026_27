"""
The GSMArena side: the phones of Datasheets' parsed files (listing devices, enriched with the
datasheet when there is one), reduced to what the matching compares.

The two subprojects meet at those JSON Lines files, not at imports.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .names import split_region, tokens

logger = logging.getLogger(__name__)

UNITS_MB = {"KB": 1 / 1024, "MB": 1, "GB": 1024, "TB": 1024 * 1024}
# words that are not part of what a chipset is called: the maker, and 'for Galaxy'
VENDORS = frozenset(
    "qualcomm mediatek apple samsung google unisoc hisilicon for galaxy mobile platform".split()
)


@dataclass(frozen=True)
class Device:  # pylint: disable=too-many-instance-attributes
    """One GSMArena phone, with the facts that can be compared with an idealo product."""

    gsmarena_id: int
    slug: str
    brand: str
    full_name: str  # without the '(China)' style suffix
    region: str | None
    year: int | None
    has_datasheet: bool
    inches: float | None = None
    battery_mah: int | None = None
    chipset: frozenset[str] | None = None  # tokens of the chipset name, vendor words dropped
    camera_mp: float | None = None
    memory: frozenset[tuple[int, int]] = field(default_factory=frozenset)  # (RAM MB, storage MB)
    has_5g: bool | None = None  # None: the datasheet is not there to say
    # the other chipsets of a phone sold with more than one (Galaxy A14 5G: Exynos 1330 or
    # Dimensity 700); `chipset` is the first
    other_chipsets: tuple[frozenset[str], ...] = ()
    # the memory configurations of the datasheet alone (memory.internal), (RAM MB or None, storage
    # MB): what a product's `memory` is chosen from, so that it is always a line of the datasheet
    configurations: frozenset[tuple[int | None, int]] = frozenset()


def size_mb(size: dict | None) -> int | None:
    """{'amount': 8, 'unit': 'GB'} -> 8192."""
    if not size:
        return None
    return round(size["amount"] * UNITS_MB[size["unit"]])


def chipset_tokens(name: str | None) -> frozenset[str] | None:
    """The tokens that identify a chipset ('SM8750-AC Snapdragon 8 Elite' keeps them all)."""
    # 'Snapdragon 6s Gen 1' and 'Snapdragon 6s Gen1' are the same chipset
    text = re.sub(r"\bgen\s*(\d)", r"gen\1", (name or "").lower())
    words = [w for w in tokens(text) if w not in VENDORS]
    return frozenset(words) or None


def _listing_memory(specs: dict) -> frozenset[tuple[int, int]]:
    ram, storage = size_mb(specs.get("ram")), size_mb(specs.get("storage"))
    return frozenset({(ram, storage)}) if ram and storage else frozenset()


def _datasheet_configurations(sheet: dict) -> frozenset[tuple[int | None, int]]:
    """Every configuration with a storage, the RAM None where GSMArena gives none ('4 MB')."""
    return frozenset(
        (size_mb(item.get("ram")), size_mb(item["storage"]))
        for item in sheet.get("memory", {}).get("internal", [])
        if item.get("storage")
    )


def _datasheet_memory(sheet: dict) -> frozenset[tuple[int, int]]:
    found = set()
    for item in sheet.get("memory", {}).get("internal", []):
        ram, storage = size_mb(item.get("ram")), size_mb(item.get("storage"))
        if ram and storage:
            found.add((ram, storage))
    return frozenset(found)


def device_from(listing: dict, sheet: dict | None) -> Device:
    """A Device from a listing document and, when it has one, the datasheet of the same phone."""
    specs = listing.get("specs", {})
    name, region = split_region(listing["full_name"])
    device = {
        "gsmarena_id": listing["gsmarena_id"],
        "slug": listing["slug"],
        "brand": listing["brand"],
        "full_name": name,
        "region": region,
        "year": listing.get("announcement", {}).get("year"),
        "has_datasheet": sheet is not None,
        "inches": specs.get("display", {}).get("inches"),
        "battery_mah": specs.get("battery", {}).get("mah"),
        "chipset": chipset_tokens(specs.get("chipset", {}).get("name")),
        "camera_mp": specs.get("primary_camera", {}).get("mp"),
        "memory": _listing_memory(specs),
    }
    if sheet is not None:
        device.update(_from_datasheet(sheet, device))
    return Device(**device)


def _chipset_names(chipsets: list[dict]) -> list[str]:
    """The chipset names of a datasheet, one per chipset the phone is sold with. The datasheet
    keeps the line apart from the name ('Exynos' + '1330 (5 nm) or Mediatek Dimensity 6300') and
    can say two chipsets in one entry: the line goes back in front, and ' or ' splits the entry."""
    names = []
    for chipset in chipsets:
        if "name" not in chipset:
            continue
        first, *more = re.split(r"\s+or\s+", chipset["name"], flags=re.IGNORECASE)
        names += [f"{chipset.get('vendor', '')} {first}".strip(), *more]
    return names


def _from_datasheet(sheet: dict, listing_values: dict) -> dict:
    """What the datasheet says, where it says more than the listing."""
    found: dict = {}
    if inches := sheet.get("display", {}).get("size", {}).get("inches"):
        found["inches"] = inches
    mah = [b["mah"] for b in sheet.get("battery", {}).get("type", []) if "mah" in b]
    if mah:
        found["battery_mah"] = mah[0]
    names = _chipset_names(sheet.get("platform", {}).get("chipset", []))
    if names:
        found["chipset"] = chipset_tokens(names[0])
        found["other_chipsets"] = tuple(
            dict.fromkeys(
                tokens_
                for name in names[1:]
                if (tokens_ := chipset_tokens(name)) != found["chipset"] and tokens_
            )
        )
    modules = sheet.get("main_camera", {}).get("modules", [])
    if modules and "mp" in modules[0]:
        found["camera_mp"] = modules[0]["mp"]
    if memory := _datasheet_memory(sheet):
        found["memory"] = memory
    found["configurations"] = _datasheet_configurations(sheet)
    technologies = sheet.get("network", {}).get("technologies")
    if technologies is not None:
        found["has_5g"] = "5G" in technologies
    return {k: v for k, v in found.items() if v != listing_values.get(k)}


def load_pool(directory: Path) -> list[Device]:
    """The phones of `directory` (Datasheets' data/parsed/): listing devices of kind phone."""
    sheets = {}
    path = directory / "datasheets.jsonl"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            doc = json.loads(line)
            sheets[doc["slug"]] = doc
    devices = []
    for line in (directory / "devices.jsonl").read_text(encoding="utf-8").splitlines():
        doc = json.loads(line)
        if doc.get("derived", {}).get("kind") == "phone":
            devices.append(device_from(doc, sheets.get(doc["slug"])))
    logger.debug(
        "pool: %d phones, %d with a datasheet", len(devices), sum(d.has_datasheet for d in devices)
    )
    if not sheets:
        logger.warning(
            "no datasheets in %s: the phones are compared by their listing only", directory
        )
    return devices
