"""
Parse the saved brand pages (data/listings/) into typed JSON Lines, offline:

    data/parsed/brands.jsonl    one document per brand of the brand index
    data/parsed/pages.jsonl     one document per saved listing page
    data/parsed/devices.jsonl   one document per device, any year, rumors included

The parse aims to be lossless: every piece of a listing item goes into a typed field,
and each blurb is rebuilt from the parsed fields and compared with the original, so
anything lost is reported as a warning, never silently. Only what could not be
recognized (specs.other) and free-text descriptions with no fixed structure (old
display types, camera details) are kept as text.

Every document is validated with the Pydantic models in listing_models.py (the JSON Schemas
in schema/ are generated from them); if any is invalid nothing is written. Fields the page
does not give are omitted, never null. Independent of src/scraper/discover.py, which only
does the minimal parsing its filters need. Never contacts any endpoint.

Exit status: 0 if all is well, 1 if validation failed (nothing is written) or if problems
were reported (the files are written): an unexpected or incomplete set of saved pages, a
missing provenance file, phones.tsv disagreeing with this parse. The brand counts that
differ from the index are printed as a warning and do not change it (see "Known limits" in
README.md).

    uv run python -m src.parsers.listings     # parse, validate, write, print a coverage report
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections import Counter
from html import unescape
from pathlib import Path

from pydantic import ValidationError

from .listing_models import DOCUMENTS
from .text import num, prune, split_top, squash, tidy

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
LISTINGS_DIR = DATA / "listings"
OUT_DIR = DATA / "parsed"
PHONES_TSV = DATA / "phones.tsv"  # written by `uv run python -m src.scraper discover`
BASE = "https://www.gsmarena.com/"
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
PLACEHOLDER_IMAGE = "/bigpic/smartphone.jpg"
PAGE_RE = re.compile(r"^(?P<stem>.+)-p(?P<page>\d+)\.html$")  # 'samsung-p3', 'sony-watches-p1'
ITEM_RE = re.compile(r'<li><a href="([^"]+?)\.php">(<img[^>]*>)<strong><span>(.*?)</span>', re.S)
BRAND_LINK_RE = re.compile(
    r'<a href="?([^"\s>]+)-phones-(\d+)\.php"?>([^<]+)(?:<br><span>(\d+) devices</span>)?'
)
YEARS = (2023, 2026)  # for the coverage report only


# --------------------------------------------------------------------------
# Blurb: "<Full name> [<OS>] <device word>. Announced <date>. Features <a>, <b>, ..."
# --------------------------------------------------------------------------

# The first sentence ends with the device word (names can contain ". ": "Tel.Me. T909").
# The second is optional and usually "Announced ..." / "Not announced yet", but anything
# goes ("Never", "March 31").
_REST = r"(?:\s+(?P<ann>(?!Features\b)[^.]*?)\.)?(?:\s+Features\s+(?P<feat>.*?)\.?)?\s*$"
BLURB_RES = [
    re.compile(r"^(?P<first>.*?\b(?:smartphone|phone|tablet|watch))\." + _REST, re.S),
    re.compile(r"^(?P<first>.*?)\." + _REST, re.S),
]
ANN_RE = re.compile(
    rf"Announced\s+(?:(?P<period>{'|'.join(MONTHS)}|Q[1-4]|[1-4]Q)\s+)?(?P<year>\d{{4}})"
)
DEVICE_WORDS = ("smartphone", "phone", "tablet", "watch")  # all that gsmarena uses here
OS_WORDS = ("Android", "Windows Mobile", "Symbian", "Bada OS")  # all that gsmarena uses here

NUM = r"\d+(?:\.\d+)?"
PROTECTION = (
    r"[Gg]lass|[Ss]apphire|Dragon[Tt]rail|Ceramic Shield|Schott|NEG|Panda|AGC|DT-Star|"
    r"\w*Crystal|Gorilla Armor|King Kong|Armored|[Oo]leophobic|Shatterproof|"
    r"Scratch-resistant|Nano Texture"
)
PLACEHOLDER = r"Yes|Unspecified|\(?To be (?:confirmed|disclosed)\)?"
# One feature item each, always in this order in the blurb (checked by the rebuild).
FEATURES = [
    ("display", re.compile(rf"^(?:(?P<inches>{NUM})\s*[″\"]\s*)?(?P<description>.*?)\s*display$")),
    ("chipset", re.compile(r"^(?P<name>.+?)\s+chipset$")),
    ("primary_camera", re.compile(r"^(?P<description>.+?)\s+primary camera$")),
    ("front_camera", re.compile(r"^(?P<description>.+?)\s+front camera$")),
    ("battery", re.compile(r"^(?P<mah>\d+)\s*mAh battery$")),
    ("storage", re.compile(rf"^(?P<amount>{NUM})\s*(?P<unit>KB|MB|GB|TB)\s+storage$")),
    ("ram", re.compile(rf"^(?P<amount>{NUM})\s*(?P<unit>KB|MB|GB|TB)\s+RAM$")),
    ("rugged", re.compile(r"^(?P<standard>MIL-(?:STD-\S+|SPEC \S+))\s+compliant$")),
    ("ingress", re.compile(r"^(?P<rating>IP[\dX][\dX])(?P<certified>\s+certified)?$")),
    (  # screen glass / coatings, or a placeholder when none is named
        "protection",
        re.compile(rf"^(?P<name>.*\b(?:{PROTECTION})\b.*|(?P<placeholder>{PLACEHOLDER}))$"),
    ),
]
SPEC_ORDER = [k for k, _ in FEATURES]
# Items whose description can itself contain ", " without parentheses, e.g.
# "TFT, 65K colors display", "Dual: 13 MP, AF + 2 MP primary camera", "MT8167D, MT8735D chipset"
FREE_TEXT = {"display", "chipset", "primary_camera", "front_camera"}
UNIT_MB = {"KB": 1 / 1024, "MB": 1, "GB": 1024, "TB": 1024 * 1024}

# Old displays are described in words: "TFT resistive touchscreen, 65K colors"
DISPLAY_TECH = re.compile(r"^(IPS LCD|AMOLED|OLED|TFT|CSTN|FSTN|STN|UFB|UFS|TFD|CGS|GFC|LCD)\b")
DISPLAY_COLORS = {
    "256": 256,
    "4096": 4096,
    "4K": 4096,
    "32K": 32768,
    "64K": 65536,
    "65K": 65536,
    "256K": 262144,
    "16M": 16777216,
}

# Chipset vendor from the chipset name (prefix rules, first match wins)
VENDORS = [
    ("Qualcomm", r"Snapdragon|Qualcomm|Dragonwing|MSM|QSC|ESM|ESC|APQ|QCM|QCS|SDM|SM\d|SW\d"),
    ("MediaTek", r"Dimensity|Helio|Kompanio|MediaTek|MTK?\s?\d"),
    ("Unisoc", r"Unisoc|Spreadtrum|SC\d|Tiger"),
    ("HiSilicon", r"Kirin|Huawei|HiSilicon|Hi\d"),
    ("Samsung", r"Exynos|Hummingbird|Samsung|S5P"),
    ("Apple", r"Apple"),
    ("Google", r"Google"),
    ("Xiaomi", r"XRing|Xiaomi"),
    ("Texas Instruments", r"TI\b|OMAP"),
    ("Nvidia", r"Nvidia|Tegra"),
    ("Intel", r"Intel"),
    ("Rockchip", r"Rockchip|Rochip|RK\d"),
    ("Broadcom", r"Broadcom|BCM"),
    ("Marvell", r"Marvell|PXA"),
    ("Allwinner", r"Allwinner"),
    ("ST-Ericsson", r"NovaThor|ST-Ericsson|ST Ericsson|U\d{4}"),
    ("STMicroelectronics", r"STM\b"),
    ("RDA", r"RDA\b"),
    ("Nordic", r"nRF\d"),
    ("JLQ", r"JLQ\b"),
    ("Leadcore", r"Leadcore"),
    ("LG", r"LG\b"),
    ("VIA", r"VIA\b"),
    ("Realtek", r"Realtek"),
    ("Infineon", r"Infineon"),
]
VENDOR_RES = [(v, re.compile(rf"^(?:{p})", re.I)) for v, p in VENDORS]


def match_feature(item: str) -> dict | None:
    """{'kind': ..., <named groups>} for the first feature pattern that matches."""
    for kind, rx in FEATURES:
        m = rx.match(item)
        if m:
            return {"kind": kind, **m.groupdict()}
    return None


def split_features(feat: str) -> list[tuple[dict | None, str]]:
    """(match or None, item text) per feature item. Unrecognized pieces are the start
    of the next item when that one is free text."""
    tokens, out, i = (split_top(feat) if feat else []), [], 0
    while i < len(tokens):
        j, hit = i, match_feature(tokens[i])
        if hit is None:
            k = next((k for k in range(i + 1, len(tokens)) if match_feature(tokens[k])), None)
            if k is not None and match_feature(tokens[k])["kind"] in FREE_TEXT:
                j, hit = k, match_feature(", ".join(tokens[i : k + 1]))
        out.append((hit, ", ".join(tokens[i : j + 1])))
        i = j + 1
    return out


def parse_display(hit: dict, warnings: list) -> dict:
    """Modern displays give only the size ('6.7″ display'); old ones a description."""
    desc = squash(hit["description"]) or None
    d = {"inches": num(hit["inches"]) if hit["inches"] else None, "description": desc}
    if desc is None:
        return d
    tech = DISPLAY_TECH.match(desc)
    d["technology"] = tech.group(1) if tech else None
    colors = re.search(r"\b(\d+[KkM]?)\s+[Cc]olou?rs\b", desc)
    if colors:
        d["colors"] = DISPLAY_COLORS.get(colors.group(1).upper())
        if d["colors"] is None:
            warnings.append(f"display: unknown color count {colors.group(1)!r}")
    low = desc.lower()
    if re.search(r"\bmono(chrome)?\b", low):
        d["color_mode"] = "monochrome"
    elif re.search(r"gr[ae]yscale", low):
        d["color_mode"] = "grayscale"
    elif d.get("colors") or re.search(r"\bcolou?r", low):
        d["color_mode"] = "color"
    shades = re.search(r"(\d+)\s+shades", desc)
    d["shades"] = int(shades.group(1)) if shades else None
    if re.search(r"tou?chscreen", low):  # "tochscreen": gsmarena typo
        d["touchscreen"] = True
        d["touchscreen_type"] = "resistive" if "resistive" in low else None
    return d


def chipset_vendor(name: str) -> str | None:
    """'Snapdragon 8 Elite' -> 'Qualcomm'."""
    return next((v for v, rx in VENDOR_RES if rx.match(name)), None)


def parse_camera(hit: dict, _warnings: list) -> dict:
    """'Dual: 13 MP (f/2.0) + 2 MP' -> mp 13 and the description."""
    desc = hit["description"]
    mp = re.search(rf"({NUM})\s*MP", desc)
    mp = num(mp.group(1)) if mp else None
    return {"mp": mp, "description": None if desc == f"{mp} MP" else desc}


def parse_size(hit: dict, _warnings: list) -> dict:
    """'256 GB storage' -> amount, unit, MB."""
    amount = num(hit["amount"])
    return {"amount": amount, "unit": hit["unit"], "mb": tidy(amount * UNIT_MB[hit["unit"]])}


def parse_protection(hit: dict, _warnings: list) -> dict:
    """Glass name, or the placeholder text gsmarena uses when none is named."""
    return {
        "name": hit["name"] or hit["placeholder"],
        "placeholder": hit["placeholder"] is not None,
    }


PARSERS = {
    "display": parse_display,
    "chipset": lambda h, _: {"name": h["name"], "vendor": chipset_vendor(h["name"])},
    "primary_camera": parse_camera,
    "front_camera": parse_camera,
    "battery": lambda h, _: {"mah": int(h["mah"])},
    "storage": parse_size,
    "ram": parse_size,
    "rugged": lambda h, _: {"standard": h["standard"]},
    "ingress": lambda h, _: {"rating": h["rating"], "certified": bool(h["certified"])},
    "protection": parse_protection,
}


def display_text(f: dict) -> str:
    """Rebuild a display item."""
    size = f"{f['inches']}″" if f["inches"] is not None else ""
    return squash(f"{size} {f['description'] or ''} display")


TEXTS = {  # rebuild a feature item's text from its typed fields
    "display": display_text,
    "chipset": lambda f: f"{f['name']} chipset",
    "primary_camera": lambda f: f"{f['description'] or str(f['mp']) + ' MP'} primary camera",
    "front_camera": lambda f: f"{f['description'] or str(f['mp']) + ' MP'} front camera",
    "battery": lambda f: f"{f['mah']} mAh battery",
    "storage": lambda f: f"{f['amount']} {f['unit']} storage",
    "ram": lambda f: f"{f['amount']} {f['unit']} RAM",
    "rugged": lambda f: f"{f['standard']} compliant",
    "ingress": lambda f: f"{f['rating']} certified" if f["certified"] else f["rating"],
    "protection": lambda f: f["name"],
}


def spec_texts(specs: dict) -> list[str]:
    """Rebuild the feature items' text from the typed specs, in blurb order."""
    out = []
    for k in SPEC_ORDER:
        v = specs[k]
        out += [TEXTS[k](f) for f in (v if k == "ingress" else [v] if v is not None else [])]
    return out + specs["other"]


