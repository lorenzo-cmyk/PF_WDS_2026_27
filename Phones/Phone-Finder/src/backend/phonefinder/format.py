"""Turns a datasheet record into the words the UI shows.

Every string here comes from the record; when a value is absent the field is left out
(None), and the UI says "Not listed". Rules follow the design system's PhoneCard,
PhoneTable and Datasheet guidelines.
"""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import re
from typing import Any, Iterable

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
STATUS = {"coming_soon": "Coming soon", "discontinued": "Discontinued", "cancelled": "Cancelled", "rumored": "Rumored"}
CORES = {
    1: "Single-core",
    2: "Dual-core",
    3: "Tri-core",
    4: "Quad-core",
    6: "Hexa-core",
    8: "Octa-core",
    9: "Nona-core",
    10: "Deca-core",
}
logger = logging.getLogger(__name__)

VENDOR = {"Mediatek": "MediaTek"}


# ---------------------------------------------------------------- numbers


def num(x: float | int | None, decimals: int | None = None) -> str:
    """5200 -> '5,200'; 6.30 -> '6.3'; keeps the dataset's precision."""
    if x is None:
        return ""
    if decimals is not None:
        return f"{x:,.{decimals}f}"
    if float(x).is_integer():
        return f"{int(x):,}"
    s = f"{x:,.3f}".rstrip("0").rstrip(".")
    return s


def eur(x: float) -> str:
    """Whole euros, halves up as people round (250.5 is €251; Python's round() would give €250)."""
    return "€" + num(int(decimal.Decimal(str(x)).quantize(decimal.Decimal(1), decimal.ROUND_HALF_UP)))


def size_gb(s: dict | None) -> float | None:
    if not s:
        return None
    f = {"KB": 1 / 1024 / 1024, "MB": 1 / 1024, "GB": 1, "TB": 1024}.get(s.get("unit"))
    if f is None or not isinstance(s.get("amount"), (int, float)):
        logger.warning("size skipped: unknown unit or amount in %r", s)
        return None
    return s["amount"] * f


def size_text(s: dict) -> str:
    return f"{num(s['amount'])} {s['unit']}"


def size_range(sizes: list[dict]) -> str:
    """['128 GB', '512 GB'] -> '128–512 GB'; mixed units -> '512 GB–1 TB'."""
    uniq = sorted({(size_gb(s), s["unit"], s["amount"]) for s in sizes if size_gb(s) is not None})
    if not uniq:
        return ""
    lo, hi = uniq[0], uniq[-1]
    if lo[0] == hi[0]:
        return f"{num(lo[2])} {lo[1]}"
    if lo[1] == hi[1]:
        return f"{num(lo[2])}–{num(hi[2])} {hi[1]}"
    return f"{num(lo[2])} {lo[1]}–{num(hi[2])} {hi[1]}"


# ---------------------------------------------------------------- dates


def date_long(d: dict | None) -> str | None:
    """'9 April 2025', 'April 2025', 'Q1 2025', '2025'."""
    if not d or "year" not in d:
        return None
    if d.get("month"):
        m = MONTHS[d["month"] - 1]
        return f"{d['day']} {m} {d['year']}" if d.get("day") else f"{m} {d['year']}"
    if d.get("quarter"):
        return f"Q{d['quarter']} {d['year']}"
    return str(d["year"])


def date_short(d: dict | None) -> str | None:
    """'19 Sep 2025' for the table."""
    if not d or "year" not in d:
        return None
    if d.get("month"):
        m = MONTHS[d["month"] - 1][:3]
        return f"{d['day']} {m} {d['year']}" if d.get("day") else f"{m} {d['year']}"
    if d.get("quarter"):
        return f"Q{d['quarter']} {d['year']}"
    return str(d["year"])


