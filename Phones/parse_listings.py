#!/usr/bin/env python3
"""
Parse the saved discovery pages (data/listings/) into typed JSON Lines, offline:

    data/parsed/brands.jsonl    one document per brand of the brand index
    data/parsed/pages.jsonl     one document per saved listing page
    data/parsed/devices.jsonl   one document per device, any year, rumors included

Fields the listing does not give are omitted, never null; flags (placeholder,
certified) appear only when true. A field that is present always has the same type. Nothing is kept as raw
text except what could not be recognized (specs.other) and free-text descriptions
that have no fixed structure (old display types, camera details). Each blurb is
rebuilt from the parsed fields and compared with the original, so a parse that loses
something is reported as a warning, never silently. Output is checked against
schema/*.schema.json. Never contacts any endpoint.

    python3 parse_listings.py           # parse, validate, print a coverage report
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from html import unescape
from pathlib import Path

from scrape import BASE, LISTINGS_DIR, DATA, MONTHS, brands_from_index, classify, text, valid_slug

OUT_DIR = DATA / "parsed"
SCHEMA_DIR = Path(__file__).resolve().parent / "schema"
PLACEHOLDER_IMAGE = "/bigpic/smartphone.jpg"
PAGE_RE = re.compile(r"^(?P<brand>.+?)-(?P<listing>watches-)?p(?P<page>\d+)\.html$")
ITEM_RE = re.compile(r'<li><a href="([^"]+?)\.php">(<img[^>]*>)<strong><span>(.*?)</span>', re.S)
YEARS = (2023, 2026)          # for the coverage report only


# --------------------------------------------------------------------------
# Blurb: "<Full name> [<OS>] <device word>. Announced <date>. Features <a>, <b>, ..."
# --------------------------------------------------------------------------

# The first sentence ends with the device word (names can contain ". ": "Tel.Me. T909").
# The second is optional and usually "Announced ..." / "Not announced yet", but anything
# goes ("Never", "March 31").
_REST = r"(?:\s+(?P<ann>(?!Features\b)[^.]*?)\.)?(?:\s+Features\s+(?P<feat>.*?)\.?)?\s*$"
BLURB_RES = [re.compile(r"^(?P<first>.*?\b(?:smartphone|phone|tablet|watch))\." + _REST, re.S),
             re.compile(r"^(?P<first>.*?)\." + _REST, re.S)]
ANN_RE = re.compile(r"Announced\s+(?:(?P<period>[A-Z][a-z]{2}|Q[1-4]|[1-4]Q)\s+)?(?P<year>\d{4})")
DEVICE_WORDS = ("smartphone", "phone", "tablet", "watch")       # all that gsmarena uses here
OS_WORDS = ("Android", "Windows Mobile", "Symbian", "Bada OS")   # all that gsmarena uses here

NUM = r"\d+(?:\.\d+)?"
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
    ("protection", re.compile(   # screen glass / coatings, or a placeholder for none named
        r"^(?P<name>.*\b(?:[Gg]lass|[Ss]apphire|Dragon[Tt]rail|Ceramic Shield|Schott|NEG|Panda|"
        r"AGC|DT-Star|\w*Crystal|Gorilla Armor|King Kong|Armored|[Oo]leophobic|Shatterproof|"
        r"Scratch-resistant|Nano Texture)\b.*|(?P<placeholder>Yes|Unspecified|\(?To be (?:confirmed|disclosed)\)?))$")),
]
SPEC_ORDER = [k for k, _ in FEATURES]
# Items whose description can itself contain ", " without parentheses, e.g.
# "TFT, 65K colors display", "Dual: 13 MP, AF + 2 MP primary camera", "MT8167D, MT8735D chipset"
FREE_TEXT = {"display", "chipset", "primary_camera", "front_camera"}
UNIT_MB = {"KB": 1 / 1024, "MB": 1, "GB": 1024, "TB": 1024 * 1024}

# Old displays are described in words: "TFT resistive touchscreen, 65K colors"
DISPLAY_TECH = re.compile(r"^(IPS LCD|AMOLED|OLED|TFT|CSTN|FSTN|STN|UFB|UFS|TFD|CGS|GFC|LCD)\b")
DISPLAY_COLORS = {"256": 256, "4096": 4096, "4K": 4096, "32K": 32768, "64K": 65536, "65K": 65536,
                  "256K": 262144, "16M": 16777216}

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


def num(s: str) -> int | float:
    return float(s) if "." in s else int(s)


def tidy(n: float) -> int | float:
    return int(n) if n == int(n) else round(n, 6)


def split_top(s: str) -> list[str]:
    """Split on ", " outside parentheses: 'Dual: 13 MP (f/2.0, 26mm) primary camera'
    stays one item. An unclosed parenthesis (gsmarena typos) falls back to a plain split."""
    out, depth, cur = [], 0, []
    for part in s.split(", "):
        cur.append(part)
        depth += part.count("(") - part.count(")")
        if depth <= 0:
            out.append(", ".join(cur))
            cur, depth = [], 0
    return out + cur


def match_feature(item: str) -> dict | None:
    for kind, rx in FEATURES:
        m = rx.match(item)
        if m:
            return {"kind": kind, **m.groupdict()}
    return None


def split_features(feat: str) -> list[tuple[dict | None, str]]:
    """(match or None, item text) per feature item. Unrecognized pieces are the start
    of the next item when that one is free text."""
    tokens, out, i = split_top(feat), [], 0
    while i < len(tokens):
        j, hit = i, match_feature(tokens[i])
        if hit is None:
            k = next((k for k in range(i + 1, len(tokens)) if match_feature(tokens[k])), None)
            if k is not None and match_feature(tokens[k])["kind"] in FREE_TEXT:
                j, hit = k, match_feature(", ".join(tokens[i:k + 1]))
        out.append((hit, ", ".join(tokens[i:j + 1])))
        i = j + 1
    return out


def parse_display(hit: dict, warnings: list) -> dict:
    """Modern displays give only the size ('6.7″ display'); old ones a description."""
    desc = " ".join(hit["description"].split()) or None
    d = {"inches": num(hit["inches"]) if hit["inches"] else None, "technology": None,
         "colors": None, "color_mode": None, "shades": None, "touchscreen": None,
         "touchscreen_type": None,
         "description": desc}
    if desc is None:
        return d
    t = DISPLAY_TECH.match(desc)
    d["technology"] = t.group(1) if t else None
    c = re.search(r"\b(\d+[KkM]?)\s+[Cc]olou?rs\b", desc)
    if c:
        key = c.group(1).upper()
        d["colors"] = DISPLAY_COLORS.get(key)
        if d["colors"] is None:
            warnings.append(f"display: unknown color count {c.group(1)!r}")
    low = desc.lower()
    d["color_mode"] = ("monochrome" if re.search(r"\bmono(chrome)?\b", low) else
                       "grayscale" if re.search(r"gr[ae]yscale", low) else
                       "color" if d["colors"] or re.search(r"\bcolou?r", low) else None)
    s = re.search(r"(\d+)\s+shades", desc)
    d["shades"] = int(s.group(1)) if s else None
    if re.search(r"tou?chscreen", low):
        d["touchscreen"] = True
        d["touchscreen_type"] = "resistive" if "resistive" in low else None
    return d


def chipset_vendor(name: str) -> str | None:
    return next((v for v, rx in VENDOR_RES if rx.match(name)), None)


def typed_feature(hit: dict, warnings: list) -> dict | list:
    k = hit["kind"]
    if k == "display":
        return parse_display(hit, warnings)
    if k == "chipset":
        return {"name": hit["name"], "vendor": chipset_vendor(hit["name"])}
    if k in ("primary_camera", "front_camera"):
        desc = hit["description"]
        mp = re.search(rf"({NUM})\s*MP", desc)
        mp = num(mp.group(1)) if mp else None
        return {"mp": mp, "description": None if desc == f"{mp} MP" else desc}
    if k == "battery":
        return {"mah": int(hit["mah"])}
    if k in ("storage", "ram"):
        amount = num(hit["amount"])
        return {"amount": amount, "unit": hit["unit"], "mb": tidy(amount * UNIT_MB[hit["unit"]])}
    if k == "rugged":
        return {"standard": hit["standard"]}
    if k == "ingress":
        return {"rating": hit["rating"], "certified": bool(hit["certified"])}
    return {"name": hit["name"] or hit["placeholder"],              # protection
            "placeholder": hit["placeholder"] is not None}


def empty_specs() -> dict:
    s = {k: None for k in SPEC_ORDER}
    s.update(ingress=[], other=[])
    return s


def spec_texts(specs: dict) -> list[str]:
    """Rebuild the feature items' text from the typed specs, in blurb order."""
    out = []
    for k in SPEC_ORDER:
        v = specs[k]
        for f in (v if k == "ingress" else [v] if v is not None else []):
            if k == "display":
                out.append(f"{f['description']} display" if f["description"] is not None
                           else f"{f['inches']}″ display" if f["inches"] is not None else "display")
                if f["description"] is not None and f["inches"] is not None:
                    out[-1] = f"{f['inches']}″ {out[-1]}"
            elif k == "chipset":
                out.append(f"{f['name']} chipset")
            elif k in ("primary_camera", "front_camera"):
                out.append(f"{f['description'] or str(f['mp']) + ' MP'} {k.replace('_', ' ')}")
            elif k == "battery":
                out.append(f"{f['mah']} mAh battery")
            elif k in ("storage", "ram"):
                out.append(f"{f['amount']} {f['unit']} {'storage' if k == 'storage' else 'RAM'}")
            elif k == "rugged":
                out.append(f"{f['standard']} compliant")
            elif k == "ingress":
                out.append(f"{f['rating']} certified" if f["certified"] else f["rating"])
            else:
                out.append(f["name"])
    return out + specs["other"]


