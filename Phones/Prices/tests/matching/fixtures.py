"""Synthetic phones and products for the matching tests."""

# pylint: disable=missing-function-docstring,too-many-arguments

import json
from pathlib import Path

from src.matching.pool import Device


def device(
    gsmarena_id: int = 1,
    full_name: str = "Acme Phone 1",
    *,
    brand: str = "Acme",
    region: str | None = None,
    year: int | None = 2025,
    inches: float | None = 6.5,
    battery_mah: int | None = 5000,
    chipset: frozenset[str] | None = frozenset({"alpha", "1"}),
    camera_mp: float | None = 50,
    memory: frozenset[tuple[int, int]] = frozenset({(8192, 262144)}),
    has_5g: bool | None = True,
    has_datasheet: bool = True,
    other_chipsets: tuple[frozenset[str], ...] = (),
    configurations: frozenset[tuple[int | None, int]] | None = None,
) -> Device:
    """A Device. `configurations` (the datasheet's memory) defaults to `memory` for a phone with a
    datasheet."""
    slug = full_name.lower().replace(" ", "_") + f"-{gsmarena_id}"
    return Device(
        gsmarena_id,
        slug,
        brand,
        full_name,
        region,
        year,
        has_datasheet,
        inches,
        battery_mah,
        chipset,
        camera_mp,
        memory,
        has_5g,
        other_chipsets,
        memory if configurations is None and has_datasheet else configurations or frozenset(),
    )


def product(
    name: str = "Acme Phone 1",
    *,
    pid: int = 100,
    brand: str = "Acme",
    year: int | None = None,
    **specs,
) -> dict:
    """An idealo product document; `specs` are the fields of its Specs (display, ram, ...)."""
    base = {
        "display": {"inches": 6.5},
        "battery_mah": 5000,
        "chipset": "Alpha 1",
        "camera_mp": 50,
        "network": "5G",
    }
    base.update(specs)
    occurrence = {"slice": "acme-1", "file": "acme-1/page-0001.html", "page": 1, "position": 1}
    if year:
        occurrence["year"] = year
    return {
        "id": pid,
        "name": name,
        "brand": brand,
        "specs": base,
        "price": {"amount": 99.9},
        "occurrences": [occurrence],
    }


def listing(
    gsmarena_id: int, full_name: str, brand: str = "Acme", kind: str = "phone", **specs
) -> dict:
    """A Datasheets listing device document."""
    return {
        "gsmarena_id": gsmarena_id,
        "slug": full_name.lower().replace(" ", "_") + f"-{gsmarena_id}",
        "brand": brand,
        "full_name": full_name,
        "announcement": {"status": "announced", "year": 2025, "precision": "year"},
        "specs": specs,
        "derived": {"kind": kind, "kind_reason": "blurb"},
    }


def write_jsonl(path: Path, docs: list[dict]) -> None:
    path.write_text("".join(json.dumps(d) + "\n" for d in docs), encoding="utf-8")
