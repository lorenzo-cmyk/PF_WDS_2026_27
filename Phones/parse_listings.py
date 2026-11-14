#!/usr/bin/env python3
"""
Parse the saved discovery pages (data/listings/) into typed JSON Lines, offline:

    data/parsed/brands.jsonl    one document per brand of the brand index
    data/parsed/pages.jsonl     one document per saved listing page
    data/parsed/devices.jsonl   one document per device, any year, rumors included

Every piece of a listing item is parsed into typed fields; nothing is kept as raw
text except what could not be recognized (features of kind "other", which carry
their text). Each blurb is rebuilt from the parsed fields and compared with the
original, so a parse that loses something is reported as a warning, never silent.
Output is checked against schema/*.schema.json. Never contacts any endpoint.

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
DEVICE_WORDS = ("feature phone", "smartphone", "phone", "tablet", "watch")
OS_WORDS = ("Android", "Windows Mobile", "Symbian", "Bada OS")   # all that gsmarena uses here

NUM = r"\d+(?:\.\d+)?"
FEATURES = [   # (kind, pattern): full match on one feature item
    ("display", re.compile(rf"^(?:(?P<inches>{NUM})\s*[″\"]\s*)?(?P<description>.*?)\s*display$")),
    ("chipset", re.compile(r"^(?P<name>.+?)\s+chipset$")),
    ("battery", re.compile(r"^(?P<mah>\d+)\s*mAh battery$")),
    ("storage", re.compile(rf"^(?P<amount>{NUM})\s*(?P<unit>KB|MB|GB|TB)\s+storage$")),
    ("ram", re.compile(rf"^(?P<amount>{NUM})\s*(?P<unit>KB|MB|GB|TB)\s+RAM$")),
    ("primary_camera", re.compile(r"^(?P<description>.+?)\s+primary camera$")),
    ("front_camera", re.compile(r"^(?P<description>.+?)\s+front camera$")),
    ("rugged", re.compile(r"^(?P<standard>MIL-(?:STD-\S+|SPEC \S+))\s+compliant$")),
    ("ingress", re.compile(r"^(?P<rating>IP[\dX][\dX])(?P<certified>\s+certified)?$")),
    ("protection", re.compile(   # screen glass / coatings
        r"^(?P<name>.*\b(?:[Gg]lass|[Ss]apphire|Dragon[Tt]rail|Ceramic Shield|Schott|NEG|Panda|"
        r"AGC|DT-Star|\w*Crystal|Gorilla Armor|King Kong|Armored|[Oo]leophobic|Shatterproof|"
        r"Scratch-resistant|Nano Texture)\b.*|(?P<placeholder>Yes|Unspecified|\(?To be (?:confirmed|disclosed)\)?))$")),
]
# Items whose description can itself contain ", " without parentheses, e.g.
# "TFT, 65K colors display", "Dual: 13 MP, AF + 2 MP primary camera", "MT8167D, MT8735D chipset"
FREE_TEXT = {"display", "chipset", "primary_camera", "front_camera"}
UNIT_MB = {"KB": 1 / 1024, "MB": 1, "GB": 1024, "TB": 1024 * 1024}


def num(s: str) -> int | float:
    return float(s) if "." in s else int(s)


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


def parse_features(feat: str) -> tuple[list[dict], list[str]]:
    """Typed feature list + the item texts it was built from (for the lossless check).
    Unrecognized pieces are the start of the next item when that one is free text."""
    tokens, items, texts, i = split_top(feat), [], [], 0
    while i < len(tokens):
        j, hit = i, match_feature(tokens[i])
        if hit is None:
            k = next((k for k in range(i + 1, len(tokens)) if match_feature(tokens[k])), None)
            if k is not None and match_feature(tokens[k])["kind"] in FREE_TEXT:
                j, hit = k, match_feature(", ".join(tokens[i:k + 1]))
        item = ", ".join(tokens[i:j + 1])
        texts.append(item)
        items.append(typed_feature(hit, item))
        i = j + 1
    return items, texts


def typed_feature(hit: dict | None, item: str) -> dict:
    if hit is None:
        return {"kind": "other", "text": item}
    k = hit["kind"]
    if k == "display":
        return {"kind": k, "inches": num(hit["inches"]) if hit["inches"] else None,
                "description": hit["description"] or None}
    if k == "battery":
        return {"kind": k, "mah": int(hit["mah"])}
    if k in ("storage", "ram"):
        amount = num(hit["amount"])
        return {"kind": k, "amount": amount, "unit": hit["unit"],
                "mb": round(amount * UNIT_MB[hit["unit"]], 6)}
    if k in ("primary_camera", "front_camera"):
        mp = re.search(rf"({NUM})\s*MP", hit["description"])
        return {"kind": k, "mp": num(mp.group(1)) if mp else None, "description": hit["description"]}
    if k == "rugged":
        return {"kind": k, "standard": hit["standard"]}
    if k == "ingress":
        return {"kind": k, "rating": hit["rating"], "certified": bool(hit["certified"])}
    if k == "protection":     # "Yes" / "Unspecified" / "To be confirmed": none named
        return {"kind": k, "name": hit["name"] or hit["placeholder"],
                "placeholder": hit["placeholder"] is not None}
    return {"kind": k, "name": hit["name"]}          # chipset


def feature_text(f: dict) -> str:
    """Rebuild a feature item's text from its typed fields."""
    k = f["kind"]
    if k == "other":
        return f["text"]
    if k == "display":
        return " ".join(x for x in (f"{f['inches']}″" if f["inches"] is not None else "",
                                    f["description"] or "", "display") if x)
    if k == "battery":
        return f"{f['mah']} mAh battery"
    if k in ("storage", "ram"):
        return f"{f['amount']} {f['unit']} {'storage' if k == 'storage' else 'RAM'}"
    if k in ("primary_camera", "front_camera"):
        return f"{f['description']} {k.replace('_', ' ')}"
    if k == "rugged":
        return f"{f['standard']} compliant"
    if k == "ingress":
        return f"{f['rating']} certified" if f["certified"] else f["rating"]
    if k == "chipset":
        return f"{f['name']} chipset"
    return f["name"]