def parse_first_sentence(first: str, warnings: list) -> dict:
    """'Acer Iconia Duo S14 Android tablet' -> full name, OS, device word. The name
    under the picture is often shortened ('iPhone Air' for 'Apple iPhone 17 Air')."""
    first = squash(first)
    word = next((w for w in DEVICE_WORDS if first.endswith(" " + w)), None)
    if word is None:
        warnings.append(f"blurb_type: unrecognized first sentence {first!r}")
        return {"full_name": first, "os": None, "blurb_type": None}
    rest = first[: -len(word)].strip()
    if rest.endswith(" feature"):  # never seen; would need a new device word
        warnings.append(f"blurb_type: unexpected 'feature {word}'")
    os_ = next((o for o in OS_WORDS if rest.endswith(" " + o)), None)
    full_name = rest[: -len(os_)].strip() if os_ else rest
    return {"full_name": full_name, "os": os_, "blurb_type": word}


def parse_announcement(ann: str | None) -> dict:
    """The blurb's second sentence -> status and date parts."""
    out = {"status": "missing"}
    if ann is None:
        return out
    ann = squash(ann)
    m = ANN_RE.fullmatch(ann)
    if m:
        period = m.group("period")
        q = re.fullmatch(r"Q([1-4])|([1-4])Q", period or "")
        out.update(status="announced", year=int(m.group("year")))
        if period in MONTHS:
            out.update(
                precision="month", month=MONTHS[period], quarter=(MONTHS[period] - 1) // 3 + 1
            )
        elif q:
            out.update(precision="quarter", quarter=int(q.group(1) or q.group(2)))
            if period.endswith("Q"):
                out["text"] = ann  # rare "4Q 2001" spelling, kept to rebuild it exactly
        else:
            out["precision"] = "year"
    elif ann == "Not officially announced yet":
        out["status"] = "not_officially_announced"
    elif ann == "Not announced yet":
        out["status"] = "not_announced"
    else:
        out.update(status="other", text=ann)
    return out


