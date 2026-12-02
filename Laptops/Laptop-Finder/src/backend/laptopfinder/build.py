"""Offline build of the app's dataset: one record per Notebookcheck page, with its idealo products as the versions.

Reads, read-only: Prices' newest snapshot (`products.jsonl`, `matches.jsonl`), Datasheets' `pages.jsonl` and
`library.jsonl` (Notebookcheck's category and manufacturer) and Prices' pictures; writes `laptops.jsonl` and
`images/<idealo id>.jpg` into the app's data folder. No network.
Run: `uv run python -m laptopfinder.build` (see the README, "Data pipeline").

Notebookcheck alone gives the brand, the name, the datasheet, the category and so the uses; idealo gives only prices
and pictures. The unit is the page, the catalogue is the pages that have at least one idealo product matched to them,
and each such product is a version of the laptop (`skus`: its name as idealo writes it, its own price, offers and page
on idealo.it, and how sure the matching was). The laptop's price is its cheapest product's and its picture too.
Ambiguous and unmatched products are not in the dataset.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from . import classes, config

SCHEMA = "laptopfinder.laptop/1"
NBC_LABELS = (
    "Processor", "Graphics adapter", "Memory", "Display", "Storage", "Connections", "Networking", "Size", "Battery",
    "Operating System", "Camera", "Additional features", "Weight", "Charging",
)  # fmt: skip


REVIEWS_SUFFIX = re.compile(r"\s*[-–]?\s*Reviews and Specs$", re.I)


def slugify(text: str) -> str:
    """ "Acer Nitro V 16 AI" -> "acer-nitro-v-16-ai"."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def latest_snapshot(prices_dir: Path) -> Path | None:
    """The newest `<date>/` folder of Prices' parsed data that has products and matches."""
    found = [
        d for d in sorted(prices_dir.glob("*")) if (d / "products.jsonl").exists() and (d / "matches.jsonl").exists()
    ]
    return found[-1] if found else None


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _storage_gb(gb: float | None) -> float | None:
    """Notebookcheck writes 1 TB as 1,024 GB sometimes: both sides then say 1,000 (2,000, 4,000)."""
    return (
        {1024.0: 1000.0, 2048.0: 2000.0, 4096.0: 4000.0, 8192.0: 8000.0, 16384.0: 16000.0}.get(gb, gb) if gb else None
    )


def _num(x: float) -> int | float:
    return int(x) if float(x).is_integer() else round(x, 2)


def _clean_gpu(name: str) -> str:
    """Notebookcheck's graphics names end in " Laptop" or carry a core count in brackets: kept as written, minus the
    trailing " Laptop"."""
    return re.sub(r"\s+Laptop(\s+GPU)?$", "", name.strip())


def _cpu(name: str, extra: dict | None = None) -> dict | None:
    if not name or name.lower() == "unknown":
        return None
    out = {"name": name}
    if vendor := classes.cpu_vendor(name):
        out["vendor"] = vendor
    if cls := classes.cpu_class(name):
        out["class"] = cls
    for key in ("cores", "threads", "max_ghz"):
        if extra and extra.get(key):
            out[key] = extra[key]
    return out


def _gpu(name: str, cpu_name: str | None, vram_gb: float | None = None) -> dict | None:
    if not name:
        return None
    out = {"name": name, "kind": classes.gpu_kind(name)}
    if cls := classes.gpu_class(name, cpu_name):
        out["class"] = cls
    if not vram_gb and (m := re.search(r"\b(\d{1,2})\s?GB\b", name)):  # "RTX 3050 6GB": the size is in the name
        vram_gb = float(m.group(1))
    if vram_gb and out["kind"] == "dedicated":
        out["vram_gb"] = _num(vram_gb)
    return out


def _element(page: dict, label: str) -> str | None:
    for e in page["specs"].get("elements", []):
        if e["label"] == label:
            return e["text"]
    return None


RAM_SIZES = {2, 3, 4, 6, 8, 12, 16, 18, 20, 24, 32, 36, 40, 48, 64, 96, 128, 192, 256, 512}


def _plausible(out: dict) -> dict:
    """Drops a value that cannot be right (a typing error or a parsing slip on the page: a 1.0" screen, a 1,650 Hz
    panel, 166 GB of RAM); the laptop then has no value there, and the filters say so."""
    d = out.get("display") or {}
    if d.get("inches") is not None and not 9 <= d["inches"] <= 20:
        d.pop("inches")
        d.pop("ppi", None)
    if d.get("refresh_hz") is not None and not 24 <= d["refresh_hz"] <= 500:
        d.pop("refresh_hz")
    if out.get("display") is not None and not d:
        del out["display"]
    if (out.get("ram") or {}).get("gb") not in RAM_SIZES and "ram" in out:
        del out["ram"]
    return out


