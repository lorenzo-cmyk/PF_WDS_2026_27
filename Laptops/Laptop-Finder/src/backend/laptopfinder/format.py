"""Turns a laptop record (laptopfinder.build's dataset) into the words the UI shows.

Every string here comes from the record; when a value is absent the field is left out, and the UI says
"Not listed".
"""

from __future__ import annotations

import decimal
import re
from typing import Any

from . import classes

# ---------------------------------------------------------------- numbers


def num(x: float | int | None, decimals: int | None = None) -> str:
    """5200 -> '5,200'; 6.30 -> '6.3'; keeps the dataset's precision."""
    if x is None:
        return ""
    if decimals is not None:
        return f"{x:,.{decimals}f}"
    if float(x).is_integer():
        return f"{int(x):,}"
    return f"{x:,.3f}".rstrip("0").rstrip(".")


def eur(x: float) -> str:
    """Whole euros, halves up as people round (250.5 is €251; Python's round() would give €250)."""
    return "€" + num(int(decimal.Decimal(str(x)).quantize(decimal.Decimal(1), decimal.ROUND_HALF_UP)))


def gb_text(gb: float | None) -> str | None:
    """16 -> '16 GB', 1000 -> '1 TB', 2000 -> '2 TB', 512 -> '512 GB', 0.5 -> '512 MB'."""
    if not gb:
        return None
    if gb >= 1000 and gb % 1000 == 0:
        return f"{num(gb / 1000)} TB"
    if gb < 1:
        return f"{num(round(gb * 1024))} MB"
    return f"{num(gb)} GB"


# ---------------------------------------------------------------- helpers


def g(d: Any, *path: Any) -> Any:
    """d[path[0]][path[1]]... with None for anything missing."""
    for k in path:
        if isinstance(d, dict):
            d = d.get(k)
        elif isinstance(d, list) and isinstance(k, int):
            d = d[k] if -len(d) <= k < len(d) else None
        else:
            return None
        if d is None:
            return None
    return d


def image_url(rec: dict) -> str | None:
    return "/images/" + rec["image"] if rec.get("image") else None


def cpu_short(name: str | None) -> str | None:
    """The maker is dropped on cards: "Intel Core Ultra 7 155H" -> "Core Ultra 7 155H" (Apple's and the chip's own
    names stay)."""
    if not name:
        return None
    return re.sub(r"^(Intel|AMD|Qualcomm|MediaTek) ", "", name)


def gpu_short(name: str | None) -> str | None:
    """ "NVIDIA GeForce RTX 5070" -> "GeForce RTX 5070"; "Intel Arc Graphics" -> "Arc Graphics"."""
    if not name:
        return None
    return re.sub(r"^(NVIDIA|Intel|AMD) ", "", name)


def resolution(rec: dict) -> str | None:
    """ "1920 × 1200" when the page gave the pixels, else idealo's label ("Full HD", "WUXGA")."""
    d = g(rec, "specs", "display") or {}
    if d.get("width_px") and d.get("height_px"):
        return f"{d['width_px']} × {d['height_px']}"
    return d.get("resolution")


def refresh_hz(rec: dict) -> float | None:
    return g(rec, "specs", "display", "refresh_hz")


def memory_line(rec: dict) -> dict | None:
    ram = gb_text(g(rec, "specs", "ram", "gb"))
    sto = g(rec, "specs", "storage") or {}
    storage = gb_text(g(rec, "specs", "storage", "gb"))
    if ram and storage:
        return {"value": f"{ram} RAM", "detail": f"{storage} {sto.get('kind', 'SSD')}"}
    if storage:
        return {"value": f"{storage} {sto.get('kind', 'SSD')}"}
    return {"value": f"{ram} RAM"} if ram else None


# ---------------------------------------------------------------- card and table


def card(rec: dict) -> dict:
    """The card's props: the spec lines the record has, and the cheapest price."""
    s = rec.get("specs", {})
    specs: dict[str, Any] = {}
    cpu = cpu_short(g(s, "cpu", "name"))
    if cpu:
        c = s["cpu"]
        specs["cpu"] = {
            "value": cpu,
            **({"detail": f"{c['cores']}c/{c['threads']}t"} if c.get("cores") and c.get("threads") else {}),
        }
    gpu = gpu_short(g(s, "gpu", "name"))
    if gpu:
        vram = gb_text(g(s, "gpu", "vram_gb"))
        specs["gpu"] = {"value": gpu, **({"detail": f"{vram} VRAM"} if vram else {})}
    if mem := memory_line(rec):
        specs["memory"] = mem
    d = s.get("display") or {}
    if d.get("inches"):
        value = f'{num(d["inches"])}"' + (f" {d['panel']}" if d.get("panel") else "")
        detail = " · ".join(
            x for x in (resolution(rec), f"{num(d['refresh_hz'])} Hz" if d.get("refresh_hz") else None) if x
        )
        specs["screen"] = {"value": value, **({"detail": detail} if detail else {})}
    bat = s.get("battery") or {}
    if bat.get("wh"):
        specs["battery"] = {
            "value": f"{num(bat['wh'])} Wh",
            **({"detail": f"{num(bat['hours'])} h"} if bat.get("hours") else {}),
        }
    elif bat.get("hours"):
        specs["battery"] = {"value": f"{num(bat['hours'])} h"}
    if s.get("weight_kg"):
        specs["weight"] = f"{num(s['weight_kg'])} kg"
    out = {
        "slug": rec["slug"],
        "href": f"/laptop/{rec['slug']}",
        "brand": rec["brand"],
        "name": rec["name"],
        "price": eur(rec["idealo"]["price"]),
        "offers": rec["idealo"]["offers"],
        "use": rec.get("use", []),
        "specs": specs,
    }
    if img := image_url(rec):
        out["image"] = img
    return out


def table_cells(rec: dict, facts: dict) -> dict:
    """The table's cells, formatted, by column key; a value the record lacks has no cell."""
    cells = {
        "price": eur(facts["price"]),
        "cpu": cpu_short(g(rec, "specs", "cpu", "name")),
        "gpu": gpu_short(g(rec, "specs", "gpu", "name")),
        "ram": gb_text(facts["ram"]),
        "storage": gb_text(facts["storage"]),
        "screen": f'{num(facts["screen"])}"' if facts["screen"] else None,
        "refresh": f"{num(facts['refresh'])} Hz" if facts["refresh"] else None,
        "weight": f"{num(facts['weight'])} kg" if facts["weight"] else None,
        "battery": f"{num(facts['battery'])} Wh" if facts["battery"] else None,
        "os": g(rec, "specs", "os"),
    }
    return {k: v for k, v in cells.items() if v}


def use_labels(use: list[str]) -> str:
    return ", ".join(classes.USE_CASES[u] for u in use)