def announcement_text(a: dict) -> str | None:
    """Rebuild the blurb's second sentence."""
    if a.get("text") or a["status"] == "missing":  # 'other' (and 4Q 2001) keep their text
        return a.get("text")
    if a["status"] == "not_officially_announced":
        return "Not officially announced yet"
    if a["status"] == "not_announced":
        return "Not announced yet"
    names = {v: k for k, v in MONTHS.items()}
    period = names.get(a.get("month")) or (f"Q{a['quarter']}" if a.get("quarter") else None)
    return f"Announced {period + ' ' if period else ''}{a['year']}"


def parse_specs(feat: str | None, warnings: list) -> dict:
    """The 'Features ...' list -> one field per item kind."""
    specs = {k: None for k in SPEC_ORDER}
    specs.update(ingress=[], other=[])
    for hit, item in split_features(feat or ""):
        kind = hit["kind"] if hit else None
        if kind is None:
            specs["other"].append(item)
        elif kind == "ingress":
            specs["ingress"].append(PARSERS[kind](hit, warnings))
        elif specs[kind] is not None:
            specs["other"].append(item)
            warnings.append(f"features: second {kind} {item!r}")
        else:
            specs[kind] = PARSERS[kind](hit, warnings)
    if specs["other"]:
        warnings.append(f"features: unrecognized {specs['other']}")
    return specs


