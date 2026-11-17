"""
Parse the saved spec pages (data/phones/<slug>.html) into typed JSON Lines, offline:

    data/parsed/datasheets.jsonl    one document per saved spec page

Only the datasheet is parsed: the spec table and the note above it. What changes with
the capture date (popularity, offers, related devices, news, user opinions) and the
summary boxes above the table (a shortened copy of the table) are ignored.

Every cell is decomposed into the typed fields of datasheet_models.py; a fragment that
is not understood is kept verbatim in the nearest notes/other, and a row with an
unknown label goes into unrecognized_rows. A token check compares the words and
numbers of every cell with those of what was parsed from it, and reports what got
lost. Every document is validated with the Pydantic model; if any is invalid nothing
is written. Never contacts any endpoint.

    .venv/bin/python -m src.parsers.datasheets          # parse, validate, write, report
    .venv/bin/python -m src.parsers.datasheets SLUG...  # print the documents, write nothing
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

from pydantic import ValidationError

from . import datasheet_fields as F
from .datasheet_fields import NUM, item, items_of
from .datasheet_models import Datasheet
from .text import prune, squash

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PHONES_DIR = DATA / "phones"
OUT_FILE = DATA / "parsed" / "datasheets.jsonl"
DEVICES_JSONL = DATA / "parsed" / "devices.jsonl"  # written by listings.py
BASE = "https://www.gsmarena.com/"
SCHEMA = "gsmarena.datasheet/1"
# untitled rows that are fields of their own, not continuations of the row above
OTHER_SPECS = {"bodyother", "memoryother", "displayother", "featuresother", "optionalother"}
FLAGS = {
    "approximate",
    "footnote",
    "ois",
    "removable",
    "shared_with_sim",
    "dedicated",
    "stereo",
    "dual",
    "unspecified",
    "sensors_unspecified",
    "bypass_charging",
    "pwm",
    "under_display",
    "no_sensors",
    "internal_unspecified",
}


# --------------------------------------------------------------------------
# HTML -> rows
# --------------------------------------------------------------------------


class Row:
    """One labelled row of the spec table, with its continuation rows."""

    def __init__(self, section, label, spec):
        self.section, self.label, self.spec = section, label, spec
        self.lines: list[str] = []  # one per <br> / continuation row / '·' bullet
        self.links: list[tuple[str, str]] = []  # (href, text)
        self.attrs: dict[str, str] = {}  # data-battery*, ...

    def text(self) -> str:
        """All lines, for the token check."""
        return " ".join(self.lines)


class TableParser(HTMLParser):  # pylint: disable=too-many-instance-attributes
    """Collects the spec table rows (inside div#specs-list) and the note above them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[Row] = []
        self.comment: list[str] = []
        self.name = ""
        self.picture: dict[str, str] = {}  # url, page
        self._in = None  # "th" | "ttl" | "nfo" | "comment" | "name"
        self._section = ""
        self._specs = False
        self._label = ""
        self._cell: dict | None = None
        self._link: list | None = None
        self._photo = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id") == "specs-list":
            self._specs = True
        if a.get("data-spec") == "modelname":
            self._in = "name"
        if a.get("class") == "specs-photo-main":
            self._photo = True
        if self._photo and tag == "a" and a.get("href"):
            self.picture["page"] = a["href"]
        if self._photo and tag == "img":
            self.picture["url"] = a.get("src")
            self._photo = False
        if not self._specs:
            return
        if a.get("data-spec") == "comment":
            self._in = "comment"
            self.comment.append("")
        elif tag == "th":
            self._in, self._section = "th", ""
        elif tag == "td" and a.get("class") == "ttl":
            self._in, self._label = "ttl", ""
        elif tag == "td" and a.get("class") == "nfo":
            self._in = "nfo"
            self._cell = {"spec": a.get("data-spec"), "lines": [""], "links": [], "attrs": {}}
        elif self._in == "nfo":
            self._nfo_tag(tag, a)
        elif self._in == "comment" and tag == "br":
            self.comment.append("")

    def _nfo_tag(self, tag, a):
        cell = self._cell
        if "data-spec" in a and not cell["spec"]:
            cell["spec"] = a["data-spec"]
        cell["attrs"].update({k: v for k, v in a.items() if k.startswith("data-battery")})
        if tag == "br":
            cell["lines"].append("")
        elif tag == "a" and a.get("href") and a["href"] != "#":
            self._link = [a["href"].strip(), ""]

    def handle_endtag(self, tag):
        if tag == "a" and self._link is not None:
            if self._cell is not None:
                self._cell["links"].append((self._link[0], squash(self._link[1])))
            self._link = None
        if tag == "h1" and self._in == "name":
            self._in = None
        elif tag == "p" and self._in == "comment":
            self._in = None
        elif tag == "th" and self._in == "th":
            self._in = None
        elif tag == "td" and self._in == "ttl":
            self._in = None
        elif tag == "td" and self._in == "nfo":
            self._in = None
            self._end_row()

    def handle_data(self, data):
        if self._in == "name":
            self.name += data
        elif self._in == "comment":
            self.comment[-1] += data
        elif self._in == "th":
            self._section += data
        elif self._in == "ttl":
            self._label += data
        elif self._in == "nfo":
            self._cell["lines"][-1] += data
            if self._link is not None:
                self._link[1] += data

    def _end_row(self):
        cell, self._cell = self._cell, None
        label = squash(self._label.replace("\xa0", " "))
        section = squash(self._section)
        lines = []
        for line in cell["lines"]:
            for part in clean(line).split("·"):
                part = part.strip()
                if part.startswith("(") and lines:  # '<br>(vertical water sprays)'
                    lines[-1] += " " + part
                elif part:
                    lines.append(part)
        prev = self.rows[-1] if self.rows else None
        continuation = (
            not label
            and cell["spec"] not in OTHER_SPECS
            and not (cell["spec"] or "").startswith("cam")
            and prev is not None
            and prev.section == section
        )
        if continuation:
            row = prev
        else:
            row = Row(section, label, cell["spec"])
            self.rows.append(row)
        row.lines += lines
        row.links += cell["links"]
        row.attrs.update(cell["attrs"])


def clean(s: str) -> str:
    """Non-breaking and thin spaces as spaces, whitespace collapsed."""
    return squash(s.replace("\xa0", " ").replace("\u2009", " ").replace("\u200b", ""))


# (section, label) -> (path in the document, parser, how to merge)
# merge: "set" the value at path; "update" a dict into the section
CAMERAS = {"Main Camera": "main_camera", "Camera": "main_camera", "Selfie camera": "selfie_camera"}
FIELDS = {
    ("Network", "Technology"): ("network.technologies", F.p_technologies),
    ("Network", "2G bands"): ("network.bands_2g", F.p_bands),
    ("Network", "3G bands"): ("network.bands_3g", F.p_bands),
    ("Network", "4G bands"): ("network.bands_4g", F.p_bands),
    ("Network", "5G bands"): ("network.bands_5g", F.p_bands),
    ("Network", "Speed"): ("network.speed", F.p_items),
    ("Network", "GPRS"): ("network.gprs", F.p_text),
    ("Network", "EDGE"): ("network.edge", F.p_text),
    ("Launch", "Announced"): ("launch.announced", F.p_announced),
    ("Launch", "Status"): ("launch.status", F.p_status),
    ("Body", "Dimensions"): ("body.dimensions", F.p_dimensions),
    ("Body", "Weight"): ("body.weight", F.p_weight),
    ("Body", "Build"): ("body.build", F.p_build),
    ("Body", "SIM"): ("body.sim", F.p_sim),
    ("Body", ""): ("body", F.p_body_other),
    ("Display", "Type"): ("display.type", F.p_display_type),
    ("Display", "Size"): ("display.size", F.p_display_size),
    ("Display", "Resolution"): ("display.resolution", F.p_resolution),
    ("Display", "Protection"): ("display.protection", F.p_items),
    ("Display", ""): ("display", F.p_display_other),
    ("Platform", "OS"): ("platform.os", F.p_os),
    ("Platform", "Chipset"): ("platform.chipset", F.p_chipset),
    ("Platform", "CPU"): ("platform.cpu", F.p_cpu),
    ("Platform", "GPU"): ("platform.gpu", F.p_gpu),
    ("Memory", "Card slot"): ("memory.card_slot", F.p_card_slot),
    ("Memory", "Internal"): ("memory", F.p_internal),
    ("Memory", ""): ("memory.storage_type", F.p_storage_type),
    ("Memory", "Phonebook"): ("memory.phonebook", F.p_text),
    ("Memory", "Call records"): ("memory.call_records", F.p_text),
    ("Sound", "Loudspeaker"): ("sound.loudspeaker", F.p_loudspeaker),
    ("Sound", "3.5mm jack"): ("sound", F.p_jack),
    ("Sound", ""): ("sound.other", F.p_texts),
    ("Comms", "WLAN"): ("comms.wlan", F.p_wlan),
    ("Comms", "Bluetooth"): ("comms.bluetooth", F.p_bluetooth),
    ("Comms", "Positioning"): ("comms.positioning", F.p_positioning),
    ("Comms", "NFC"): ("comms.nfc", F.p_presence),
    ("Comms", "Infrared port"): ("comms.infrared", F.p_presence),
    ("Comms", "Radio"): ("comms.radio", F.p_presence),
    ("Comms", "USB"): ("comms.usb", F.p_usb),
    ("Features", "Sensors"): ("features", F.p_sensors),
    ("Features", ""): ("features.other", F.p_texts),
    ("Features", "Messaging"): ("features.messaging", F.p_list),
    ("Features", "Games"): ("features.games", F.p_text),
    ("Features", "Java"): ("features.java", F.p_text),
    ("Battery", "Type"): ("battery.type", F.p_battery_type),
    ("Battery", "Charging"): ("battery", F.p_charging),
    ("Misc", "Colors"): ("misc.colors", F.p_list),
    ("Misc", "Models"): ("misc.models", F.p_list),
    ("Misc", "SAR"): ("misc.sar_us", F.p_sar),
    ("Misc", "SAR EU"): ("misc.sar_eu", F.p_sar),
    ("Misc", "Price"): ("misc.price", F.p_price),
    ("Our Tests", "Performance"): ("tests", F.p_benchmarks),
    ("Our Tests", "Display"): ("tests", F.p_test_display),
    ("Our Tests", "Loudspeaker"): ("tests", F.p_test_loudspeaker),
    ("Our Tests", "Battery"): ("tests.battery", F.p_test_battery),
    ("Our Tests", "Battery (old)"): ("tests.battery_old", F.p_test_battery),
    ("Our Tests", "Camera"): ("tests", lambda row: {"camera_samples": F.links(row)}),
    ("EU LABEL", "Energy"): ("eu_label", F.p_eu),
    ("EU LABEL", "Battery"): ("eu_label", F.p_eu),
    ("EU LABEL", "Free fall"): ("eu_label", F.p_eu),
    ("EU LABEL", "Repairability"): ("eu_label", F.p_eu),
}
for _sec, _key in CAMERAS.items():
    for _label in ("", "No", "Single", "Dual", "Triple", "Quad", "Penta"):
        FIELDS[(_sec, _label)] = (_key, F.p_camera_modules)
    FIELDS[(_sec, "Features")] = (f"{_key}.features", F.p_items)
    FIELDS[(_sec, "Video")] = (_key, F.p_video)


def put(doc: dict, path: str, value):
    """Set doc[a][b] = value for path 'a.b'; a dict value at a section path is merged."""
    keys = path.split(".")
    for k in keys[:-1]:
        doc = doc.setdefault(k, {})
    last = keys[-1]
    if isinstance(value, dict) and isinstance(doc.get(last), dict):
        for k, v in value.items():
            if isinstance(v, list) and isinstance(doc[last].get(k), list):
                doc[last][k] += v
            else:
                doc[last][k] = v
    elif isinstance(value, list) and isinstance(doc.get(last), list):
        doc[last] += value  # several untitled rows of the same kind
    else:
        doc[last] = value


# --------------------------------------------------------------------------
# Token check: words and numbers of a cell that are not in what was parsed from it
# --------------------------------------------------------------------------

TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
# words the parse drops on purpose (units it moved into field names, conversions...)
DROPPED = set(
    "mm in g oz lb inches cm pixels ratio ppi density screen to body mp mah w kg head body "
    "class falls endurance cycles h yes no about nits max brightness measured lufs fps ghz "
    "nm core octa quad hexa dual tri single deca nona x gb mb tb kb ram f µm μm hz pwm colors "
    "with speakers speaker stereo active use score rating unfolded folded thickness at a time "
    "released available exp release coming soon wired wireless reverse market dependent "
    "versions uses shared sim slot dedicated or ˚ wi fi band unspecified sensors optical zoom "
    "removable bypass charging cancelled discontinued rumored jack the b m k q c drop "
    "resistant up compliant battery hepta inch xx".split()
)


def tokens(v) -> Counter:
    """Normalised words and numbers in a string or any JSON value."""
    out = Counter()
    if isinstance(v, dict):
        for k, x in v.items():
            out += tokens(k) if x is True else tokens(x)
    elif isinstance(v, list):
        for x in v:
            out += tokens(x)
    elif isinstance(v, bool):
        pass
    elif isinstance(v, (int, float)):
        out[norm_token(str(abs(v)))] += 1
    elif isinstance(v, str):
        for t in TOKEN_RE.findall(v):
            out[norm_token(t)] += 1
    return out


def norm_token(t: str) -> str:
    """'1,000' / '8.40' / '8.4' -> '8.4'; words lowercased."""
    if t[0].isdigit():
        try:
            f = float(t.replace(",", ""))
            return str(int(f)) if f == int(f) else str(f)
        except ValueError:
            return t
    return t.lower()


# conversions and boilerplate the parse drops on purpose, removed before the check
SOURCE_FILTERS = [
    re.compile(rf"\((?:{NUM}|{NUM} x {NUM} x {NUM}) in\)"),
    re.compile(rf"\({NUM} (?:oz|lb)\)"),
    re.compile(
        r"\b(?:January|February|March|April|May|June|July|August|September|October|"
        r"November|December)\b"
    ),
    re.compile(r"\bcm2\b"),
    re.compile(r"\b(?:Wi-Fi )?802\.11\b"),
    re.compile(r"\bup to (\d+) major (?:\w+ )?(?:upgrades|updates)", re.I),
    re.compile(r"\bupgradable to\b", re.I),
    re.compile(r"\bplanned upgrade to\b", re.I),
]


def lost_tokens(row: Row, parsed) -> list[str]:
    """Tokens of the row that the parsed value does not contain."""
    have = tokens(parsed)
    text = row.text()
    for f in SOURCE_FILTERS:
        text = f.sub(lambda m: " ".join(g for g in m.groups() if g) if m.groups() else " ", text)
    lost = []
    for t, c in tokens(text).items():
        if t not in DROPPED and have[t] < 1:
            lost += [t] * c
    return lost


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------


def parse_comment(lines: list[str]) -> dict | None:
    """'Versions: A3090 (International); A2846 (USA)' / 'Previously rumored as ...'."""
    out = {"versions": [], "previously_rumored_as": [], "notes": []}
    for line in [clean(x) for x in lines if clean(x)]:
        if line.startswith("Versions:"):
            for v in re.split(r"\s*;\s*", line.removeprefix("Versions:").strip()):
                if not v:
                    continue
                i = item(v)
                out["versions"].append({"model": i["name"], "scope": i.get("detail")})
        elif line.startswith("Previously rumored as"):
            out["previously_rumored_as"] += items_of(
                line.removeprefix("Previously rumored as").strip(" ."), r"\s+and\s+"
            )
        else:
            out["notes"].append(line)
    return out


def load_brands() -> dict[str, str]:
    """slug -> brand name, from listings.py's devices.jsonl."""
    with DEVICES_JSONL.open(encoding="utf-8") as fh:
        return {d["slug"]: d["brand"] for d in map(json.loads, fh)}


def parse_page(html_file: Path, brands: dict[str, str], stats) -> dict:
    """One spec page -> document (before pruning)."""
    slug = html_file.stem
    meta = json.loads(html_file.with_suffix(".json").read_text(encoding="utf-8"))
    tp = TableParser()
    tp.feed(html_file.read_text(encoding="utf-8", errors="replace"))
    doc = {
        "_schema": SCHEMA,
        "slug": slug,
        "gsmarena_id": int(slug.rsplit("-", 1)[1]),
        "url": f"{BASE}{slug}.php",
        "brand": brands.get(slug),
        "name": clean(tp.name),
        "source": {
            "file": f"phones/{html_file.name}",
            "origin": meta["source"],
            "snapshot": meta.get("snapshot"),
            "snapshot_url": meta.get("snapshot_url"),
            "accepted_because": meta.get("accepted_because"),
            "downloaded_at": meta["downloaded_at"],
            "sha256": meta["sha256"],
        },
        "picture": (
            {
                "url": tp.picture.get("url"),
                "file": (meta.get("picture") or {}).get("file"),
                "pictures_page": tp.picture.get("page"),
            }
            if tp.picture.get("url")
            else None
        ),
        "comment": parse_comment(tp.comment) if tp.comment else None,
        "unrecognized_rows": [],
        "warnings": [],
    }
    for row in tp.rows:
        field = FIELDS.get((row.section, row.label))
        if not row.lines and not row.links:
            continue
        if field is None:
            doc["unrecognized_rows"].append(
                {
                    "section": row.section,
                    "label": row.label or None,
                    "spec": row.spec,
                    "lines": row.lines,
                }
            )
            stats["unrecognized"][(row.section, row.label)] += 1
            continue
        path, parser = field
        try:
            value = parser(row)
        except Exception as e:  # pylint: disable=broad-exception-caught
            doc["warnings"].append(f"{row.section} / {row.label}: parser error {e!r}")
            stats["errors"][(row.section, row.label)] += 1
            value = None
        if value is None:
            doc["warnings"].append(f"{row.section} / {row.label}: not parsed: {row.text()}")
            stats["unparsed"][(row.section, row.label)].append(row.text())
            continue
        lost = lost_tokens(row, value)
        if lost:
            stats["lost"][(row.section, row.label)].append((slug, " ".join(lost), row.text()))
        put(doc, path, value)
    finish(doc)
    return doc


def finish(doc: dict):
    """Move parser by-products into their schema place."""
    tests = doc.get("tests", {})
    if tests.get("performance_notes"):
        doc["warnings"] += [f"Our Tests / Performance: {x}" for x in tests["performance_notes"]]
    tests.pop("performance_notes", None)
    for k in ("battery", "battery_old"):
        if "warning" in tests.get(k, {}):
            doc["warnings"].append(f"tests.{k}: {tests[k].pop('warning')}")
    tests.pop("notes", None)
    if "camera_samples" in tests:
        cams = tests.pop("camera_samples")
        tests["camera_samples"] = cams[0] if cams else None
        tests.setdefault("links", []).extend(cams[1:])
    for sec in ("display",):
        part = doc.get(sec, {})
        for k in ("size", "resolution"):
            if isinstance(part.get(k), dict) and "notes" in part[k]:
                doc["warnings"].append(f"{sec}.{k} not parsed: {part[k]['notes'][0]}")
                part.pop(k)
    for k in ("sar_us", "sar_eu"):
        sar = doc.get("misc", {}).get(k)
        if sar and "notes" in sar:
            doc["warnings"].append(f"misc.{k}: {sar.pop('notes')[0]}")
    price = doc.get("misc", {}).get("price")
    if price and price.get("notes"):
        doc["warnings"].append(f"misc.price: {' / '.join(price.pop('notes'))}")
    elif price:
        price.pop("notes", None)


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document must validate and survive the model unchanged."""
    valid, errors = [], []
    for doc in docs:
        try:
            dumped = Datasheet.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
        except ValidationError as e:
            errors.append(f"{doc['slug']}: {e}")
            continue
        if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
            errors.append(f"{doc['slug']}: changed by the model (types coerced?)")
        valid.append(dumped)
    return valid, errors


def saved_pages() -> list[Path]:
    """Spec pages with their provenance file (a page being written has neither yet)."""
    return sorted(p for p in PHONES_DIR.glob("*.html") if p.with_suffix(".json").exists())


def report(docs: list[dict], stats):
    """What was not recognized, lost, or warned about."""
    print(f"unrecognized rows: {sum(stats['unrecognized'].values())}")
    for k, c in stats["unrecognized"].most_common():
        print(f"   {c:5}  {k}")
    print(f"parser errors: {sum(stats['errors'].values())}")
    for k, c in stats["errors"].most_common():
        print(f"   {c:5}  {k}")
    print("not parsed:")
    for k, v in sorted(stats["unparsed"].items(), key=lambda kv: -len(kv[1])):
        print(f"   {len(v):5}  {k}  e.g. {v[0][:100]!r}")
    print("lost tokens (cells whose words/numbers are not all in the parsed value):")
    for k, v in sorted(stats["lost"].items(), key=lambda kv: -len(kv[1])):
        common = Counter(t for _, lost, _ in v for t in lost.split()).most_common(8)
        print(f"   {len(v):5}  {k}  {common}")
    warn = Counter(w.split(":")[0] for d in docs for w in d.get("warnings", []))
    print(f"documents with warnings: {sum(1 for d in docs if d.get('warnings'))}")
    for k, c in warn.most_common(15):
        print(f"   {c:5}  {k}")


def main() -> int:
    """Parse, validate, write, report."""
    if not DEVICES_JSONL.exists():
        print(f"{DEVICES_JSONL.relative_to(ROOT)} is missing: run src.parsers.listings first")
        return 1
    brands = load_brands()
    stats = {
        "unrecognized": Counter(),
        "errors": Counter(),
        "unparsed": defaultdict(list),
        "lost": defaultdict(list),
    }
    wanted = sys.argv[1:]
    files = [PHONES_DIR / f"{s}.html" for s in wanted] if wanted else saved_pages()
    absent = [f.stem for f in files if not f.with_suffix(".json").exists() or not f.exists()]
    if absent:
        print(f"not saved (no page or provenance in data/phones/): {' '.join(absent)}")
        return 1
    docs = [prune(parse_page(f, brands, stats), FLAGS) for f in files]
    docs, errors = validate(docs)
    if wanted:
        for d in docs:
            print(json.dumps(d, ensure_ascii=False, indent=1))
        for e in errors:
            print(e)
        return 1 if errors else 0
    print(f"datasheets {len(docs) + len(errors)}, validation errors {len(errors)}")
    for e in errors[:15]:
        print("  ", e[:600])
    report(docs, stats)
    if errors:
        # the valid documents are still written: one phone with a new layout must not
        # hold back the rest. The failing ones are left out; the exit status is 1.
        print(f"{len(errors)} document(s) left out of the output (validation errors above)")
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_FILE.with_suffix(".jsonl.part")
    with tmp.open("w", encoding="utf-8") as fh:
        for d in docs:
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    tmp.replace(OUT_FILE)
    print(f"written to {OUT_FILE.relative_to(ROOT)}: {len(docs)} documents")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