def page_specs(page: dict) -> dict:
    """The page's specs in the app's shape."""
    s = page["specs"]
    out: dict = {}
    cpu = s.get("cpu") or {}
    if c := _cpu(cpu.get("name", ""), cpu):
        out["cpu"] = c
    gpu = s.get("gpu") or {}
    if g := _gpu(_clean_gpu(gpu.get("name", "")), (out.get("cpu") or {}).get("name"), gpu.get("vram_gb")):
        out["gpu"] = g
    ram = s.get("ram") or {}
    if ram.get("size_gb"):
        out["ram"] = {"gb": _num(ram["size_gb"]), **({"type": ram["type"]} if ram.get("type") else {})}
    store = (s.get("storage") or [{}])[0]
    if store.get("size_gb"):
        text = store.get("text", "")
        kind = "eMMC" if "emmc" in text.lower() else "HDD" if "hdd" in text.lower() else "SSD"
        out["storage"] = {"gb": _num(_storage_gb(store["size_gb"])), "kind": kind}
    d = s.get("display") or {}
    disp = {}
    for src, dst in (
        ("diagonal_inches", "inches"), ("aspect_ratio", "aspect_ratio"), ("width_px", "width_px"),
        ("height_px", "height_px"), ("ppi", "ppi"), ("panel", "panel"), ("glossy", "glossy"),
        ("refresh_hz", "refresh_hz"),
    ):  # fmt: skip
        if d.get(src) is not None:
            disp[dst] = d[src]
    if disp:
        out["display"] = disp
    if s.get("weight_kg"):
        out["weight_kg"] = s["weight_kg"]
    if b := s.get("battery"):
        out["battery"] = {k: b[k] for k in ("wh", "chemistry", "cells") if b.get(k)}
    if s.get("dimensions"):
        out["dimensions"] = s["dimensions"]
    if s.get("os"):
        out["os"] = s["os"]
    if s.get("bluetooth"):
        out["bluetooth"] = s["bluetooth"]
    return _plausible(out)


def nbc_block(page: dict) -> dict:
    """What the page says that the app shows as it is: the rows (ports, networking, camera...), the score, the
    pros and cons. Rows keep Notebookcheck's own words."""
    out: dict = {"title": page["title"]}
    if rows := [
        {"label": e["label"], "text": e["text"]} for e in page["specs"].get("elements", []) if e["label"] in NBC_LABELS
    ]:
        out["rows"] = rows
    if sc := page.get("score"):
        score = {k: sc[k] for k in ("average_percent", "label", "votes", "reviews") if sc.get(k) is not None}
        if sc.get("ratings"):
            score["ratings"] = sc["ratings"]
        if score:
            out["score"] = score
    for key in ("pros", "cons"):
        if page.get(key):
            out[key] = page[key]
    return out


def _idealo_gb(x: dict | None) -> float | None:
    """idealo's {"amount": 512, "unit": "GB"} (or TB) in GB."""
    if not x or not isinstance(x.get("amount"), (int, float)):
        return None
    return x["amount"] * (1000 if str(x.get("unit", "")).upper() == "TB" else 1)


def sku_config(specs: dict) -> dict:
    """What idealo states for one product that is a configuration: RAM, storage (SSD, HDD or both) and system.
    These describe the version on sale, not the page's tested unit (the datasheet stays Notebookcheck's alone).
    Whatever idealo does not state is left out."""
    out: dict = {}
    if (ram := _idealo_gb(specs.get("ram"))) is not None:
        out["ram_gb"] = ram
    ssd, hdd = _idealo_gb(specs.get("ssd")), _idealo_gb(specs.get("hdd"))
    if ssd is not None or hdd is not None:
        out["storage_gb"] = ssd if ssd is not None else hdd  # the SSD is the size that counts
        out["storage_kind"] = (
            "SSD + HDD" if ssd is not None and hdd is not None else "SSD" if ssd is not None else "HDD"
        )
    if isinstance(specs.get("os"), str):
        out["os"] = specs["os"]
        out["os_family"] = classes.os_family(specs["os"]) or "None"
    return out


def sku_record(p: dict, m: dict) -> dict:
    """One idealo product of a page: its name as idealo writes it, its own price and offers, its page on idealo.it
    and how sure the matching was that it is this page's model (`confidence`, absent for a hand-made match). The
    product's configuration (`config`: RAM, storage, system) is idealo's; every other spec is the page's."""
    out = {
        "id": p["id"],
        "name": p["name"],
        "price": p["price"]["amount"],
        "offers": p["offers"],
        "method": m["method"],
    }
    for key, value in (
        ("url", p.get("url")),
        ("confidence", m.get("confidence")),
        ("config", sku_config(p.get("specs") or {})),
    ):
        if value:
            out[key] = value
    return out


