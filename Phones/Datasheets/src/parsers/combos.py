"""
Parses the saved CA / EN-DC combos list (data/combos/phone-combo-data.js, downloaded by
`uv run python -m src.scraper combos`) into data/parsed/combos.jsonl, one document per phone,
validated with combo_models.py. Each phone is matched to a GSMArena device of
data/parsed/devices.jsonl (run src.parsers.listings first) by name.

    uv run python -m src.parsers.combos

The list was made for Taiwan's networks (CHT, FET, TWM), whose bands are largely
Italy's: B1, B3, B7, B28, n1, n28, n38, n78 (not B20, B32, B40).

A row that cannot be read, or a hand-made table entry (ALIASES, DUPLICATE_ROWS) that no
longer matches the list or GSMArena, is an error or a stale-entry report; nothing is written
if a row cannot be read or validated. Exit status 1 for those, and for a value lost.
`--show-toggled` also lists the rows matched by adding or removing '5G' in the name.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections import defaultdict
from pathlib import Path

from pydantic import ValidationError

from .combo_models import PhoneCombos
from .text import prune, squash

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SRC = DATA / "combos" / "phone-combo-data.js"
DEVICES = DATA / "parsed" / "devices.jsonl"
OUT = DATA / "parsed" / "combos.jsonl"

SUPPORT = {
    "支援": "yes",
    "有支援": "yes",
    "V": "yes",
    "v": "yes",
    "不支援": "no",
    "X": "no",
    "x": "no",
    "半支援": "partial",
    "待確認": "to_check",
    "等待分析": "to_check",
}
# 'n78+n28+LTE3CA', '不支援n78+n1+LTE', 'n78+LTE?CA' (spaces removed; '+' before LTE
# sometimes missing)
COMBO_RE = re.compile(r"(不支援)?((?:n\d+\+)*n\d+)\+?LTE(?:(\d+|\?)C[AC])?")
# Each operator's checklist of EN-DC combos (NR bands + LTE), in the list's order: a
# bare '不支援' at a position means that combo is not supported
CHECKLIST = {
    "cht": [[78], [1], [78, 1], [78, 8]],
    "fet": [[78], [28], [78, 28], [78, 38], [78, 41]],
    "twm": [[78], [28], [78, 78], [28, 78]],
}


# --------------------------------------------------------------------------
# Cells
# --------------------------------------------------------------------------


def support(v: str, problems: list[str], where: str) -> str | None:
    """'支援' -> 'yes'; '' -> None."""
    v = v.strip()
    if not v:
        return None
    if v not in SUPPORT:
        problems.append(f"{where}: unknown value {v!r}")
    return SUPPORT.get(v)


def lte_ca(v: str, problems: list[str], where: str) -> dict:
    """'4CA' -> lte_ca yes, lte_ca_max 4."""
    m = re.fullmatch(r"(\d+)CA", v.strip())
    if m and int(m[1]) >= 2:
        return {"lte_ca": "yes", "lte_ca_max": int(m[1])}
    return {"lte_ca": support(v, problems, where)}


def endc(v: str, op: str, problems: list[str], where: str) -> dict:
    """'n78+LTE 5CA\\nn1+LTE 5CA' (or '、'-separated) -> combos; '待確認' -> to_check."""
    if v.strip() in SUPPORT or not v.strip():
        return {"endc": support(v, problems, where)}
    combos, other = [], []
    items = [re.sub(r"\s+", "", x) for x in re.split(r"[\n、]", v)]
    for pos, item in enumerate(x for x in items if x):
        m = COMBO_RE.fullmatch(item)
        if item == "不支援" and checklist_position(combos, op, pos):
            combos.append({"nr": CHECKLIST[op][pos], "supported": False})
            continue
        if not m:
            other.append(item)
            if not re.fullmatch(r"\(.*\)", item):  # a remark: '(訊號差才觸發組合)'
                problems.append(f"{where}: EN-DC item not understood: {item!r}")
            continue
        combo = {"nr": [int(b) for b in re.findall(r"n(\d+)", m[2])], "supported": not m[1]}
        if m[3] and m[3] != "?":
            if m[1]:
                problems.append(f"{where}: unsupported combo with carriers: {item!r}")
            combo["lte_cc"] = int(m[3])
        combos.append(combo)
    return {"endc_combos": combos, "endc_other": other}


def checklist_position(combos: list[dict], op: str, pos: int) -> bool:
    """Whether the combos so far follow the operator's checklist up to `pos`."""
    lst = CHECKLIST[op]
    return len(combos) == pos < len(lst) and all(c["nr"] == lst[i] for i, c in enumerate(combos))


