"""Builders for the datasheet parser tests: rows, synthetic GSMArena spec pages, saved phones.

Nothing here reads the real snapshot (data/ is git-ignored): the pages are small handwritten
HTML with the structure of a GSMArena spec page (a `div#specs-list` of section tables with
`ttl` / `nfo` cells, the note above the tables, the main picture and the name in the header).
"""

from __future__ import annotations

import json
from pathlib import Path

from src.parsers.datasheets import Row

SHA256 = "ab" * 32
PICTURE_URL = "https://fdn2.gsmarena.com/vv/bigpic/acme-one.jpg"


def make_row(*lines, label="", section="S", spec=None, links=(), attrs=None) -> Row:
    """A parsed table row, as TableParser would build it."""
    row = Row(section, label, spec)
    row.lines = list(lines)
    row.links = list(links)
    row.attrs = dict(attrs or {})
    return row


def run(parser, lines, **kwargs):
    """Run a field parser on a row of `lines` (a string for one line, or a sequence)."""
    if isinstance(lines, str):
        lines = (lines,)
    return parser(make_row(*lines, **kwargs))


def spec_row(label, value, spec=None) -> str:
    """One `tr` of a spec table: the label cell and the value cell (value is raw HTML)."""
    ttl = f'<a href="glossary.php3?term=x">{label}</a>' if label else "&nbsp;"
    attr = f' data-spec="{spec}"' if spec else ""
    return f'<td class="ttl">{ttl}</td>\n<td class="nfo"{attr}>{value}</td>'


def table(section, *rows) -> str:
    """A section table: rows are (label, value[, data-spec]) tuples; `section` is the th."""
    trs = []
    for i, row in enumerate(rows):
        head = f'<th rowspan="{len(rows)}" scope="row">{section}</th>\n' if i == 0 else ""
        trs.append(f"<tr>\n{head}{spec_row(*row)}\n</tr>")
    return '<table cellspacing="0">\n' + "\n".join(trs) + "\n</table>\n"


LAUNCH = table(
    "Launch",
    ("Announced", "2024, January 17", "year"),
    ("Status", "Available. Released 2024, January 24", "status"),
)


def rich_tables() -> list[str]:
    """One table per section of a typical page: every field family, one unknown row."""
    return [
        table(
            "Network",
            ("Technology", '<a href="#" data-spec="nettech">GSM / HSPA / LTE / 5G</a>'),
            ("4G bands", "1, 3, 7 - International", "net4g"),
            ("", "1, 2 - USA"),  # a continuation row: a market variant
            ("Speed", "HSPA, LTE (CA), 5G", "speed"),
        ),
        LAUNCH,
        table(
            "Body",
            ("Dimensions", "158.5 x 75.9 x 7.7 mm (6.24 x 2.99 x 0.30 in)", "dimensions"),
            ("Weight", "196 g or 197 g (6.91 oz)", "weight"),
            ("Build", "Glass front (Gorilla Glass Victus 2), aluminum frame", "build"),
            (
                "SIM",
                "· Nano-SIM + eSIM (max 2 at a time) - INT<br>· Nano-SIM + Nano-SIM - CN",
                "sim",
            ),
            (
                "",
                "IP68 dust tight and water resistant (immersible up to 1.5m)<br />Armor Aluminum 2",
                "bodyother",
            ),
        ),
        table(
            "Display",
            ("Type", "LTPO AMOLED, 120Hz, HDR10+, 2600 nits (peak)", "displaytype"),
            ("Size", "6.7 inches, 110.2 cm2 (~88.6% screen-to-body ratio)", "displaysize"),
            (
                "Resolution",
                "1080 x 2400 pixels, 20:9 ratio (~395 ppi density)",
                "displayresolution",
            ),
            ("Protection", "Corning Gorilla Glass Victus 2", "displayprotection"),
        ),
        table(
            "Platform",
            ("OS", "Android 14, up to 7 major Android upgrades, One UI 6.1", "os"),
            ("Chipset", "Exynos 2400 (4 nm)", "chipset"),
            ("CPU", "Deca-core (1x3.2 GHz Cortex-X4 &amp; 9x2.0 GHz)", "cpu"),
            ("GPU", "Xclipse 940", "gpu"),
        ),
        table(
            "Memory",
            ("Card slot", "No", "memoryslot"),
            ("Internal", "256GB 8GB RAM, 512GB 12GB RAM", "internalmemory"),
            ("", "UFS 4.0", "memoryother"),
        ),
        table(
            "Main Camera",
            (
                "Triple",
                '50 MP, f/1.8, 24mm (wide), 1/1.56", 1.0µm, dual pixel PDAF, OIS<br />'
                "10 MP, f/2.4, 67mm (telephoto), 3x optical zoom",
                "cam1modules",
            ),
            ("Features", "LED flash, auto-HDR, panorama", "cam1features"),
            ("Video", "4K@30/60fps, gyro-EIS", "cam1video"),
        ),
        table(
            "Selfie camera",
            ("Single", "12 MP, f/2.2, 26mm (wide)", "cam2modules"),
            ("Video", "4K@30/60fps", "cam2video"),
        ),
        table(
            "Sound",
            ("Loudspeaker", "Yes, with stereo speakers", "loudspeaker"),
            ("3.5mm jack", "No", "audiojack"),
        ),
        table(
            "Comms",
            ("WLAN", "Wi-Fi 802.11 a/b/g/n/ac/6e, tri-band", "wlan"),
            ("Bluetooth", "5.3, A2DP, LE", "bluetooth"),
            ("Positioning", "GPS (L1+L5), GLONASS", "gps"),
            ("NFC", "Yes", "nfc"),
            ("Radio", "No", "radio"),
            ("USB", "USB Type-C 3.2", "usb"),
        ),
        table(
            "Features",
            ("Sensors", "Fingerprint (under display, optical), accelerometer", "sensors"),
        ),
        table(
            "Battery",
            ("Type", "Li-Ion 4900 mAh", "batdescription1"),
            ("Charging", "45W wired, PD3.0, 65% in 30 min<br>15W wireless"),
        ),
        table(
            "Misc",
            ("Colors", "Black, Gray", "colors"),
            ("Models", "SM-S926B", "models"),
            ("SAR", "1.19 W/kg (head) 1.20 W/kg (body)", "sar-us"),
            ("Price", '<a href="acme_one-price-1234.php">$ 999.00 / € 1,099.00</a>', "price"),
        ),
        table(
            "Our Tests",
            ("Performance", "AnTuTu: 1290977 (v9)<br>GeekBench: 5987 (v5)", "tbench"),
            ("Display", '<a href="acme-review-1p3.php#dt">1452 nits max brightness (measured)</a>'),
            ("Loudspeaker", '<a href="acme-review-1p3.php#lt">-25.0 LUFS (Very good)</a>'),
            (
                "Battery",
                '<a href="acme-review-1p3.php#bt" data-battery2="31:14_10:45_17:50_6:56">'
                "Active use score 12:30h</a>",
                "batlife2",
            ),
            ("Camera", '<a href="piccmp.php3?a=1">Photo</a> / <a href="vidcmp.php3?a=1">Video</a>'),
        ),
        table(
            "EU LABEL",
            ("Energy", "Class A"),
            ("Battery", "41:00h endurance, 2000 cycles"),
        ),
        table("Odd", ("Thing", "a<br>b", "thing")),  # unknown label: kept as it is
    ]