def as_date(d: dict | None) -> dt.date | None:
    """A record's date as a date; a month-only date falls on the 1st, a year-only date on 1 January."""
    if not d or not d.get("year"):
        return None
    try:
        return dt.date(d["year"], d.get("month") or 1, d.get("day") or 1)
    except (ValueError, TypeError):
        logger.warning("date skipped: %r is not a valid date", d)
        return None


def date_key(d: dict | None) -> tuple | None:
    if not d or "year" not in d:
        return None
    month = d.get("month") or ((d["quarter"] - 1) * 3 + 1 if d.get("quarter") else 0)
    return (d["year"], month, d.get("day") or 0)


# ---------------------------------------------------------------- helpers


def g(d: Any, *path: Any) -> Any:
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


def scoped(text: str, scope: str | None) -> str:
    """'Quad-core' + 'USA' -> 'Quad-core (USA)'; no text -> '(USA)', not ' (USA)'."""
    return f"{text} ({scope})".strip() if scope else text


def item(i: dict) -> str:
    """Item: 'Fingerprint (under display, optical)'."""
    s = i["name"]
    if i.get("detail"):
        s += f" ({i['detail']})"
    return scoped(s, i.get("scope"))


def items(lst: Iterable[dict] | None, sep: str = ", ") -> str | None:
    lst = list(lst or [])
    return sep.join(item(i) for i in lst) if lst else None


def lines(*parts: Any) -> str | None:
    out: list[str] = []
    for p in parts:
        if p is None or p == "":
            continue
        if isinstance(p, (list, tuple)):
            out.extend(str(x) for x in p if x not in (None, ""))
        else:
            out.append(str(p))
    return "\n".join(out) if out else None


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def model_name(rec: dict) -> str:
    name, brand = rec["name"], rec["brand"]
    return name[len(brand) + 1 :] if name.startswith(brand + " ") else name


def image_url(rec: dict) -> str | None:
    f = g(rec, "picture", "file")
    return "/images/" + f.split("/", 1)[1] if f else None


def chipset_short(c: dict | None) -> str | None:
    """Card chipset: vendor + name, Qualcomm part numbers dropped."""
    if not c:
        return None
    vendor = VENDOR.get(c.get("vendor", ""), c.get("vendor", ""))
    name = c.get("name", "")
    if vendor == "Qualcomm":
        m = re.search(r"\b(Snapdragon|Dragonwing)\b.*", name)
        if m:
            name = m.group(0)
    return f"{vendor} {name}".strip() or None


def chipset_long(c: dict) -> str:
    s = " ".join(x for x in (c.get("vendor"), c.get("name")) if x)
    if c.get("process_nm"):
        s = f"{s} ({num(c['process_nm'])} nm)".strip()  # a chipset with only its process reads "(12 nm)"
    s = scoped(s, c.get("scope"))
    if c.get("notes"):
        s = lines(s, c["notes"]) or s
    return s


def max_refresh(rec: dict) -> float | None:
    hz = g(rec, "display", "type", "refresh_hz")
    return max(hz) if hz else None


def wired_watts(rec: dict) -> float | None:
    w = [c["watts"] for c in g(rec, "battery", "charging") or [] if c["method"] == "wired" and c.get("watts")]
    return max(w) if w else None


def mp_list(cam: dict | None) -> str | None:
    mods = [m for m in (cam or {}).get("modules") or [] if m.get("mp") and not m.get("label")]
    return " + ".join(f"{num(m['mp'])} MP" for m in mods) or None


# ---------------------------------------------------------------- card and table


def date_fields(rec: dict) -> dict:
    rel = date_long(g(rec, "launch", "status", "released"))
    if rel:
        return {"released": rel}
    ann = date_long(g(rec, "launch", "announced", "date"))
    return {"announced": ann} if ann else {}


def status_text(rec: dict) -> str | None:
    return STATUS.get(g(rec, "launch", "status", "state"))