def parse_blurb(blurb: str | None) -> tuple[dict, list[str]]:
    """-> ({full_name, os, blurb_type, announcement, specs}, warnings)."""
    warnings: list[str] = []
    out = {"full_name": None, "os": None, "blurb_type": None}
    out.update(announcement=parse_announcement(None), specs=parse_specs(None, []))
    if blurb is None or not blurb.strip():
        return out, ["blurb: missing"]
    m = next((m for rx in BLURB_RES if (m := rx.match(blurb))), None)
    if not m:
        out["specs"]["other"].append(blurb)
        return out, ["blurb: unrecognized structure"]
    out.update(parse_first_sentence(m.group("first"), warnings))
    out["announcement"] = ann = parse_announcement(m.group("ann"))
    if ann["status"] == "other":
        warnings.append(f"announcement: unrecognized {ann['text']!r}")
    out["specs"] = parse_specs(m.group("feat"), warnings)
    # lossless check: rebuild the whole blurb from the typed fields
    parts = [" ".join(x for x in (out["full_name"], out["os"], out["blurb_type"]) if x) + "."]
    if announcement_text(ann):
        parts.append(announcement_text(ann) + ".")
    if m.group("feat") is not None:
        parts.append(f"Features {', '.join(spec_texts(out['specs']))}.")
    if squash(" ".join(parts)).rstrip(".") != squash(blurb).rstrip("."):
        warnings.append(f"lossless: blurb not rebuilt exactly: {' '.join(parts)!r}")
    return out, warnings