def derive(specs: dict, category: str | None) -> dict:
    """Facts computed from the specs: the system's family, and the uses the laptop suits."""
    d = specs.get("display") or {}
    cpu = specs.get("cpu") or {}
    out = {}
    fam = classes.os_family(specs.get("os"))
    if fam:
        out["os_family"] = fam
    out["use"] = classes.use_cases(
        category=category,
        system=fam,
        cpu=cpu.get("class"),
        gpu=(specs.get("gpu") or {}).get("class"),
        ram_gb=(specs.get("ram") or {}).get("gb"),
        weight_kg=specs.get("weight_kg"),
        inches=d.get("inches"),
        width_px=d.get("width_px"),
        oled="OLED" in (d.get("panel") or "").upper(),
        apple=cpu.get("vendor") == "Apple",
        gpu_dedicated=(specs.get("gpu") or {}).get("kind") == "dedicated",
        gpu_workstation=classes.workstation_gpu((specs.get("gpu") or {}).get("name")),
    )
    return out


BRAND_CASE = {"asus": "ASUS", "msi": "MSI", "gigabyte": "GIGABYTE", "aorus": "AORUS", "lg": "LG", "hp": "HP"}
KEEP_TOKEN = re.compile(r"^(i[3579]-\d+\w*|x360|2-in-1|2in1)$")


def pretty_brand(brand: str) -> str:
    """Notebookcheck writes "Asus" and "Gigabyte": the brands people write in capitals get them."""
    return BRAND_CASE.get(brand.lower(), brand)


def pretty_name(name: str) -> str:
    """Notebookcheck's model names with the model codes in capitals, as manufacturers write them: HP's "15-fc0000"
    becomes "15-FC0000", "14-dy0157ng" "14-DY0157NG". A token that starts with a digit and has lower-case letters is
    a code (a short one, "16p" or "7i", is a suffix manufacturers write in lower case and stays); the words
    ("Pavilion"), the ones that start with a letter ("ThinkPad T14s", "Galaxy Book4") and Intel processor names
    ("i7-1355U") are left alone, " - Reviews and Specs" (Notebookcheck's page title suffix) and a trailing comma go."""
    name = re.sub(r"\s+-\s+Reviews and Specs$", "", name.strip())
    tokens = [
        t.upper() if t[:1].isdigit() and t != t.upper() and ("-" in t or len(t) >= 5) and not KEEP_TOKEN.match(t) else t
        for t in name.split()
    ]
    return " ".join(tokens).rstrip(",")


def brand_of(page: dict, library: dict | None) -> str:
    """The brand Notebookcheck gives the page (its structured data), else the library's manufacturer, else the first
    word of the title."""
    brand = (page.get("structured_data") or {}).get("brand") or (library or {}).get("manufacturer")
    return brand or page["title"].split()[0]


def build_record(page: dict, skus: list[dict], snapshot: str, library: dict | None = None) -> dict:
    """One laptop of the dataset: a Notebookcheck page with the idealo products matched to it (cheapest first)."""
    skus = sorted(skus, key=lambda k: (k["price"], k["id"]))
    # The price is the cheapest product the matching is sure of: a medium-confidence one can be another model (a
    # Latitude at 9,792 euro), so it sets the price only when no other product does.
    cheapest = next((k for k in skus if k.get("confidence") != "medium"), skus[0])
    raw = brand_of(page, library)
    title = page["title"]
    name = pretty_name(title[len(raw) :].strip() if title.lower().startswith(raw.lower()) else title)
    brand = pretty_brand(raw)
    specs = page_specs(page)
    rec = {
        "_schema": SCHEMA,
        "id": page["id"],
        "slug": f"{slugify(REVIEWS_SUFFIX.sub('', title))}-{page['id']}",
        "brand": brand,
        "name": name or title,
        "full_name": f"{brand} {name}",
        "idealo": {
            "id": cheapest["id"],
            "price": cheapest["price"],
            "offers": cheapest["offers"],
            "snapshot": snapshot,
            **({"url": cheapest["url"]} if cheapest.get("url") else {}),
        },
        "skus": skus,
        "specs": specs,
        **({"category": library["category"]} if (library or {}).get("category") else {}),
        **derive(specs, (library or {}).get("category")),
        "notebookcheck": {"url": page["url"], **nbc_block(page)},
    }
    return rec