def parse_first_sentence(first: str, warnings: list) -> dict:
    """'Acer Iconia Duo S14 Android tablet' -> full name, OS, device word. The name
    under the picture is often shortened ('iPhone Air' for 'Apple iPhone 17 Air')."""
    first = " ".join(first.split())
    word = next((w for w in DEVICE_WORDS if first.endswith(" " + w)), None)
    if word is None:
        warnings.append(f"blurb_type: unrecognized first sentence {first!r}")
        return {"full_name": first, "os": None, "blurb_type": None}
    rest = first[:-len(word)].strip()
    if rest.endswith(" feature"):                    # never seen; would need a new device word
        warnings.append(f"blurb_type: unexpected 'feature {word}'")
    os_ = next((o for o in OS_WORDS if rest.endswith(" " + o)), None)
    return {"full_name": rest[:-len(os_)].strip() if os_ else rest, "os": os_, "blurb_type": word}


def parse_announcement(ann: str | None) -> dict:
    out = {"status": "missing", "year": None, "quarter": None, "month": None,
           "precision": None, "text": None}
    if ann is None:
        return out
    ann = " ".join(ann.split())
    m = ANN_RE.fullmatch(ann)
    if m:
        period = m.group("period")
        q = re.fullmatch(r"Q([1-4])|([1-4])Q", period or "")
        out.update(status="announced", year=int(m.group("year")),
                   quarter=int(q.group(1) or q.group(2)) if q else None,
                   month=MONTHS.get(period) if period else None,
                   precision="month" if period in MONTHS else "quarter" if q else "year")
        if period in MONTHS:
            out["quarter"] = (MONTHS[period] - 1) // 3 + 1
        if q and period.endswith("Q"):
            out["text"] = ann        # rare "4Q 2001" spelling, kept to rebuild it exactly
    elif ann == "Not officially announced yet":
        out["status"] = "not_officially_announced"
    elif ann == "Not announced yet":
        out["status"] = "not_announced"
    else:
        out.update(status="other", text=ann)
    return out