# --------------------------------------------------------------------------
# Capabilities: what the phone supports, whatever the operator
# --------------------------------------------------------------------------


def capabilities(ops: dict) -> dict:
    """The best of the operators; only what is supported. EN-DC is NR NSA: a supported
    EN-DC combo, or EN-DC marked supported, means NR NSA even where that column is empty."""
    nsa = {o.get("nr_nsa") for o in ops.values()} | {o.get("endc") for o in ops.values()}
    best: dict[tuple, int | None] = {}  # sorted NR bands -> most LTE carriers seen
    for o in ops.values():
        for c in o.get("endc_combos", []):
            if c["supported"]:
                k = tuple(sorted(c["nr"]))
                cc = [n for n in (best.get(k), c.get("lte_cc")) if n]
                best[k] = max(cc) if cc else None
    multi = [k for k in best if len(k) > 1]
    return {
        "lte_ca_max": max(
            (o["lte_ca_max"] for o in ops.values() if "lte_ca_max" in o), default=None
        ),
        "nr_nsa": "yes" if "yes" in nsa or best else "partial" if "partial" in nsa else None,
        "nr_bands": sorted({b for k in best for b in k}),
        "nr_ca_intra": any(len(set(k)) < len(k) for k in multi) or None,
        "nr_ca_inter": any(len(set(k)) > 1 for k in multi) or None,
        "endc_combos": [
            {"nr": list(k), "lte_cc": best[k]}
            for k in sorted(best, key=lambda k: (len(k), -(best[k] or 0), k))
        ],
    }


# --------------------------------------------------------------------------
# Matching to GSMArena
# --------------------------------------------------------------------------

BRANDS = {"POCO": "Xiaomi Poco", "Black Shark": "Xiaomi Black Shark"}
# gsmarena's names for phones the list calls otherwise
ALIASES = {
    "Apple iPhone Air": "Apple iPhone 17 Air",
    "Lenovo Legion Phone Duel": "Lenovo Legion Duel",
    "Lenovo Legion Phone Duel 2": "Lenovo Legion Duel 2",
    "Realme GT大師版": "Realme GT Master",
    "Realme GT 7": "Realme GT 7 5G",  # not the Chinese Realme GT7 5G
    "VIVO Y55s": "vivo Y55s (2023)",
    "Apple iPhone Duo": "Apple iPhone Duo Fold",
    "SAMSUNG Galaxy Z Fold8": "Samsung Galaxy Z Fold Wide 5G",  # gsmarena's name for the Fold8
}
TOGGLED: list[str] = []  # rows matched by adding or removing '5G' in the name (reported)
# a variant in parentheses, in order of preference (phones sold in Taiwan are global)
VARIANTS = ["global", "international", ""]


def key(name: str) -> str:
    """Lowercase letters, digits and '+' only."""
    return re.sub(r"[^a-z0-9+]", "", name.lower())


