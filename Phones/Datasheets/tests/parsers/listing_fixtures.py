"""
Tiny synthetic stand-ins for the saved GSMArena pages and the combos list, built in a
temporary directory (never the real, git-ignored data/ folder, never the network).

Used by test_listings*.py and test_combos*.py.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from html import escape
from pathlib import Path

from src.parsers import combos, listings

REPO = Path(__file__).resolve().parents[2]
SHA = "a" * 64
OTHER_SHA = "b" * 64
DOWNLOADED_AT = "2026-11-17T12:33:16Z"
IMG = "https://fdn2.gsmarena.com/vv/bigpic/{}.jpg"

# --------------------------------------------------------------------------
# Blurbs (the title of a listing picture)
# --------------------------------------------------------------------------

FULL_BLURB = (
    "Acme One Android smartphone. Announced Jun 2026. Features 6.7″  display, "
    "Dimensity 8300 chipset, 50 MP primary camera, 16 MP front camera, 5000 mAh battery, "
    "256 GB storage, 8 GB RAM, MIL-STD-810H compliant, IP68 certified, "
    "Corning Gorilla Glass Victus 2."
)
OLD_BLURB = (
    "Acme Old phone. Announced 2000. Features TFT resistive touchscreen, 65K colors display."
)
TABLET_BLURB = "Acme Tab Android tablet. Announced Q4 2025. Features 10.1″ display."
WATCH_PHONE_BLURB = "Acme Watch Fit smartphone. Announced Jan 2026. Features 300 mAh battery."
PLAIN_BLURB = "Acme Plain smartphone. Announced Mar 2026. Features 4000 mAh battery."
BETA_BLURB = "Beta Two Android smartphone. Announced Oct 2023. Features 5000 mAh battery."


# --------------------------------------------------------------------------
# Listing pages
# --------------------------------------------------------------------------


def meta(url: str | None = None, sha: str = SHA, at: str = DOWNLOADED_AT) -> dict:
    """The provenance sidecar the scraper writes beside a saved page."""
    out = {"source": "live", "downloaded_at": at, "sha256": sha}
    if url is not None:
        out["url"] = url
    return out


def brand_index(brands, menu=None, extra_menu=()) -> str:
    """The brand index page. `brands`: (slug, id, name, devices or None) of the table;
    `menu`: (slug, id, name) of the site menu, by default the table's own brands;
    `extra_menu`: more menu entries."""
    menu = [(s, i, n) for s, i, n, _ in brands] if menu is None else menu
    head = "".join(
        f'<a href="{s}-phones-{i}.php">{escape(n)}</a>' for s, i, n in [*menu, *extra_menu]
    )
    rows = "".join(
        f"<tr><td><a href={s}-phones-{i}.php>{escape(n)}"
        + (f"<br><span>{c} devices</span>" if c is not None else "")
        + "</a></td></tr>"
        for s, i, n, c in brands
    )
    return (
        f'<html><body><div class="menu">{head}</div>'
        f'<div class="st-text"><table>{rows}</table></div><div>footer</div></body></html>'
    )


def item(slug: str, blurb: str | None, name: str, image: str | None = "") -> str:
    """One <li> of a listing page, as gsmarena writes it (unquoted src, title = blurb)."""
    image = IMG.format(slug.rsplit("-", 1)[0]) if image == "" else image
    src = f"src={image} " if image else ""
    title = f' title="{escape(blurb)}"' if blurb is not None else ""
    img = f"<img {src.strip()}{title}>"
    return f'<li><a href="{slug}.php">{img}<strong><span>{name}</span></strong></a></li>'


def listing_page(items, nav=()) -> str:
    """A listing page: the device list and a page bar linking to the pages `nav`."""
    links = "".join(f'<a href="acme-phones-f-1-0-p{n}.php">{n}</a>' for n in nav)
    pagebar = f'<div class="nav-pages"><strong>1</strong>{links}</div>' if nav else ""
    return f'<html><div class="makers"><ul>\n{"".join(items)}\n</ul></div>{pagebar}</html>'


NO_SIDECAR = object()


def write_page(directory: Path, name: str, html: str, sidecar=None) -> Path:
    """Save a page and its provenance file. `sidecar`: a dict to write, None for the usual
    metadata, a str to write as is (e.g. broken JSON), NO_SIDECAR for no file at all."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(html.encode("utf-8"))
    if sidecar is not NO_SIDECAR:
        text = (
            sidecar
            if isinstance(sidecar, str)
            else json.dumps(sidecar or meta(f"https://www.gsmarena.com/{path.stem}.php"))
        )
        path.with_suffix(".json").write_text(text, encoding="utf-8")
    return path


def point_listings_at(monkeypatch, root: Path) -> Path:
    """Make src.parsers.listings read and write below `root`/data. -> the data folder."""
    data = root / "data"
    monkeypatch.setattr(listings, "ROOT", root)
    monkeypatch.setattr(listings, "DATA", data)
    monkeypatch.setattr(listings, "LISTINGS_DIR", data / "listings")
    monkeypatch.setattr(listings, "OUT_DIR", data / "parsed")
    monkeypatch.setattr(listings, "PHONES_TSV", data / "phones.tsv")
    return data