def announcement_text(a: dict) -> str | None:
    if a["text"] or a["status"] == "missing":
        return a["text"]
    if a["status"] == "not_officially_announced":
        return "Not officially announced yet"
    if a["status"] == "not_announced":
        return "Not announced yet"
    period = ({v: k for k, v in MONTHS.items()}[a["month"]] if a["month"]
              else f"Q{a['quarter']}" if a["quarter"] else None)
    return f"Announced {period + ' ' if period else ''}{a['year']}"


def parse_blurb(blurb: str | None) -> tuple[dict, list[str]]:
    """-> ({full_name, os, blurb_type, announcement, specs}, warnings)."""
    warnings: list[str] = []
    out = {"full_name": None, "os": None, "blurb_type": None,
           "announcement": parse_announcement(None), "specs": empty_specs()}
    if blurb is None:
        return out, ["blurb: missing"]
    m = next((m for rx in BLURB_RES if (m := rx.match(blurb))), None)
    if not m:
        out["specs"]["other"].append(blurb)
        return out, ["blurb: unrecognized structure"]
    out.update(parse_first_sentence(m.group("first"), warnings))
    out["announcement"] = ann = parse_announcement(m.group("ann"))
    if ann["status"] == "other":
        warnings.append(f"announcement: unrecognized {ann['text']!r}")
    specs = out["specs"]
    for hit, item in split_features(m.group("feat") or ""):
        if hit is None:
            specs["other"].append(item)
        elif hit["kind"] == "ingress":
            specs["ingress"].append(typed_feature(hit, warnings))
        elif specs[hit["kind"]] is not None:
            specs["other"].append(item)
            warnings.append(f"features: second {hit['kind']} {item!r}")
        else:
            specs[hit["kind"]] = typed_feature(hit, warnings)
    if specs["other"]:
        warnings.append(f"features: unrecognized {specs['other']}")
    # lossless check: rebuild the whole blurb from the typed fields
    first = " ".join(x for x in (out["full_name"], out["os"], out["blurb_type"]) if x)
    parts = [first + "."]
    if announcement_text(ann):
        parts.append(announcement_text(ann) + ".")
    if m.group("feat") is not None:
        parts.append(f"Features {', '.join(spec_texts(specs))}.")
    norm = lambda s: " ".join(s.split()).rstrip(".")
    if norm(" ".join(parts)) != norm(blurb):
        warnings.append(f"lossless: blurb not rebuilt exactly: {' '.join(parts)!r}")
    return out, warnings


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