def derived_kind(blurb_type: str | None, name: str) -> tuple[str, str]:
    """(phone|tablet|watch, reason). Some watches are described as phones ('Huawei Watch
    Fit 4 phone'), so a device named '... Watch ...' or '... Band ...' is a watch."""
    if blurb_type == "tablet":
        return "tablet", "blurb"
    if blurb_type == "watch":
        return "watch", "blurb"
    if re.search(r"\b(watch|band)\b", name, re.I):
        return "watch", "name"
    return ("phone", "blurb") if blurb_type else ("phone", "default")


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------


def load(f: Path) -> tuple[str, dict, list[str]]:
    """A saved page's text, its provenance sidecar ({} if it is missing or unreadable) and
    the problems found reading them."""
    meta_f = f.with_suffix(".json")
    meta, problems = {}, []
    try:
        meta = json.loads(meta_f.read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        meta = {}
        logger.warning("%s: provenance file %s missing or unreadable: %s", f.name, meta_f.name, e)
        problems.append(f"{f.name}: provenance file {meta_f.name} missing or unreadable ({e})")
    return f.read_bytes().decode("utf-8", errors="replace"), meta, problems


def source(f: Path, meta: dict) -> dict:
    """Provenance fields of a saved page."""
    return {
        "file": f"listings/{f.name}",
        "sha256": meta.get("sha256"),
        "downloaded_at": meta.get("downloaded_at"),
    }


def parse_brand_index() -> tuple[list[dict], list[str]]:
    """Brands of the brand index table, with their site-menu link when there is one;
    and problems (a menu brand missing from the table would be lost)."""
    f = LISTINGS_DIR / "makers.html"
    html, meta, problems = load(f)
    start = html.find('class="st-text"')
    end = html.find("</table>", start)
    if start < 0 or end < 0:
        raise SystemExit(f"{f}: brand table not found")
    table = html[start:end]
    menu = {}
    for slug, bid, name, _ in BRAND_LINK_RE.findall(html[:start] + html[end:]):
        menu.setdefault(int(bid), {"slug": unescape(slug), "name": squash(unescape(name))})
    brands = []
    for pos, (slug, bid, name, count) in enumerate(BRAND_LINK_RE.findall(table), 1):
        brands.append(
            {
                "_schema": "gsmarena.brand/2",
                "id": int(bid),
                "slug": unescape(slug),
                "name": squash(unescape(name)),
                "listing_url": f"{BASE}{unescape(slug)}-phones-{bid}.php",
                "devices_declared": int(count) if count else None,  # None: the menu only
                "position": pos,
                "menu": menu.get(int(bid)),
                "source": source(f, meta),
            }
        )
    in_table = {b["id"] for b in brands}
    problems += [
        f"brand {m['name']} ({bid}) is in the menu but not in the table"
        for bid, m in menu.items()
        if bid not in in_table
    ]
    return brands, problems


def count_list_items(html: str) -> int:
    """<li> elements in the page's device list (to catch items parse_items would skip)."""
    m = re.search(r'class="makers">\s*<ul>(.*?)</ul>', html, re.S)
    return len(re.findall(r"<li>", m.group(1))) if m else 0


def parse_items(html: str) -> list[tuple[str, str | None, str | None, str]]:
    """(slug, blurb, image URL, name HTML) per device of a listing page."""
    out = []
    for m in ITEM_RE.finditer(html):
        slug, img, name = m.groups()
        title = re.search(r'title="([^"]*)"', img)
        src = re.search(r'src=["\']?([^"\'\s>]+)', img)
        out.append(
            (
                unescape(slug),
                unescape(title.group(1)) if title else None,
                unescape(src.group(1)) if src else None,
                name,
            )
        )
    return out


def device_doc(brand: dict, slug: str, blurb: str | None, img: str | None, name_html: str) -> dict:
    """A device document (with nulls; pruned before validation)."""
    parsed, warnings = parse_blurb(blurb)
    name = squash(unescape(re.sub(r"<[^>]+>", " ", name_html)))
    kind, reason = derived_kind(parsed["blurb_type"], name)
    gid = re.search(r"-(\d+)$", slug)
    return {
        "_schema": "gsmarena.listing-device/4",
        "slug": slug,
        "gsmarena_id": int(gid.group(1)) if gid else None,
        "url": f"{BASE}{slug}.php",
        "brand_id": brand["id"],
        "brand": brand["name"],
        "name": name,
        "full_name": parsed["full_name"],
        "image_url": img,
        "image_is_placeholder": bool(img and PLACEHOLDER_IMAGE in img),
        "os": parsed["os"],
        "blurb_type": parsed["blurb_type"],
        "announcement": parsed["announcement"],
        "specs": parsed["specs"],
        "derived": {"kind": kind, "kind_reason": reason, "in_smartwatch_filter": None},
        "occurrences": [],
        "warnings": warnings,
    }


def listing_files(brands: list[dict]) -> tuple[list[dict], list[str]]:
    """Saved listing pages ({brand, watches, page, file}) in brand/page order, and the
    names of unexpected files."""
    by_slug = {b["slug"]: b for b in brands}
    files, problems = [], []
    for f in LISTINGS_DIR.glob("*.html"):
        pm = PAGE_RE.match(f.name)
        if f.name == "makers.html":
            continue
        stem = pm["stem"] if pm else ""
        if stem in by_slug:  # a brand's own page (also for a brand whose slug ends in -watches)
            brand, watches = by_slug[stem], False
        elif stem.endswith("-watches") and stem.removesuffix("-watches") in by_slug:
            brand, watches = by_slug[stem.removesuffix("-watches")], True
        else:
            problems.append(f"unexpected file {f.name}")
            continue
        files.append({"brand": brand, "watches": watches, "page": int(pm["page"]), "file": f})
    files.sort(key=lambda x: (x["brand"]["slug"], x["watches"], x["page"]))
    return files, problems


def page_doc(entry: dict, html: str, meta: dict, items: list) -> dict:
    """A listing page document."""
    nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
    nav_pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
    return {
        "_schema": "gsmarena.listing-page/1",
        "url": meta.get("url"),
        "brand_id": entry["brand"]["id"],
        "listing": "watches" if entry["watches"] else "brand",
        "page": entry["page"],
        "nav_max_page": max(nav_pages, default=None),
        "device_count": len(items),
        **source(entry["file"], meta),
    }


def apply_watch_filter(devices: dict[str, dict], watch_sets: dict[int, set[str]]) -> list[str]:
    """Mark devices on their brand's smartwatch filter; plain phones there are watches.
    -> problems (filter devices that are on no brand page would be lost)."""
    lost = sorted(set().union(*watch_sets.values()) - set(devices)) if watch_sets else []
    elsewhere = [
        f"{slug} is on the smartwatch filter of brand {bid} but on another brand's page"
        for bid, ws in watch_sets.items()
        for slug in sorted(ws)
        if slug in devices and devices[slug]["brand_id"] != bid
    ]
    for d in devices.values():
        ws = watch_sets.get(d["brand_id"])
        if ws is not None:
            d["derived"]["in_smartwatch_filter"] = d["slug"] in ws
            if d["slug"] in ws and d["derived"]["kind"] == "phone":
                d["derived"].update(kind="watch", kind_reason="smartwatch_filter")
    return elsewhere + [
        f"{slug} is on a smartwatch filter page but on no brand page" for slug in lost
    ]


def parse_listings(brands: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """-> (page documents, device documents, problems)."""
    files, problems = listing_files(brands)
    pages, devices, watch_sets = [], {}, {}
    for entry in files:
        html, meta, more = load(entry["file"])
        problems += more
        items = parse_items(html)
        if len(items) != count_list_items(html):
            problems.append(
                f"{entry['file'].name}: {count_list_items(html)} list items, {len(items)} parsed"
            )
        pages.append(page_doc(entry, html, meta, items))
        if entry["watches"]:
            watch_sets.setdefault(entry["brand"]["id"], set()).update(i[0] for i in items)
            continue
        for pos, (slug, *item) in enumerate(items, 1):
            if slug not in devices:
                devices[slug] = device_doc(entry["brand"], slug, *item)
            elif devices[slug]["brand_id"] != entry["brand"]["id"]:
                problems.append(
                    f"{slug} is on the pages of two brands: {devices[slug]['brand']} and "
                    f"{entry['brand']['name']} (kept under the first)"
                )
            devices[slug]["occurrences"].append(
                {"file": f"listings/{entry['file'].name}", "page": entry["page"], "position": pos}
            )
    problems += apply_watch_filter(devices, watch_sets)
    return pages, list(devices.values()), problems


# --------------------------------------------------------------------------
# Validation, output, report
# --------------------------------------------------------------------------

FLAGS = {"image_is_placeholder", "placeholder", "certified", "touchscreen"}  # only when true


def validate(out: dict[str, list[dict]]) -> tuple[dict[str, list[dict]], list[str]]:
    """Validate every document with its Pydantic model (it must survive the model
    unchanged) and the cross-file brand references. -> (documents as dumped by the
    models, in schema field order; error messages)."""
    valid, errors = {}, []
    for name, docs in out.items():
        model = DOCUMENTS[name][1]
        valid[name] = []
        for doc in docs:
            key = doc.get("slug") or doc.get("file") or doc.get("id")
            try:
                dumped = model.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
            except ValidationError as e:
                logger.debug("%s %s: validation failed", name, key)
                errors.append(f"{name} {key}: {e}")
                continue
            if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
                errors.append(f"{name} {key}: changed by the model (types coerced?)")
                continue
            valid[name].append(dumped)
    brands = {b["id"]: b["name"] for b in out["brands"]}
    for name in ("pages", "devices"):
        for doc in out[name]:
            key = doc.get("slug") or doc["file"]
            if doc["brand_id"] not in brands:
                errors.append(f"{name} {key}: brand_id not in brands")
            elif "brand" in doc and doc["brand"] != brands[doc["brand_id"]]:
                errors.append(f"{name} {key}: brand does not match brands")
    return valid, errors


def write(out: dict[str, list[dict]]):
    """Write each collection atomically."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    parts = {name: OUT_DIR / f"{name}.jsonl.part" for name in out}
    try:
        for name, docs in out.items():  # every file is complete before the first is replaced
            with parts[name].open("w", encoding="utf-8") as fh:
                for d in docs:
                    fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        for name, tmp in parts.items():
            tmp.replace(OUT_DIR / f"{name}.jsonl")
    finally:
        for tmp in parts.values():  # what is left of a failed write
            tmp.unlink(missing_ok=True)


def get(d: dict, path: str):
    """d['a']['b'] for 'a.b', None if absent."""
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


COVERAGE = [
    "full_name",
    "os",
    "blurb_type",
    "image_url",
    "announcement.year",
    "announcement.month",
    "specs.display",
    "specs.display.inches",
    "specs.chipset",
    "specs.chipset.vendor",
    "specs.primary_camera",
    "specs.front_camera",
    "specs.battery",
    "specs.storage",
    "specs.ram",
    "specs.protection",
    "specs.rugged",
    "specs.ingress",
]


def coverage(devs: list[dict]) -> dict[str, float]:
    """Share of devices with each field present."""
    n = len(devs) or 1
    return {k: 100 * sum(get(d, k) is not None for d in devs) / n for k in COVERAGE}


def check_against_tsv(devices: list[dict]) -> list[str]:
    """The scraper (discover.py) classifies devices with its own minimal parse: check that
    phones.tsv agrees with this parse on kind and announcement year, so the two can't drift."""
    if not PHONES_TSV.exists():
        return []
    lines = [ln for ln in PHONES_TSV.read_text(encoding="utf-8").split("\n") if ln]
    if not lines:
        return []
    header = lines[0].split("\t")
    rows = [dict(zip(header, ln.split("\t"))) for ln in lines[1:]]
    by_slug = {d["slug"]: d for d in devices}
    problems = []
    for r in rows:
        if not all(k in r for k in ("slug", "kind", "announced")):
            problems.append(f"phones.tsv: a row is incomplete: {r}")
            continue
        d = by_slug.get(r["slug"])
        if d is None:
            problems.append(f"phones.tsv: {r['slug']} is not on the parsed brand pages")
        elif d["derived"]["kind"] != r["kind"]:
            problems.append(
                f"phones.tsv: {r['slug']} is a {r['kind']}, parsed as {d['derived']['kind']}"
            )
        elif str(get(d, "announcement.year")) != r["announced"].split(" ")[0]:
            problems.append(
                f"phones.tsv: {r['slug']} announced {r['announced']!r}, parsed otherwise"
            )
    return problems


def check_pages(pages: list[dict], brands: list[dict]) -> list[str]:
    """Problems with the set of saved pages: for each brand (and each smartwatch filter) the
    pages must be 1..N with no gap, N being at least what the page bar links to."""
    names = {b["id"]: b["name"] for b in brands}
    by_listing: dict[tuple[int, str], list[dict]] = {}
    for p in pages:
        by_listing.setdefault((p["brand_id"], p["listing"]), []).append(p)
    problems = []
    for (bid, listing), group in sorted(by_listing.items()):
        have = {p["page"] for p in group}
        top = max(have | {p.get("nav_max_page") or 0 for p in group})
        missing = [n for n in range(1, top + 1) if n not in have]
        if missing:
            problems.append(f"{names.get(bid, bid)} ({listing}): pages {missing} are not saved")
    return problems


def report_counts(out: dict[str, list[dict]]):
    """Devices read per brand against the index count, and parser warnings."""
    devs = out["devices"]
    read = Counter(d["brand_id"] for d in devs)
    short = [
        f"{b['name']} {read[b['id']]}/{b['devices_declared']}"
        for b in out["brands"]
        if read[b["id"]] != b["devices_declared"]
    ]
    print(
        f"warning: brands whose devices differ from the index count: {', '.join(short) or 'none'}"
    )
    w = Counter(x.split(":")[0] for d in devs for x in d.get("warnings", []))
    print(f"devices with warnings: {sum('warnings' in d for d in devs)}", dict(w))
    for d in devs:
        for x in d.get("warnings", []):
            print(f"  {d['slug']}: {x}")


def report_coverage(devs: list[dict]):
    """Per-field coverage: all devices, the year range, phones in the year range."""
    in_range = [d for d in devs if YEARS[0] <= (get(d, "announcement.year") or 0) <= YEARS[1]]
    phones = [d for d in in_range if d["derived"]["kind"] == "phone"]
    span = f"{YEARS[0]}-{YEARS[1]}"
    cols = [
        ("all", coverage(devs)),
        (span, coverage(in_range)),
        (f"{span} phones", coverage(phones)),
    ]
    print(f"\ncoverage % (devices: all {len(devs)}, {span} {len(in_range)}, phones {len(phones)})")
    print(f"  {'field':26}" + "".join(f"{c:>20}" for c, _ in cols))
    for k in COVERAGE:
        print(f"  {k:26}" + "".join(f"{v[k]:19.1f}{'*' if v[k] >= 90 else ' '}" for _, v in cols))
    print("  (* = 90% or more)")


def report_free_text(devs: list[dict]):
    """What the old-display descriptions and the chipset names hold."""
    old = [x for d in devs if "description" in (x := get(d, "specs.display") or {})]
    typed = ("technology", "colors", "color_mode", "shades", "touchscreen", "touchscreen_type")
    print(
        f"\ndisplays described in words: {len(old)}; typed: "
        + ", ".join(f"{k} {sum(k in x for x in old)}" for k in typed)
    )
    untyped = Counter(x["description"] for x in old if not any(k in x for k in typed))
    print("  with nothing typed:", untyped.most_common())
    chips = [c for d in devs if (c := get(d, "specs.chipset"))]
    print(f"chipset vendors: {dict(Counter(c.get('vendor') for c in chips).most_common())}")
    print("  no vendor:", Counter(c["name"] for c in chips if "vendor" not in c).most_common(40))


def report(out: dict[str, list[dict]]):
    """Everything worth checking after a parse."""
    report_counts(out)
    report_coverage(out["devices"])
    report_free_text(out["devices"])


def main() -> int:
    """Parse, validate, write, report."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    brands, problems = parse_brand_index()
    pages, devices, more = parse_listings(brands)
    problems += more
    out = {"brands": brands, "pages": pages, "devices": devices}
    out = {k: [prune(d, FLAGS) for d in docs] for k, docs in out.items()}
    for device in out["devices"]:
        device.setdefault("specs", {})  # required by the model, but prune drops an empty one
    problems += check_pages(out["pages"], out["brands"]) + check_against_tsv(out["devices"])
    print(f"brands {len(out['brands'])}, pages {len(out['pages'])}, devices {len(out['devices'])}")
    for p in problems:
        print("problem:", p)
    out, errors = validate(out)
    print(f"validation errors (Pydantic models): {len(errors)}")
    for e in errors[:20]:
        print("  ", e)
    if errors:
        print("nothing written")
        return 1
    write(out)
    logger.info(
        "wrote %d brands, %d pages, %d devices to %s",
        len(out["brands"]),
        len(out["pages"]),
        len(out["devices"]),
        OUT_DIR,
    )
    print(f"written to {OUT_DIR.relative_to(ROOT)}/")
    report(out)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
