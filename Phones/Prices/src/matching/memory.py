"""
Which of its phone's memory configurations a matched product is: one of the configurations of the
phone's GSMArena datasheet (memory.internal: a storage, and a RAM unless GSMArena gives none), or
none. Only the datasheet's: the listing's single pair, which the scoring falls back to, is not a
line of any datasheet.

The product's sizes are idealo's own: its description (specs.ram, specs.storage) and its name
('OPPO Reno12 256GB Astro Silver' has no storage in the description); where the two disagree,
neither. They only choose among GSMArena's pairs; the pair written in the match is GSMArena's. So:

- RAM and storage both given: the configuration with both; else the one configuration with that
  storage if GSMArena gives it no RAM; else none (a RAM GSMArena does not list for that storage is
  another version, or idealo's mistake: either way not one of these);
- storage alone: the one configuration with that storage, or none when GSMArena lists several
  (RAM undecided) or none;
- no storage (idealo's listing of the model as a whole, or a phone GSMArena lists no memory
  for): none.
"""

from __future__ import annotations

import re

from .names import model_name
from .pool import Device
from .score import idealo_storage_mb, size_mb

# '8/256GB', '8GB/256GB', '12GB 256GB', '256GB', '1TB'
SIZE = re.compile(
    r"(?<![\w.])(\d+)\s*(GB|TB)?\s*/\s*(\d+)\s*(GB|TB)\b|(?<![\w.])(\d+)\s*(GB|TB)\b", re.I
)
SMALLEST_STORAGE_MB = 32 * 1024  # a single size in a name below this is RAM ('Moto G85 12GB Olive')


def _mb(amount: str, unit: str) -> int:
    """As idealo writes it: '1000GB' is 1 TB, as in its descriptions."""
    return idealo_storage_mb({"amount": int(amount), "unit": unit.upper()})


def name_sizes(name: str) -> tuple[int | None, int | None]:
    """(RAM MB, storage MB) as a product's name writes them, None for what it does not say. What is
    sold with the phone ('... + 256GB microSD') is not read, and a name with more than two sizes
    is not believed: which is the storage cannot be told."""
    sizes: list[int] = []
    for ram, ram_unit, storage, unit, size, size_unit in SIZE.findall(model_name(name)):
        if storage:
            # a RAM written without a unit is in GB ('12/1TB' is 12 GB and 1 TB)
            sizes += [_mb(ram, ram_unit or "GB"), _mb(storage, unit)]
        else:
            sizes.append(_mb(size, size_unit))
    if not sizes:
        return None, None
    if len(sizes) == 1:
        return (None, sizes[0]) if sizes[0] >= SMALLEST_STORAGE_MB else (sizes[0], None)
    if len(sizes) > 2:
        return None, None
    return min(sizes), max(sizes)


CONFLICT = -1  # idealo's description and name give different sizes: neither is believed


def product_sizes(product: dict) -> tuple[int | None, int | None]:
    """(RAM MB, storage MB): the description's, the name's where the description is silent,
    CONFLICT where the two disagree ('Galaxy Z Fold6 1TB Blue' described as 512 GB)."""
    specs = product.get("specs", {})
    described = size_mb(specs.get("ram")), idealo_storage_mb(specs.get("storage"))
    named = name_sizes(product["name"])
    if named[1] is None and named[0] is not None and named[0] == described[1]:
        named = None, named[0]  # a small storage, as the description says ('Galaxy J5 16GB')
    return tuple(  # type: ignore[return-value]
        CONFLICT if d and n and d != n else d or n for d, n in zip(described, named)
    )


def configuration(product: dict, device: Device) -> tuple[int | None, int] | None:
    """The (RAM MB or None, storage MB) configuration of `device` that `product` is, or None
    (rules above)."""
    ram, storage = product_sizes(product)
    if storage in (None, CONFLICT) or ram == CONFLICT:
        return None
    same = [pair for pair in device.configurations if pair[1] == storage]
    if ram is not None and (ram, storage) in same:
        return ram, storage
    if len(same) == 1 and (ram is None or same[0][0] is None):
        return same[0]
    return None


def as_doc(pair: tuple[int | None, int] | None) -> dict | None:
    """{'ram_gb': 8, 'storage_gb': 256} (1 TB is 1024 GB), as the match document writes it; no
    ram_gb where GSMArena gives none."""
    if pair is None:
        return None
    return {**({"ram_gb": _gb(pair[0])} if pair[0] else {}), "storage_gb": _gb(pair[1])}


def _gb(megabytes: int) -> int | float:
    gb = megabytes / 1024
    return int(gb) if gb.is_integer() else gb