def load(f: Path) -> tuple[str, dict]:
    meta_f = f.with_suffix(".json")
    meta = json.loads(meta_f.read_text()) if meta_f.exists() else {}
    return text(f.read_bytes()), meta


def parse_items(html: str) -> list[tuple[str, str | None, str | None, str]]:
    out = []
    for m in ITEM_RE.finditer(html):
        slug, img, name = m.groups()
        t = re.search(r'title="([^"]*)"', img)
        src = re.search(r'src=["\']?([^"\'\s>]+)', img)
        out.append((unescape(slug), unescape(t.group(1)) if t else None,
                    unescape(src.group(1)) if src else None, name))
    return out


def main():
    index_html, index_meta = load(LISTINGS_DIR / "makers.html")
    brands = brands_from_index(index_html)
    by_slug = {b["brand"]: b for b in brands}
    brand_docs = [{
        "_schema": "gsmarena.brand/1", "id": int(b["id"]), "slug": b["brand"], "name": b["name"],
        "listing_url": BASE + b["url"], "devices_declared": b["devices"],
        "source": {"file": "listings/makers.html", "sha256": index_meta.get("sha256"),
                   "downloaded_at": index_meta.get("downloaded_at")},
    } for b in brands]

    pages, devices, watch_sets, problems = [], {}, {}, []
    files = []
    for f in LISTINGS_DIR.glob("*.html"):
        if f.name == "makers.html":
            continue
        pm = PAGE_RE.match(f.name)
        if not pm or pm["brand"] not in by_slug:
            problems.append(f"unexpected file {f.name}")
            continue
        files.append((pm["brand"], bool(pm["listing"]), int(pm["page"]), f))
    for brand, watches, page, f in sorted(files, key=lambda x: x[:3]):
        b = by_slug[brand]
        html, meta = load(f)
        items = parse_items(html)
        nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
        nav_pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
        pages.append({
            "_schema": "gsmarena.listing-page/1", "file": f"listings/{f.name}",
            "url": meta.get("url"), "brand_id": int(b["id"]),
            "listing": "watches" if watches else "brand", "page": page,
            "nav_max_page": max(nav_pages, default=None), "device_count": len(items),
            "sha256": meta.get("sha256"), "downloaded_at": meta.get("downloaded_at"),
        })
        if watches:
            watch_sets.setdefault(brand, set()).update(s for s, *_ in items)
            continue
        for pos, (slug, blurb, img, name_html) in enumerate(items, 1):
            occ = {"file": f"listings/{f.name}", "page": page, "position": pos}
            if slug in devices:
                devices[slug]["occurrences"].append(occ)
                continue
            parsed, warnings = parse_blurb(blurb)
            if not valid_slug(slug):
                warnings.append("slug: unexpected characters")
            name = " ".join(unescape(re.sub(r"<[^>]+>", " ", name_html)).split())
            kind, _ = classify(blurb or "", name)
            gid = re.search(r"-(\d+)$", slug)
            devices[slug] = {
                "_schema": "gsmarena.listing-device/4", "slug": slug,
                "gsmarena_id": int(gid.group(1)) if gid else None,
                "url": f"{BASE}{slug}.php", "brand_id": int(b["id"]), "brand": b["name"],
                "name": name, "full_name": parsed["full_name"],
                "image_url": img, "image_is_placeholder": bool(img and PLACEHOLDER_IMAGE in img),
                "os": parsed["os"], "blurb_type": parsed["blurb_type"],
                "announcement": parsed["announcement"], "specs": parsed["specs"],
                "derived": {"kind": kind, "kind_reason": "blurb" if kind != "watch" or
                            parsed["blurb_type"] == "watch" else "name",
                            "in_smartwatch_filter": None},
                "occurrences": [occ], "warnings": warnings, "_brand": brand,
            }
    for d in devices.values():
        ws = watch_sets.get(d.pop("_brand"))
        if ws is not None:
            d["derived"]["in_smartwatch_filter"] = d["slug"] in ws
            if ws and d["slug"] in ws and d["derived"]["kind"] == "phone":
                d["derived"].update(kind="watch", kind_reason="smartwatch_filter")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = {"brands": brand_docs, "pages": pages, "devices": list(devices.values())}
    out = {k: [prune(d) for d in docs] for k, docs in out.items()}
    for name, docs in out.items():
        with (OUT_DIR / f"{name}.jsonl.part").open("w", encoding="utf-8") as fh:
            for d in docs:
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        (OUT_DIR / f"{name}.jsonl.part").replace(OUT_DIR / f"{name}.jsonl")

    errors = validate_all(out)
    report(out, problems, errors)
    return 1 if errors or problems else 0