# rows of a phone listed twice, neither under a plain name: the other row keeps the match
DUPLICATE_ROWS = {
    # contradictory (NR NSA "not supported" next to EN-DC combos), LTE CA unchecked
    ("SONY", "Xperia 1 II XQ-AT52"): "Xperia 1 II XT-AT52",
    # gsmarena's name is 'vivo Y52 5G'; same supported combos
    ("VIVO", "Y52"): "Y52 5G",
    # variants of a phone that has its own row: the same GSMArena page
    ("ASUS", "ROG Phone 9 Pro Edition"): "ROG Phone 9 Pro",  # asus_rog_phone_9_pro-13469
    ("Xiaomi", "LEICA LEITZPHONE powered by Xiaomi"): "MI 17 Ultra",  # xiaomi_17_ultra_5g-14380
    ("SHARP", "AQUOS wish5s"): "AQUOS wish5",  # sharp_aquos_wish5_5g-13995
}
# what list_names drops from a model: '(未上市)' (not on sale yet) and other Chinese
# remarks in parentheses, model codes ('(CPH2765)', 'XQ-DQ72')
VARIANT_RE = re.compile(r"\([^)]*[^\x00-\x7f][^)]*\)|\(CPH\d+\)|\bX[QT]-[A-Z]{2}\d+\b")


def list_names(brand: str, model: str) -> list[str]:
    """The list's brand and model as gsmarena would name the phone (candidates)."""
    own, brand = brand, BRANDS.get(brand, brand)
    model = squash(re.sub(VARIANT_RE, "", model))
    model = squash(model.replace(" with 5G", " 5G"))
    for prefix in (own, brand.split()[0]):  # 'Nothing Phone 2', 'LG WING', 'POCO F7'
        if model.lower().startswith(prefix.lower() + " "):
            model = model.split(" ", 1)[1] if " " not in prefix else model[len(prefix) + 1 :]
            break
    if brand == "Motorola":
        model = re.sub(r"^(g|pad)(?=[\s\d])", lambda m: "Moto " + m[1], model)
    if brand == "SAMSUNG":
        model = re.sub(r"^Galaxy Fold", "Galaxy Z Fold", model)
    name = f"{brand} {model}"
    if model.startswith("Fairphone"):
        name = model
    if name in ALIASES:
        return [ALIASES[name]]
    if re.search(r"[^\x00-\x7f]", name):
        return []  # Chinese words would be dropped from the key: an alias is needed
    names = [name]
    if brand == "Xiaomi" and re.match(r"MI \d", model):  # 'MI 15' -> 'Xiaomi 15', 'MI 10T'
        names.insert(0, f"Xiaomi {model[3:]}")
    return names


def device_index() -> dict[str, list[tuple[str, str, str]]]:
    """Name key -> [(variant, slug, full name)]: the whole name, and the name without
    a final parenthesis as a variant ('(Global)'; also '(3a)', which no list name has)."""
    idx = defaultdict(list)
    for line in DEVICES.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        idx[key(d["full_name"])].append(("", d["slug"], d["full_name"]))
        m = re.fullmatch(r"(.+?) \(([^)]*)\)", d["full_name"])
        if m:
            idx[key(m[1])].append((m[2].lower(), d["slug"], d["full_name"]))
    return idx


def match(name: str, idx: dict) -> tuple[str, str] | list[str] | None:
    """-> (slug, full name), or the candidates when ambiguous, or None."""
    k = key(name)
    other = k[:-2] if k.endswith("5g") else k + "5g"
    for cands in (idx.get(k), idx.get(other)):
        if not cands:
            continue
        exact = [c for c in cands if c[2].lower() == name.lower()]
        if len(exact) == 1:  # 'Realme GT 7 5G', not 'Realme GT7 5G'
            return exact[0][1], exact[0][2]
        for v in VARIANTS:
            hits = [c for c in cands if c[0] == v]
            if len(hits) == 1:
                return hits[0][1], hits[0][2]
        if len(cands) == 1 and cands[0][0] in ("china", "india", "global", "international"):
            return cands[0][1], cands[0][2]
        return [c[2] for c in cands]
    return None


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def load() -> tuple[dict, dict]:
    """The list (the JS file's object literal, which is JSON) and its provenance."""
    js = SRC.read_text(encoding="utf-8")
    data = json.loads(js[js.index("{") : js.rindex("}") + 1])
    return data, json.loads(SRC.with_suffix(".json").read_text(encoding="utf-8"))