def parse_first_sentence(first: str, warnings: list) -> dict:
    """'Acer Iconia Duo S14 Android tablet' -> full name, OS, device word. The name
    under the picture is often shortened ('iPhone Air' for 'Apple iPhone 17 Air')."""
    first = " ".join(first.split())
    word = next((w for w in DEVICE_WORDS if first.endswith(" " + w)), None)
    if word is None:
        warnings.append(f"device_word: unrecognized first sentence {first!r}")
        return {"full_name": first, "os": None, "device_word": None}
    rest = first[:-len(word)].strip()
    os_ = next((o for o in OS_WORDS if rest.endswith(" " + o)), None)
    return {"full_name": rest[:-len(os_)].strip() if os_ else rest, "os": os_, "device_word": word}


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


def parse_blurb(blurb: str) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    m = next((m for rx in BLURB_RES if (m := rx.match(blurb))), None)
    if not m:
        warnings.append("blurb: unrecognized structure")
        return {"full_name": None, "os": None, "device_word": None,
                "announcement": parse_announcement(None),
                "features": [{"kind": "other", "text": blurb}]}, warnings
    out = parse_first_sentence(m.group("first"), warnings)
    ann = parse_announcement(m.group("ann"))
    if ann["status"] == "other":
        warnings.append(f"announcement: unrecognized {ann['text']!r}")
    feats, texts = parse_features(m.group("feat")) if m.group("feat") else ([], [])
    other = [f["text"] for f in feats if f["kind"] == "other"]
    if other:
        warnings.append(f"features: unrecognized {other}")
    # lossless check: rebuild the whole blurb from the typed fields
    rebuilt = [feature_text(f) for f in feats]
    first = " ".join(x for x in (out["full_name"], out["os"], out["device_word"]) if x)
    parts = [first + "."]
    if announcement_text(ann):
        parts.append(announcement_text(ann) + ".")
    if m.group("feat") is not None:
        parts.append(f"Features {', '.join(rebuilt)}.")
    norm = lambda s: " ".join(s.split()).rstrip(".")
    if norm(" ".join(parts)) != norm(blurb):
        bad = [(t, r) for t, r in zip(texts, rebuilt) if norm(t) != norm(r)]
        warnings.append(f"lossless: blurb not rebuilt exactly {bad[:3]}")
    out.update(announcement=ann, features=feats)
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
        pm = PAGE_RE.match(f.name)
        if f.name == "makers.html":
            continue
        if not pm or pm["brand"] not in by_slug:
            problems.append(f"unexpected file {f.name}")
            continue
        files.append((pm["brand"], bool(pm["listing"]), int(pm["page"]), f, pm))
    for _, _, _, f, pm in sorted(files, key=lambda x: x[:3]):
        b = by_slug[pm["brand"]]
        listing = "watches" if pm["listing"] else "brand"
        page = int(pm["page"])
        html, meta = load(f)
        items = parse_items(html)
        nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
        nav_pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
        pages.append({
            "_schema": "gsmarena.listing-page/1", "file": f"listings/{f.name}",
            "url": meta.get("url"), "brand_id": int(b["id"]), "listing": listing, "page": page,
            "nav_max_page": max(nav_pages, default=None), "device_count": len(items),
            "sha256": meta.get("sha256"), "downloaded_at": meta.get("downloaded_at"),
        })
        if listing == "watches":
            watch_sets.setdefault(b["brand"], set()).update(s for s, *_ in items)
            continue
        for pos, (slug, blurb, img, name_html) in enumerate(items, 1):
            occ = {"file": f"listings/{f.name}", "page": page, "position": pos}
            if slug in devices:
                devices[slug]["occurrences"].append(occ)
                continue
            warnings = []
            if not valid_slug(slug):
                warnings.append("slug: unexpected characters")
            name = " ".join(unescape(re.sub(r"<[^>]+>", " ", name_html)).split())
            if blurb is None:
                warnings.append("blurb: missing")
                parsed = {"full_name": None, "os": None, "device_word": None,
                          "announcement": parse_announcement(None), "features": []}
            else:
                parsed, w = parse_blurb(blurb)
                warnings += w
            kind, _ = classify(blurb or "", name)
            gid = re.search(r"-(\d+)$", slug)
            devices[slug] = {
                "_schema": "gsmarena.listing-device/1", "slug": slug,
                "gsmarena_id": int(gid.group(1)) if gid else None,
                "url": f"{BASE}{slug}.php", "brand_id": int(b["id"]), "name": name,
                "image_url": img, "image_is_placeholder": bool(img and PLACEHOLDER_IMAGE in img),
                "blurb": parsed,
                "derived": {"kind": kind, "kind_reason": "blurb" if kind != "watch" or
                            parsed["device_word"] == "watch" else "name",
                            "in_smartwatch_filter": None},
                "occurrences": [occ], "warnings": warnings, "_brand": b["brand"],
            }
    for d in devices.values():
        ws = watch_sets.get(d.pop("_brand"))
        if ws is not None:
            d["derived"]["in_smartwatch_filter"] = d["slug"] in ws
            if ws and d["slug"] in ws and d["derived"]["kind"] == "phone":
                d["derived"].update(kind="watch", kind_reason="smartwatch_filter")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = {"brands": brand_docs, "pages": pages, "devices": list(devices.values())}
    for name, docs in out.items():
        with (OUT_DIR / f"{name}.jsonl.part").open("w", encoding="utf-8") as fh:
            for d in docs:
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        (OUT_DIR / f"{name}.jsonl.part").replace(OUT_DIR / f"{name}.jsonl")

    errors = validate_all(out)
    report(out, problems, errors)
    return 1 if errors or problems else 0