FLAGS = {"image_is_placeholder", "placeholder", "certified"}     # present only when true


def prune(v):
    """Drop what the listing does not give: null values, empty lists/objects, and flags
    that are false. A field is either absent or set, never null."""
    if isinstance(v, dict):
        v = {k: prune(x) for k, x in v.items()}
        return {k: x for k, x in v.items() if x is not None and x != [] and x != {}
                and not (k in FLAGS and x is False)}
    if isinstance(v, list):
        return [prune(x) for x in v]
    return v


# --------------------------------------------------------------------------
# Validation (the JSON Schema subset used in schema/) and report
# --------------------------------------------------------------------------

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def check(v, s: dict, path: str, root: dict, errs: list):
    if "$ref" in s:
        s = root["$defs"][s["$ref"].rsplit("/", 1)[-1]]
    if "anyOf" in s and all(_errs(v, sub, root) for sub in s["anyOf"]):
        errs.append(f"{path}: matches none of anyOf")
    if "oneOf" in s and sum(not _errs(v, sub, root) for sub in s["oneOf"]) != 1:
        errs.append(f"{path}: does not match exactly one of oneOf")
    for sub in s.get("allOf", []):
        check(v, sub, path, root, errs)
    if "if" in s and not _errs(v, s["if"], root) and "then" in s:
        check(v, s["then"], path, root, errs)
    if "not" in s and not _errs(v, s["not"], root):
        errs.append(f"{path}: matches a 'not' schema")
    t = s.get("type")
    if t:
        ts = t if isinstance(t, list) else [t]
        good = any((x == "integer" and isinstance(v, int) and not isinstance(v, bool)) or
                   (x == "number" and isinstance(v, (int, float)) and not isinstance(v, bool)) or
                   (x in TYPES and isinstance(v, TYPES[x])) for x in ts)
        if not good:
            errs.append(f"{path}: {v!r} is not {t}")
            return
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: {v!r} != {s['const']!r}")
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} not in {s['enum']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in s and v < s["minimum"] or "maximum" in s and v > s["maximum"]:
            errs.append(f"{path}: {v} out of range")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and "exclusiveMinimum" in s \
            and v <= s["exclusiveMinimum"]:
        errs.append(f"{path}: {v} out of range")
    if isinstance(v, str) and "minLength" in s and len(v) < s["minLength"]:
        errs.append(f"{path}: empty string")
    if isinstance(v, str) and "pattern" in s and not re.search(s["pattern"], v):
        errs.append(f"{path}: {v!r} does not match {s['pattern']}")
    if isinstance(v, list) and len(v) < s.get("minItems", 0):
        errs.append(f"{path}: too few items")
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing {k}")
        props = s.get("properties", {})
        for k, x in v.items():
            if k in props:
                check(x, props[k], f"{path}.{k}", root, errs)
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected {k}")
    if isinstance(v, list) and "items" in s:
        for i, x in enumerate(v):
            check(x, s["items"], f"{path}[{i}]", root, errs)


def _errs(v, s, root):
    e = []
    check(v, s, "", root, e)
    return e


def validate_all(out: dict) -> list[str]:
    errs = []
    for name, file in (("brands", "brand"), ("pages", "listing-page"), ("devices", "listing-device")):
        schema = json.loads((SCHEMA_DIR / f"{file}.schema.json").read_text())
        for d in out[name]:
            e = _errs(d, schema, schema)
            errs += [f"{name} {d.get('slug') or d.get('file') or d.get('id')}{x}" for x in e]
    return errs


def get(d: dict, path: str):
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


COVERAGE = ["full_name", "os", "blurb_type", "image_url", "announcement.year",
            "announcement.month", "specs.display", "specs.display.inches", "specs.chipset",
            "specs.chipset.vendor", "specs.primary_camera", "specs.front_camera", "specs.battery",
            "specs.storage", "specs.ram", "specs.protection", "specs.rugged", "specs.ingress"]


def coverage(devs: list[dict]) -> dict[str, float]:
    """Share of devices with each field present."""
    n = len(devs) or 1
    return {k: 100 * sum(get(d, k) is not None for d in devs) / n for k in COVERAGE}


def report(out: dict, problems: list, errors: list):
    devs = out["devices"]
    print(f"brands {len(out['brands'])}, pages {len(out['pages'])}, devices {len(devs)} "
          f"-> {OUT_DIR.relative_to(DATA.parent)}/")
    print(f"schema errors: {len(errors)}")
    for e in errors[:20]:
        print("  ", e)
    for p in problems:
        print("  problem:", p)
    w = Counter(x.split(":")[0] for d in devs for x in d.get("warnings", []))
    print(f"devices with warnings: {sum('warnings' in d for d in devs)}", dict(w))
    for d in devs:
        for x in d.get("warnings", []):
            print(f"  {d['slug']}: {x}")

    in_range = [d for d in devs if YEARS[0] <= (get(d, "announcement.year") or 0) <= YEARS[1]]
    phones = [d for d in in_range if d["derived"]["kind"] == "phone"]
    cols = [("all", coverage(devs)), (f"{YEARS[0]}-{YEARS[1]}", coverage(in_range)),
            (f"{YEARS[0]}-{YEARS[1]} phones", coverage(phones))]
    print(f"\ncoverage % (devices: all {len(devs)}, in range {len(in_range)}, phones {len(phones)})")
    print(f"  {'field':26}" + "".join(f"{c:>20}" for c, _ in cols))
    for k in cols[0][1]:
        print(f"  {k:26}" + "".join(f"{v[k]:19.1f}{'*' if v[k] >= 90 else ' '}" for _, v in cols))
    print("  (* = 90% or more)")

    disp = [get(d, "specs.display") for d in devs if get(d, "specs.display")]
    old = [x for x in disp if "description" in x]
    typed = ("technology", "colors", "color_mode", "shades", "touchscreen", "touchscreen_type")
    print(f"\ndisplays described in words: {len(old)}; typed: "
          + ", ".join(f"{k} {sum(k in x for x in old)}" for k in typed))
    print("  with nothing typed:", Counter(x["description"] for x in old
                                         if not any(k in x for k in typed)).most_common())
    chips = [get(d, "specs.chipset") for d in devs if get(d, "specs.chipset")]
    print(f"chipset vendors: {dict(Counter(c.get('vendor') for c in chips).most_common())}")
    print("  no vendor:", Counter(c["name"] for c in chips if "vendor" not in c).most_common(40))

if __name__ == "__main__":
    sys.exit(main())