def _fill_vram(records: list[dict]) -> int:
    """A dedicated card's memory is a property of the card, and Notebookcheck's pages give it for most laptops:
    where a page gives none, the size the other pages agree on is used (one size on at least 90% of at least three
    pages that give one). Returns how many laptops it filled."""
    seen: dict[str, list[float]] = {}
    for rec in records:
        g = rec["specs"].get("gpu") or {}
        if g.get("kind") == "dedicated" and g.get("vram_gb"):
            seen.setdefault(g["name"], []).append(g["vram_gb"])
    filled = 0
    for rec in records:
        g = rec["specs"].get("gpu") or {}
        sizes = seen.get(g.get("name", ""), [])
        if g.get("kind") == "dedicated" and not g.get("vram_gb") and len(sizes) >= 3:
            top = max(set(sizes), key=sizes.count)
            if sizes.count(top) >= 0.9 * len(sizes):
                g["vram_gb"] = top
                filled += 1
    return filled


def _tell_apart(records: list[dict]) -> None:
    """Two Notebookcheck pages can carry one name (a model with two processors): the processor is added to the names
    that collide, so a card and the assistant's "brand + name" say which."""
    seen: dict[str, list[dict]] = {}
    for rec in records:
        seen.setdefault(rec["full_name"], []).append(rec)
    for same in seen.values():
        if len(same) > 1:
            for rec in same:
                cpu = ((rec["specs"].get("cpu") or {}).get("name") or "").strip()
                if cpu:
                    short = re.sub(r"^(Intel|AMD|Qualcomm|MediaTek|Apple) ", "", cpu)
                    rec["name"] += f" ({short})"
                    rec["full_name"] += f" ({short})"


def build(
    prices_dir: Path, pages_file: Path, images_dir: Path, out_dir: Path, library_file: Path | None = None
) -> dict:
    """Write `laptops.jsonl` and the pictures into `out_dir`; returns the counts. The catalogue is the Notebookcheck
    pages that have at least one idealo product matched to them, with a price and offers; the products that are
    ambiguous, unmatched or matched to a page we did not download are not in it."""
    snap = latest_snapshot(prices_dir)
    if snap is None:
        raise FileNotFoundError(f"no snapshot with products.jsonl and matches.jsonl in {prices_dir}")
    products = {p["id"]: p for p in read_jsonl(snap / "products.jsonl")}
    pages = {d["id"]: d for d in read_jsonl(pages_file)}
    library = {d["id"]: d for d in read_jsonl(library_file)} if library_file and library_file.exists() else {}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "images").mkdir(exist_ok=True)
    for old in (out_dir / "images").glob("*.jpg"):  # pictures of an earlier build: only what this one uses stays
        old.unlink()
    by_page: dict[int, list[dict]] = {}
    counts = {"snapshot": snap.name, "products": len(products), "laptops": 0, "skus": 0, "ambiguous": 0,
              "unmatched": 0, "no_page": 0, "no_offer": 0, "picture": 0}  # fmt: skip
    for m in read_jsonl(snap / "matches.jsonl"):
        p = products.get(m["idealo_id"])
        if p is None:
            continue
        if m["status"] != "matched":
            counts[m["status"]] = counts.get(m["status"], 0) + 1
        elif m["nbc_id"] not in pages:
            counts["no_page"] += 1
        elif not (p.get("price") or {}).get("amount") or not p.get("offers"):
            counts["no_offer"] += 1
        else:
            by_page.setdefault(m["nbc_id"], []).append(sku_record(p, m))
    records = [build_record(pages[nid], by_page[nid], snap.name, library.get(nid)) for nid in sorted(by_page)]
    _tell_apart(records)
    counts["vram_filled"] = _fill_vram(records)
    with open(out_dir / "laptops.jsonl.tmp", "w", encoding="utf-8") as f:
        for rec in records:
            src = next(
                (images_dir / f"{k['id']}.jpg" for k in rec["skus"] if (images_dir / f"{k['id']}.jpg").exists()), None
            )
            if src:
                shutil.copyfile(src, out_dir / "images" / src.name)
                rec["image"] = src.name
                counts["picture"] += 1
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
            counts["laptops"] += 1
            counts["skus"] += len(rec["skus"])
    (out_dir / "laptops.jsonl.tmp").replace(out_dir / "laptops.jsonl")
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the app's dataset from Prices and Datasheets (offline).")
    ap.add_argument("--prices-dir", type=Path, default=config.PRICES_DIR, help="Prices' data/parsed/")
    ap.add_argument("--pages", type=Path, default=config.PAGES_FILE, help="Datasheets' data/parsed/pages.jsonl")
    ap.add_argument("--library", type=Path, default=config.LIBRARY_FILE, help="Datasheets' data/parsed/library.jsonl")
    ap.add_argument("--images", type=Path, default=config.IMAGES_SOURCE, help="Prices' data/images/")
    ap.add_argument("--out", type=Path, default=config.DATA_DIR, help="the app's data folder")
    args = ap.parse_args(argv)
    try:
        counts = build(args.prices_dir, args.pages, args.images, args.out, args.library)
    except FileNotFoundError as e:
        print(f"Laptop Finder build: {e}", file=sys.stderr)
        return 1
    print(json.dumps(counts, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