def row_doc(i: int, r: dict, source: dict, problems: list[str]) -> dict:
    """The document of row `i` of the list (before the GSMArena match)."""
    where = f"row {i} {r['brand']} {r['model']}"
    ops = {
        op: {
            **lte_ca(r["lte"][op], problems, f"{where} lte {op}"),
            "nr_nsa": support(r["nrNsa"][op], problems, f"{where} nrNsa {op}"),
            **endc(r["endc"][op], op, problems, f"{where} endc {op}"),
        }
        for op in ("cht", "fet", "twm")
    }
    return {
        "_schema": "phones.combos/2",
        "brand": r["brand"].strip(),
        "model": squash(r["model"]),
        "soc": r["soc"].strip() or None,
        "capabilities": capabilities(ops),
        "operators": ops,
        "nr_fr2": support(r["nrFr2"], problems, f"{where} nrFr2"),
        "note": r["note"].strip() or None,
        "source": {**source, "row": i},
    }


def stale_entries(rows: list[dict], idx: dict) -> list[str]:
    """Hand-made table entries that no longer fit: a DUPLICATE_ROWS row or partner missing
    from the list, an ALIASES target that is not a GSMArena name any more."""
    have = {
        (r["brand"].strip(), squash(r["model"]))
        for r in rows
        if isinstance(r.get("brand"), str) and isinstance(r.get("model"), str)
    }  # a row that is not even that is reported by parse()
    out = []
    for (brand, model), other in DUPLICATE_ROWS.items():
        for m in (model, other):
            if (brand, m) not in have:
                out.append(f"DUPLICATE_ROWS: {brand} {m} is not in the list any more")
    out += [
        f"ALIASES: {name!r} -> {target!r}, which is not a GSMArena name any more"
        for name, target in ALIASES.items()
        if not idx.get(key(target))
    ]
    return out


def parse(
    data: dict, meta: dict, problems: list[str], unmatched: list[str], errors: list[str]
) -> list[dict]:
    """One document per row; a row that cannot be read is reported in `errors`."""
    idx = device_index()
    source = {
        "file": "combos/phone-combo-data.js",
        "url": meta["url"],
        "sheet": data["source"],
        "updated": data["updated"].replace("/", "-"),
        "sha256": meta["sha256"],
        "downloaded_at": meta["downloaded_at"],
    }
    docs = []
    for i, r in enumerate(data["rows"], 1):
        try:
            doc = row_doc(i, r, source, problems)
            hit = gsmarena_match(r["brand"].strip(), squash(r["model"]), idx, unmatched)
        except (KeyError, AttributeError, TypeError, ValueError) as e:
            logger.error("row %d cannot be read", i, exc_info=True)
            errors.append(f"row {i}: cannot be read ({type(e).__name__}: {e})")
            continue
        if hit:
            doc["gsmarena_slug"], doc["gsmarena_name"] = hit
        docs.append(prune(doc, set()))
    one_row_per_phone(docs, data["rows"], unmatched)
    errors += stale_entries(data["rows"], idx)
    return docs


def gsmarena_match(brand: str, model: str, idx: dict, unmatched: list[str]) -> tuple | None:
    """(slug, full name) of the row's GSMArena phone; why not, in `unmatched`."""
    if (brand, model) in DUPLICATE_ROWS:
        unmatched.append(f"{brand} {model} -> same phone as '{DUPLICATE_ROWS[brand, model]}'")
        return None
    hit = None
    for name in list_names(brand, model):
        found = match(name, idx)
        if isinstance(found, tuple):
            if not idx.get(key(name)):  # found by adding or removing '5G'
                TOGGLED.append(f"{brand} {model} -> {found[1]}")
            return found
        hit = hit or found
    if not hit:
        why = "not found"
    elif len(hit) == 1:
        why = f"only a market variant on GSMArena: {hit[0]} (an alias if it is the same phone)"
    else:
        why = "ambiguous: " + ", ".join(hit)
    unmatched.append(f"{brand} {model} -> {why}")
    return None