def build_snapshot(data: Path, tsv: bool = True) -> None:
    """A small, consistent snapshot: Acme (5 devices declared, 5 read) and Beta (1 and 1),
    two listing pages and a smartwatch filter page for Acme, one page for Beta.

    acme-p1: Acme One (phone), Acme Watch Fit (a watch by its name), Acme Tab (tablet)
    acme-p2: Acme Old (phone, 2000), Acme Plain (phone, but on Acme's smartwatch filter)
    acme-watches-p1: Acme Plain
    beta-p1: Beta Two (phone)
    """
    listings_dir = data / "listings"
    index = brand_index([("acme", 1, "Acme", 5), ("beta", 2, "Beta", 1)])
    write_page(listings_dir, "makers.html", index)
    write_page(
        listings_dir,
        "acme-p1.html",
        listing_page(
            [
                item("acme_one-101", FULL_BLURB, "One"),
                item("acme_watch_fit-102", WATCH_PHONE_BLURB, "Watch Fit"),
                item("acme_tab-103", TABLET_BLURB, "Tab"),
            ],
            nav=[2],
        ),
    )
    write_page(
        listings_dir,
        "acme-p2.html",
        listing_page(
            [item("acme_old-104", OLD_BLURB, "Old"), item("acme_plain-105", PLAIN_BLURB, "Plain")]
        ),
    )
    write_page(
        listings_dir,
        "acme-watches-p1.html",
        listing_page([item("acme_plain-105", PLAIN_BLURB, "Plain")]),
    )
    write_page(
        listings_dir,
        "beta-p1.html",
        listing_page([item("beta_two-201", BETA_BLURB, "Two")]),
    )
    if tsv:
        rows = [
            ("acme_one-101", "acme", "phone", "2026 Jun"),
            ("acme_watch_fit-102", "acme", "watch", "2026 Jan"),
            ("acme_tab-103", "acme", "tablet", "2025 Q4"),
            ("acme_plain-105", "acme", "watch", "2026 Mar"),
            ("beta_two-201", "beta", "phone", "2023 Oct"),
        ]
        header = "slug\tbrand\tkind\tannounced\n"
        data.joinpath("phones.tsv").write_text(
            header + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8"
        )


# --------------------------------------------------------------------------
# Combos list
# --------------------------------------------------------------------------


def point_combos_at(monkeypatch, root: Path) -> Path:
    """Make src.parsers.combos read and write below `root`/data. -> the data folder."""
    data = root / "data"
    monkeypatch.setattr(combos, "ROOT", root)
    monkeypatch.setattr(combos, "DATA", data)
    monkeypatch.setattr(combos, "SRC", data / "combos" / "phone-combo-data.js")
    monkeypatch.setattr(combos, "DEVICES", data / "parsed" / "devices.jsonl")
    monkeypatch.setattr(combos, "OUT", data / "parsed" / "combos.jsonl")
    monkeypatch.setattr(combos, "TOGGLED", [])
    return data


def combo_row(brand="Acme", model="One", **over) -> dict:
    """A row of the list: every operator column filled in, overridable by dotted keys
    ('lte.cht', 'nrNsa.fet', 'endc.twm') or plain ones ('soc', 'note', 'nrFr2')."""
    row = {
        "brand": brand,
        "model": model,
        "soc": "Dimensity 8300",
        "lte": {"cht": "5CA", "fet": "4CA", "twm": "4CA"},
        "nrNsa": {"cht": "支援", "fet": "支援", "twm": "支援"},
        "endc": {
            "cht": "n78+LTE 5CA\nn1+LTE 5CA",
            "fet": "待確認",
            "twm": "n78+LTE 4CA\nn78+n78+LTE 4CA",
        },
        "nrFr2": "不支援",
        "note": "",
    }
    for key, value in over.items():
        if "__" in key:
            group, op = key.split("__")
            row[group][op] = value
        else:
            row[key] = value
    return row


def write_combos(data: Path, rows: list, updated: str = "2026/11/11", meta_json=None) -> None:
    """data/combos/phone-combo-data.js (+ its provenance file), as the scraper saves it."""
    folder = data / "combos"
    folder.mkdir(parents=True, exist_ok=True)
    body = {"source": "ENDC及CA組合清單.xlsx", "updated": updated, "rows": rows}
    text = "window.phoneComboData = " + json.dumps(body, ensure_ascii=False, indent=2) + ";\n"
    (folder / "phone-combo-data.js").write_text(text, encoding="utf-8")
    sidecar = meta_json or {
        "url": "https://example.test/phone-combo-data.js",
        "downloaded_at": DOWNLOADED_AT,
        "sha256": OTHER_SHA,
    }
    (folder / "phone-combo-data.json").write_text(json.dumps(sidecar), encoding="utf-8")


def write_devices(data: Path, devices: list[tuple[str, str]]) -> None:
    """data/parsed/devices.jsonl with only what combos.py reads: (slug, full name)."""
    parsed = data / "parsed"
    parsed.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"slug": s, "full_name": n}) for s, n in devices]
    (parsed / "devices.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    """The documents of a .jsonl file."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --------------------------------------------------------------------------
# `python -m` in a copy of the source tree
# --------------------------------------------------------------------------


def copy_sources(project: Path) -> Path:
    """A copy of src/ in `project`: run as a module there, a parser reads and writes the
    synthetic data/ of `project`, never the real one (paths are relative to the file)."""
    (project / "src").mkdir(parents=True)
    shutil.copy(REPO / "src" / "__init__.py", project / "src" / "__init__.py")
    shutil.copytree(
        REPO / "src" / "parsers",
        project / "src" / "parsers",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return project


def run_module(project: Path, module: str, *args: str) -> subprocess.CompletedProcess:
    """`python -m MODULE ARGS` from `project`; -> the finished process."""
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