# --------------------------------------------------------------------------
# Validation (the JSON Schema subset used in schema/) and report
# --------------------------------------------------------------------------

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def check(v, s: dict, path: str, root: dict, errs: list):
    if "$ref" in s:
        s = root["$defs"][s["$ref"].rsplit("/", 1)[-1]]
    if "oneOf" in s:
        ok = [sub for sub in s["oneOf"] if not _errs(v, sub, root)]
        if len(ok) != 1:
            errs.append(f"{path}: matches {len(ok)} of oneOf")
        return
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
    if isinstance(v, str) and "minLength" in s and len(v) < s["minLength"]:
        errs.append(f"{path}: empty string")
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


def report(out: dict, problems: list, errors: list):
    devs = out["devices"]
    print(f"brands {len(out['brands'])}, pages {len(out['pages'])}, devices {len(devs)}")
    print(f"written to {OUT_DIR.relative_to(DATA.parent)}/")
    print(f"schema errors: {len(errors)}")
    for e in errors[:20]:
        print("  ", e)
    for p in problems:
        print("  problem:", p)
    w = Counter(x.split(":")[0] for d in devs for x in d["warnings"])
    print(f"devices with warnings: {sum(bool(d['warnings']) for d in devs)}", dict(w))
    print("announcement:", dict(Counter(d["blurb"]["announcement"]["status"] for d in devs)))
    print("device_word:", dict(Counter(d["blurb"]["device_word"] for d in devs)))
    print("os:", Counter(d["blurb"]["os"] for d in devs).most_common(15))
    print("kind:", dict(Counter(d["derived"]["kind"] for d in devs)))
    kinds = Counter(f["kind"] for d in devs for f in d["blurb"]["features"])
    print("feature items:", dict(kinds))
    other = Counter(f["text"] for d in devs for f in d["blurb"]["features"] if f["kind"] == "other")
    print(f"unrecognized feature items: {sum(other.values())} ({len(other)} distinct)")
    for t, n in other.most_common(40):
        print(f"  {n:5}  {t}")
    disp = [f for d in devs for f in d["blurb"]["features"] if f["kind"] == "display"]
    print(f"display without inches: {sum(f['inches'] is None for f in disp)}; "
          "descriptions:", Counter(f["description"] for f in disp).most_common(10))
    cams = [f for d in devs for f in d["blurb"]["features"] if f["kind"].endswith("camera")]
    print(f"cameras without MP: {sum(f['mp'] is None for f in cams)}",
          Counter(f["description"] for f in cams if f["mp"] is None).most_common(5))
    ex = [(d["slug"], x) for d in devs for x in d["warnings"]]
    for s, x in ex[:25]:
        print(f"  warning {s}: {x}")


if __name__ == "__main__":
    sys.exit(main())