def one_row_per_phone(docs: list[dict], rows: list[dict], unmatched: list[str]):
    """Where rows match the same GSMArena phone, only the plain name keeps the match:
    'Xperia 1 V', not 'Xperia 1 V XQ-DQ72'; 'Phone(3a) Pro', not 'Phone(3a) Pro(未上市)'."""
    by_slug = defaultdict(list)
    for d in docs:
        if "gsmarena_slug" in d:
            by_slug[d["gsmarena_slug"]].append(d)
    for same in by_slug.values():
        plain = [d for d in same if not VARIANT_RE.search(rows[d["source"]["row"] - 1]["model"])]
        if len(same) < 2 or len(plain) != 1:
            continue  # unique, or no single plain name: validate() reports it
        for d in same:
            if d is not plain[0]:
                del d["gsmarena_slug"], d["gsmarena_name"]
                unmatched.append(
                    f"{d['brand']} {d['model']} -> same phone as row {plain[0]['source']['row']}"
                )


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Validate with the model; a document must survive it unchanged. A GSMArena phone
    is matched by one row at most."""
    out, errors = [], []
    rows = defaultdict(list)
    for d in docs:
        if "gsmarena_slug" in d:
            rows[d["gsmarena_slug"]].append(str(d["source"]["row"]))
    errors += [f"{s} matched by rows {', '.join(r)}" for s, r in rows.items() if len(r) > 1]
    for d in docs:
        where = f"row {d['source']['row']}"
        try:
            dumped = PhoneCombos.model_validate(d).model_dump(by_alias=True, exclude_none=True)
        except ValidationError as e:
            logger.debug("%s: validation failed", where)
            errors.append(f"{where}: {e}")
            continue
        if json.dumps(dumped, sort_keys=True) != json.dumps(d, sort_keys=True):
            errors.append(f"{where}: changed by the model (types coerced?)")
            continue
        out.append(dumped)
    return out, errors


def report(docs: list[dict], problems: list[str], unmatched: list[str]) -> list[str]:
    """Print the warnings and the rows not matched to GSMArena; return the values lost."""
    # an unknown value is lost; an item not understood is kept in endc_other
    lost = [p for p in problems if "unknown value" in p]
    print(f"unknown values (lost): {len(lost)}, warnings: {len(problems) - len(lost)}")
    for p in problems:
        print("  ", p)
    print(f"matched to GSMArena: {len(docs) - len(unmatched)}, not matched: {len(unmatched)}")
    for u in unmatched:
        print("  ", u)
    print(f"matched by adding or removing '5G' in the name: {len(TOGGLED)} (--show-toggled)")
    if "--show-toggled" in sys.argv:
        for t in TOGGLED:
            print("  ", t)
    return lost


def main() -> int:
    """Parse, validate, write, report."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for path, hint in (
        (SRC, "uv run python -m src.scraper combos"),
        (DEVICES, "src.parsers.listings"),
    ):
        if not path.exists():
            print(f"{path.relative_to(ROOT)} is missing: run {hint} first")
            return 1
    data, meta = load()
    problems: list[str] = []
    unmatched: list[str] = []
    read_errors: list[str] = []
    docs, errors = validate(parse(data, meta, problems, unmatched, read_errors))
    errors = read_errors + errors
    print(f"phones {len(docs)} (list updated {data['updated']})")
    if errors:
        print(f"errors: {len(errors)}, nothing written")
        print("\n".join(e[:400] for e in errors[:20]))
        return 1
    tmp = OUT.with_name(OUT.name + ".part")
    with tmp.open("w", encoding="utf-8") as fh:
        for d in docs:
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    tmp.replace(OUT)
    logger.info("wrote %d document(s) to %s", len(docs), OUT)
    print(f"written to {OUT.relative_to(ROOT)}")
    lost = report(docs, problems, unmatched)
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