def spec_page(  # pylint: disable=too-many-arguments  # one keyword per part of a page
    *tables,
    name="Acme One",
    comment=None,
    picture_href="acme_one-pictures-1234.php",
    picture_src=PICTURE_URL,
    outside="",
    battery_headline=None,
) -> str:
    """A whole spec page. `tables` default to the Launch table (a document needs one);
    `comment` is the raw HTML of the note above the tables, `outside` raw HTML after the
    `div#specs-list` closed (what must be ignored), `battery_headline` the mAh of the box
    above the tables (gsmarena's own pick when the battery row lists several)."""
    tables = tables or (LAUNCH,)
    photo = ""
    if picture_src:
        link = f"<a href={picture_href}>" if picture_href else "<a>"
        photo = (
            f'<div class="specs-photo-main">{link}<img alt="x MORE PICTURES" '
            f"src={picture_src}></a></div>"
        )
    note = f'<p data-spec="comment">{comment}</p>' if comment is not None else ""
    headline = (
        '<ul class="specs-spotlight-features"><li class="help accented help-battery">'
        f'<strong class="accent accent-battery"><span data-spec="batsize-hl">{battery_headline}'
        "</span><span>mAh</span></strong></li></ul>\n"
        if battery_headline is not None
        else ""
    )
    return (
        "<html><body>\n"
        f'<div class="center-stage">{photo}</div>\n'
        f'<h1 class="specs-phone-name-title" data-spec="modelname">{name}</h1>\n'
        f"{headline}"
        '<table><tr><th>Summary</th><td class="ttl">Popularity</td>'
        '<td class="nfo" data-spec="hits">99%</td></tr></table>\n'  # before the table: ignored
        f'<div id="specs-list">\n<style>.x {{ color: red }}</style>\n{note}\n'
        '<div class="nested"><span>x</span></div>\n'  # a nested div must not end the table early
        + "".join(tables)
        + "</div>\n"
        '<table><tr><th>Related</th><td class="ttl">Phone</td>'
        '<td class="nfo" data-spec="related">Other One</td></tr></table>\n'  # after: ignored
        f"{outside}</body></html>\n"
    )


def provenance(slug, **extra) -> dict:
    """The provenance file (data/phones/<slug>.json) of a saved page."""
    meta = {
        "url": f"https://www.gsmarena.com/{slug}.php",
        "source": "wayback",
        "snapshot": "2026-09-30T18:11:02Z",
        "snapshot_url": "https://web.archive.org/web/20260930181102/"
        + f"https://www.gsmarena.com/{slug}.php",
        "accepted_because": "capture taken >= 1 year after announcement (2025 Mar)",
        "downloaded_at": "2026-11-14T17:54:59Z",
        "sha256": SHA256,
        "picture": {"url": PICTURE_URL, "file": "images/acme-one.jpg"},
    }
    meta.update(extra)
    return meta


def save_phone(phones_dir: Path, slug: str, html: str, meta: dict | None = None) -> Path:
    """Write <slug>.html and its provenance <slug>.json; return the page path."""
    phones_dir.mkdir(parents=True, exist_ok=True)
    page = phones_dir / f"{slug}.html"
    page.write_text(html, encoding="utf-8")
    meta = provenance(slug) if meta is None else meta
    page.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
    return page


def write_devices(path: Path, brands: dict[str, str]) -> None:
    """The listings output the datasheet parser reads brands from (devices.jsonl)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"slug": slug, "brand": brand}) for slug, brand in brands.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