def card(rec: dict, price: float | None = None) -> dict:
    """PhoneCard props, as the PhoneCard README maps them. `price` is the lowest one on idealo, in euros."""
    specs: dict[str, Any] = {}
    chip = chipset_short(g(rec, "platform", "chipset", 0))
    if chip:
        specs["soc"] = {"value": chip}

    internal = g(rec, "memory", "internal") or []
    rams = [m["ram"] for m in internal if m.get("ram")]
    stos = [m["storage"] for m in internal if m.get("storage")]
    if rams and stos:
        specs["memory"] = {"value": size_range(rams) + " RAM", "detail": size_range(stos) + " storage"}
    elif stos:
        specs["memory"] = {"value": size_range(stos) + " storage"}
    elif rams:
        specs["memory"] = {"value": size_range(rams) + " RAM"}

    rear = mp_list(rec.get("main_camera"))
    if rear:
        specs["rearCamera"] = rear
    front = mp_list(rec.get("selfie_camera"))
    if front:
        specs["frontCamera"] = front

    mah = g(rec, "battery", "type", 0, "mah")
    if mah:
        bat: dict[str, str] = {"value": f"{num(mah)} mAh"}
        charging = g(rec, "battery", "charging") or []
        wired = next((c for c in charging if c["method"] == "wired" and c.get("watts")), None)
        wireless = next((c for c in charging if c["method"] == "wireless" and c.get("watts")), None)
        if wired:
            bat["detail"] = f"{num(wired['watts'])} W wired"
        elif wireless:
            bat["detail"] = f"{num(wireless['watts'])} W wireless"
        specs["battery"] = bat

    inches = g(rec, "display", "size", "inches")
    if inches:
        tech = g(rec, "display", "type", "technology")
        scr: dict[str, str] = {"value": f'{num(inches)}"' + (f" {tech}" if tech else "")}
        hz = max_refresh(rec)
        if hz:
            scr["detail"] = f"{num(hz)} Hz"
        specs["screen"] = scr

    out: dict[str, Any] = {
        "slug": rec["slug"],
        "href": f"/phone/{rec['slug']}",
        "brand": rec["brand"],
        "name": model_name(rec),
        **date_fields(rec),
        "specs": specs,
    }
    st = status_text(rec)
    if st:
        out["status"] = st
    img = image_url(rec)
    if img:
        out["image"] = img
    if price is not None:
        out["price"] = eur(price)
    return out


def table_cells(rec: dict, facts: dict) -> dict:
    """PhoneTable cells (formatted) and num (for sorting)."""
    rel = date_short(g(rec, "launch", "status", "released"))
    if not rel:
        ann = date_short(g(rec, "launch", "announced", "date"))
        rel = f"{ann} (announced)" if ann else None
    cells = {
        "released": rel,
        "price": eur(facts["price"]) if facts["price"] is not None else None,
        "soc": chipset_short(g(rec, "platform", "chipset", 0)),
        "ram": (
            f"{num(facts['ram'])} GB"
            if facts["ram"] is not None and facts["ram"] >= 1
            else (f"{num(round(facts['ram'] * 1024))} MB" if facts["ram"] else None)
        ),
        "storage": _storage_text(facts["storage"]),
        "battery": f"{num(facts['battery'])} mAh" if facts["battery"] else None,
        "charging": f"{num(facts['charging'])} W" if facts["charging"] else None,
        "screen": f'{num(facts["screen"])}"' if facts["screen"] else None,
        "refresh": f"{num(facts['refresh'])} Hz" if facts["refresh"] else None,
        "weight": f"{num(facts['weight'])} g" if facts["weight"] else None,
    }
    return {k: v for k, v in cells.items() if v is not None}


def _storage_text(gb: float | None) -> str | None:
    if gb is None:
        return None
    if gb >= 1024:
        return f"{num(gb / 1024)} TB"
    if gb < 1:
        return f"{num(round(gb * 1024))} MB"
    return f"{num(gb)} GB"
