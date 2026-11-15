"""
Field parsers for datasheets.py: one function per spec-table row, each taking the
row (label, lines, links, attrs) and returning the parsed value, before pruning.
"""

from __future__ import annotations

import re

from .text import num, split_top

BASE = "https://www.gsmarena.com/"

NUM = r"\d+(?:\.\d+)?"

MONTHS = {
    m: i
    for i, m in enumerate(
        "January February March April May June July August September October November "
        "December".split(),
        1,
    )
}

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def n(s: str) -> int | float:
    """'1,000' / '6.70' -> number."""
    return num(s.replace(",", ""))


def items_of(s: str, seps=", ") -> list[str]:
    """Top-level comma items (parentheses kept together); a separator left at an end
    ('PDAF,' before a line break, 'Black, ') is dropped, and so are empty items."""
    if seps != ", ":
        s = re.sub(seps, ", ", s)
    return [i.strip(" ,") for i in split_top(s) if i.strip(" ,")]


def item(s: str) -> dict:
    """'Fingerprint (under display, optical)' -> {name, detail}; several trailing
    parentheses are joined: 'Glass front (Gorilla Glass 2) (folded)' -> '...2; folded'."""
    groups, rest = [], s.rstrip()
    while rest.endswith(")"):
        depth = 0
        for i in range(len(rest) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(rest[i], 0)
            if depth == 0:
                break
        if depth:
            break
        groups.insert(0, rest[i + 1 : -1])
        rest = rest[:i].rstrip()
    if groups and rest:
        return {"name": rest, "detail": "; ".join(groups)}
    return {"name": s}


def scoped(s: str) -> tuple[str, str | None]:
    """'... - International' -> ('...', 'International'): the last ' - ' outside
    parentheses ('PDAF (10cm - ∞)' is not scoped)."""
    depth, cut = 0, None
    for i, ch in enumerate(s):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0 and s.startswith(" - ", i) and i > 0 and i + 3 < len(s):
            cut = i
    return (s[:cut].strip(), s[cut + 3 :].strip()) if cut is not None else (s, None)


def date(s: str) -> tuple[dict | None, str]:
    """Leading '2025, February 19' / '2025, Q1' / '2025' -> (date, rest)."""
    m = re.match(r"(\d{4})(?:,\s*(?:Q([1-4])|([A-Z][a-z]+)(?:\s+(\d{1,2}))?))?", s)
    if not m or (m.group(3) and m.group(3) not in MONTHS):
        return None, s
    d = {"year": int(m.group(1))}
    if m.group(2):
        d["quarter"] = int(m.group(2))
    if m.group(3):
        d["month"] = MONTHS[m.group(3)]
    if m.group(4):
        d["day"] = int(m.group(4))
    return d, s[m.end() :].strip(" .")


def presence(word: str) -> bool | None:
    """Yes / No; None for anything else."""
    return {"yes": True, "no": False}.get(word.strip().lower())


# --------------------------------------------------------------------------
# Field parsers: each takes a Row and returns the parsed value (before pruning)
# --------------------------------------------------------------------------


def p_technologies(row):
    """'GSM / HSPA / LTE / 5G'."""
    return [t.strip() for t in row.text().split("/") if t.strip()]


BAND_MODES = r"(?:SA|NSA|Sub6|mmWave)(?:/(?:SA|NSA|Sub6|mmWave))*"


def band_set(line: str) -> dict:
    """'HSDPA 850 / 900 - India', '1, 3, 78 SA/NSA - A3409', 'CDMA2000 1x', 'SA/NSA'."""
    body, scope = scoped(line)
    out = {"scope": scope}
    m = re.search(rf"\s*\b({BAND_MODES})$", body)
    if m:
        out["modes"] = m.group(1).split("/")
        body = body[: m.start()].strip()
    m = re.match(r"(.*?)\s*(\d[\d(),/ A-Za-z-]*)$", body)
    if body and re.match(r"\d", body):
        out["bands"] = [b.strip() for b in body.split(",") if b.strip()]
    elif m and m.group(1) and re.fullmatch(r"\d+(\([A-Z]+\))?( / \d+(\([A-Z]+\))?)*", m.group(2)):
        out["standard"] = m.group(1)
        out["bands"] = [b.strip() for b in m.group(2).split("/")]
    elif body:
        out["standard"] = body
    return out


def p_bands(row):
    """Band rows, one set per line (continuation rows are market variants)."""
    return [band_set(line) for line in row.lines]


def p_items(row):
    """Comma items of every line."""
    return [item(i) for line in row.lines for i in items_of(line)]


def p_text(row):
    """Plain text (old feature-phone rows)."""
    return row.text() or None


def p_texts(row):
    """One string per line."""
    return list(row.lines)


def p_announced(row):
    """'2025, February 19' (+ anything after it in notes)."""
    text = row.text()
    d, rest = date(text)
    return {"date": d, "notes": [rest] if rest else None} if d else {"notes": [text]}


STATES = {
    "available": "available",
    "coming soon": "coming_soon",
    "discontinued": "discontinued",
    "cancelled": "cancelled",
    "rumored": "rumored",
}


def p_status(row):
    """'Available. Released 2025, February 28' / 'Coming soon. Exp. release 2026, Q1'."""
    text = row.text()
    out, notes = {}, []
    first, _, rest = text.partition(".")
    out["state"] = STATES.get(first.strip().lower())
    if out["state"] is None:
        notes.append(first.strip())
    rest = rest.strip()
    for key, word in (("released", "Released"), ("expected_release", "Exp. release")):
        if rest.startswith(word):
            d, after = date(rest[len(word) :].strip())
            if d is None:  # 'Released February 20' (no year): kept as written
                notes.append(rest)
                rest = ""
            else:
                out[key], rest = d, after
    if rest:
        notes.append(rest)
    out["notes"] = notes or None
    return out


DIMS = re.compile(
    rf"(?:(?P<state>[A-Z][\w ]*?):\s*)?(?P<h>{NUM}) x (?P<w>{NUM}) x (?P<t>{NUM})"
    rf"(?: mm)?(?P<alt>(?:(?: or | ?/ ?|-){NUM}(?: mm)?)*)(?: mm)?(?:, (?P<cc>{NUM}) cc)?"
    r"(?: \([\d. x]+ in\))?"
)


def p_dimensions(row):
    """'163.6 x 75.6 x 8.4 mm (6.44 x 2.98 x 0.33 in)'; 'Unfolded: ...'; '8.5 mm thickness'."""
    out = []
    for line in row.lines:
        if line == "-":
            continue
        pos = 0
        for m in DIMS.finditer(line):
            notes = [line[pos : m.start()].strip()] if line[pos : m.start()].strip() else []
            if m.group("cc"):
                notes.append(f"{m.group('cc')} cc")  # volume, one page: '..., 44.8 cc (...)'
            alts = [n(x) for x in re.findall(NUM, m.group("alt") or "")]
            if 0 in (n(m.group("h")), n(m.group("w")), n(m.group("t")), *alts):
                out.append({"notes": [m.group(0)]})
                pos = m.end()
                continue
            out.append(
                {
                    "state": m.group("state").lower() if m.group("state") else None,
                    "height_mm": n(m.group("h")),
                    "width_mm": n(m.group("w")),
                    "thickness_mm": [n(m.group("t"))] + alts,
                    "notes": notes or None,
                }
            )
            pos = m.end()
        tail = line[pos:].strip()
        m = re.fullmatch(rf"({NUM}) mm thickness", tail)
        if m:
            out.append({"thickness_mm": [n(m.group(1))]})
        elif tail:
            out.append({"notes": [tail]})
    return out


def p_weight(row):
    """'199 g (7.02 oz)' / '218 g or 225 g (7.69 oz)' / '190 / 195 g' / '190 g (glass)'."""
    out = []
    for line in row.lines:
        if line == "-":
            continue
        line = re.sub(rf"\s*\({NUM} (?:oz|lb)\)$", "", line)
        for part in re.split(r"\s*(?:,| or |/)\s*", line):
            m = re.fullmatch(rf"({NUM})(?: ?g)?(?: \((.+)\))?", part)
            if m:
                out.append({"grams": n(m.group(1)), "scope": m.group(2)})
            elif part:
                out.append({"notes": [part]})
    return out


BUILD_PARTS = ("front", "back", "frame", "hinge", "body", "bezel", "cover", "case")


def p_build(row):
    """'Glass front (Gorilla Glass 5), aluminum frame, glass back'."""
    out = []
    for i in p_items(row):
        words = i["name"].split()
        if words[-1].lower() in BUILD_PARTS:
            i = {"part": words[-1].lower(), "material": " ".join(words[:-1]) or None, **i}
            i.pop("name")
        else:
            i = {"material": i.pop("name"), **i}
        out.append(i)
    return out


def p_sim(row):
    """'Nano-SIM + eSIM (max 2 at a time; International)', one option per line/bullet."""
    out = []
    lines = [o for line in row.lines for o in split_or(line)]
    for line in lines:
        body, scope = scoped(line)
        paren = None
        m = re.fullmatch(r"(.+?)\s*\((.+)\)", body)
        if m:
            body, paren = m.group(1), m.group(2)
        opt = {"slots": [s.strip() for s in body.split("+") if s.strip()]}
        pieces = [x for x in re.split(r"\s*[;,]\s*", paren or "") if x]
        count = {"Single SIM": 1, "Dual SIM": 2, "Triple SIM": 3}.get(body)
        if count and pieces and re.fullmatch(r"(?:Nano|Micro|Mini)-SIM|eSIM", pieces[0]):
            opt["slots"] = [pieces.pop(0)] * count  # 'Dual SIM (Mini-SIM, dual stand-by)'
        rest = [scope] if scope else []
        for piece in pieces:
            mm = re.fullmatch(r"max (\d+) at a time", piece)
            if mm:
                opt["max_active"] = int(mm.group(1))
            elif piece:
                rest.append(piece)
        notes = [x for x in rest if re.search(r"stand-?by|or more|only$", x)]
        rest = [x for x in rest if x not in notes]
        if len(rest) == 1:
            opt["scope"] = rest[0]
        else:
            notes = rest + notes
        opt["notes"] = notes or None
        out.append(opt)
    return out


def split_or(s: str) -> list[str]:
    """'A (x) or B (y, z)' -> ['A (x)', 'B (y, z)']: ' or ' outside parentheses."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(s):
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if depth == 0 and s.startswith(" or ", i):
            out.append(s[start:i])
            start = i + 4
    return out + [s[start:]]


def p_body_other(row):
    """IP rating, drop resistance, MIL-STD, anything else (untitled Body row)."""
    out = {"ingress": [], "military_standard": [], "other": []}
    for line in row.lines:
        body, scope = scoped(line)
        m = re.match(r"(IP[\dX][\dX]K?(?:/IP[\dX][\dX]K?)*)\b\s*(.*)", body)
        if m:
            out["ingress"].append(
                {
                    "ratings": m.group(1).split("/"),
                    "description": m.group(2) or None,
                    "scope": scope,
                }
            )
            continue
        m = re.fullmatch(rf"Drop resistant up to ({NUM}) ?m", line)
        if m and "drop_resistance_m" not in out:
            out["drop_resistance_m"] = n(m.group(1))
            continue
        m = re.search(r"MIL-STD-\d+[A-Z]?", line)
        if m:
            out["military_standard"].append(m.group(0))
            rest = line.replace(m.group(0), "").strip(" ,")
            if rest and rest.lower().rstrip("*") not in ("compliant", "certified"):
                out["other"].append(item(rest))
            continue
        out["other"].append(item(line))
    return out


HDR = re.compile(r"^(HDR\d*\+?|HDR Vivid|Dolby Vision|HLG|BT\.\d+|DCI-P3)$")


def display_items(parts: list[str], out: dict) -> dict:
    """Classify display items into out (refresh_hz, hdr, brightness, ..., other)."""
    for k in ("refresh_hz", "hdr", "brightness", "other"):
        out.setdefault(k, [])
    for p in parts:
        if m := re.fullmatch(r"(\d+(?:\.\d+)?[KMB]) colors", p):
            out["colors"] = m.group(1)
        elif m := re.fullmatch(rf"({NUM})(?:-({NUM}))?Hz", p):
            out["refresh_hz"] += [n(x) for x in m.groups() if x]
        elif m := re.fullmatch(rf"({NUM})Hz PWM", p):
            out["pwm_hz"] = n(m.group(1))
        elif p == "PWM":
            out["pwm"] = True
        elif HDR.match(p):
            out["hdr"].append(p)
        elif m := re.fullmatch(
            rf"({NUM})(?: nits)?(?: \((typ|HBM|peak)\)?| (peak|typ|HBM))(\*)?"
            rf"|({NUM}) nits(?: \((.+?)\))?(\*)?",
            p,
        ):
            nits = m.group(1) or m.group(5)
            out["brightness"].append(
                {
                    "nits": n(nits),
                    "mode": m.group(2) or m.group(3) or m.group(6),
                    "footnote": bool(m.group(4) or m.group(7)),
                }
            )
        else:
            out["other"].append(item(p))
    return out


def p_display_type(row):
    """'LTPO OLED, 1B colors, 120Hz, 4320Hz PWM, HDR10+, 1600 nits (HBM)'."""
    parts = [i for line in row.lines for i in items_of(line)]
    return display_items(parts[1:], {"technology": parts[0] if parts else None})


def secondary_display(label: str, lines: list[str]) -> dict:
    """'Cover display:' + 'OLED, 120Hz, ... 6.2 inches, 904 x 2316 pixels, 413 ppi'."""
    out = {"label": label, "other": []}
    rest = []
    for p in [i for line in lines for i in items_of(line)]:
        if m := re.fullmatch(rf"({NUM})(?: inch(?:es)?|\")", p):
            out["inches"] = n(m.group(1))
        elif m := re.fullmatch(r"(\d+) ?x ?(\d+)(?: pixels)?(?: \((.+)\))?", p):
            out["width_px"], out["height_px"] = int(m.group(1)), int(m.group(2))
            if m.group(3):
                rest.append(m.group(3))
        elif m := re.fullmatch(rf"({NUM}) ?ppi", p, re.I):
            out["ppi"] = n(m.group(1))
        elif m := re.fullmatch(rf"({NUM}:{NUM}) ratio", p):
            out["aspect_ratio"] = m.group(1)
        elif re.search(r"glass|Gorilla|Ceramic|Shield", p, re.I):
            out.setdefault("protection", []).append(p)
        elif "technology" not in out and re.search(r"OLED|LCD|AMOLED|LTPO|TFT|E-ink", p):
            out["technology"] = p
        else:
            rest.append(p)
    display_items(rest, out)
    return out


def p_display_other(row):
    """Untitled Display rows: secondary displays ('Cover display:' + its lines), other text."""
    out = {"other": [], "secondary": []}
    label, block = None, []
    for line in row.lines + [":"]:
        if line.endswith(":"):
            if label is not None:
                out["secondary"].append(secondary_display(label, block))
            label, block = line[:-1].strip() or None, []
        elif label is not None:
            block.append(line)
        else:
            out["other"].append(line)
    return out


def p_display_size(row):
    """'6.7 inches, 110.2 cm2 (~88.6% screen-to-body ratio)'."""
    m = re.fullmatch(
        rf"({NUM}) inches(?:, ({NUM}) cm2)?(?: \(~({NUM})% screen-to-body ratio\))?",
        row.text(),
    )
    if not m:
        return {"notes": [row.text()]}
    return {
        "inches": n(m.group(1)),
        "area_cm2": n(m.group(2)) if m.group(2) else None,
        "screen_to_body_percent": n(m.group(3)) if m.group(3) else None,
    }


def p_resolution(row):
    """'1080 x 2400 pixels, 20:9 ratio (~395 ppi density)'."""
    m = re.fullmatch(
        rf"(\d+) x (\d+) pixels(\*)?(?:, ({NUM}:{NUM}) ratio)?(?: \(~({NUM}) ppi density\))?",
        row.text(),
    )
    if not m:
        return {"notes": [row.text()]}
    return {
        "width_px": int(m.group(1)),
        "height_px": int(m.group(2)),
        "footnote": bool(m.group(3)),
        "aspect_ratio": m.group(4),
        "ppi": n(m.group(5)) if m.group(5) else None,
    }


def p_os(row):
    """'Android 14, up to 4 major Android upgrades, One UI 6.1'."""
    parts = [i for line in row.lines for i in items_of(line)]
    out, notes, rest = {}, [], []
    first = item(parts[0]) if parts else {}
    m = re.fullmatch(r"(.+?)(?: (\d[\w.]*(?: \w+)?))?", first.get("name", ""))
    if m:
        out["name"], out["version"] = m.group(1), m.group(2)
        out["detail"] = first.get("detail")
    for p in parts[1:]:
        if mm := re.fullmatch(r"upgradable to (.+)", p, re.I):
            out["upgradable_to"] = mm.group(1)
        elif mm := re.fullmatch(r"planned upgrade to (.+)", p, re.I):
            out["planned_upgrade_to"] = mm.group(1)
        elif mm := re.fullmatch(r"up to (\d+) major (?:\w+ )?(?:upgrades|updates)", p, re.I):
            out["major_upgrades"] = int(mm.group(1))
        else:
            rest.append(p)
    if rest and not re.match(r"(no|up to|planned|with|without)\b", rest[-1], re.I):
        out["skin"] = rest.pop()
    notes += rest
    out["notes"] = notes or None
    return out


def p_chipset(row):
    """'Qualcomm SM8650-AB Snapdragon 8 Gen 3 (4 nm) - International'."""
    out = []
    for line in row.lines:
        if line.startswith("*") and out:  # '* the chipset is not officially confirmed'
            out[-1].setdefault("notes", []).append(line)
            continue
        body, scope = scoped(line)
        c = {"scope": scope}
        m = re.fullmatch(rf"(.*?)\s*\(({NUM}) nm\)", body)
        if m:
            body, c["process_nm"] = m.group(1), n(m.group(2))
        vendor, _, name = body.partition(" ")
        if name and vendor in CHIP_VENDORS:
            c["vendor"], c["name"] = vendor, name
        else:
            c["name"] = body or None
        out.append(c)
    return out


CHIP_VENDORS = set(
    "Qualcomm Mediatek MediaTek Apple Samsung Exynos Google Unisoc HiSilicon Kirin Xiaomi "
    "Spreadtrum JLQ Allwinner Rockchip Intel Nvidia Amlogic".split()
)
CORES = {
    "Single": 1,
    "Dual": 2,
    "Tri": 3,
    "Quad": 4,
    "Hexa": 6,
    "Hepta": 7,
    "Octa": 8,
    "Nona": 9,
    "Deca": 10,
}


def p_cpu(row):
    """'Octa-core (2x2.2 GHz Cortex-A76 & 6x2.0 GHz Cortex-A55)' / 'Quad-core 1.3 GHz Cortex-A7'."""
    out = []
    for line in row.lines:
        body, scope = scoped(line)
        c = {"scope": scope, "clusters": [], "notes": []}
        m = re.match(r"(\w+)-core\b\s*", body)
        if m and (m.group(1) in CORES or m.group(1).isdigit()):
            c["cores"] = CORES.get(m.group(1)) or int(m.group(1))
            body = body[m.end() :]
        inner = body[1:-1] if body.startswith("(") and body.endswith(")") else body
        for part in [p.strip() for p in re.split(r"[&+]", inner) if p.strip()]:
            mm = re.fullmatch(rf"(?:(\d+)x\s*)?(?:({NUM}|X\.X) ?GHz)?\s*(.*)", part)
            if mm and (mm.group(1) or mm.group(2)):
                cl = {"cores": int(mm.group(1)) if mm.group(1) else c.get("cores")}
                cl["ghz"] = n(mm.group(2)) if mm.group(2) and mm.group(2) != "X.X" else None
                cl["core"] = mm.group(3) or None
                if cl["cores"]:
                    c["clusters"].append(cl)
                    continue
            c["notes"].append(part)
        out.append(c)
    return out


def p_gpu(row):
    """'Adreno 750 (1 GHz) - USA/Canada/China'."""
    out = []
    for line in row.lines:
        body, scope = scoped(line)
        out.append({**item(body), "scope": scope})
    return out


def size(s: str) -> dict:
    """'256GB' -> {amount, unit}."""
    m = re.fullmatch(rf"({NUM}) ?(KB|MB|GB|TB)", s)
    return {"amount": n(m.group(1)), "unit": m.group(2)} if m else None


def p_card_slot(row):
    """'microSDXC (uses shared SIM slot) - USA only' / 'No'."""
    out = []
    for line in row.lines:
        body, scope = scoped(line)
        p = presence(body)
        if p is not None or body == "Unspecified":
            out.append({"present": p, "unspecified": p is None, "scope": scope})
            continue
        c = {"present": True, "scope": scope, "notes": []}
        i = item(body)
        c["type"] = i["name"]
        for d in re.split(r"\s*[;,]\s*", i.get("detail", "")):
            if d == "uses shared SIM slot":
                c["shared_with_sim"] = True
            elif d == "dedicated slot":
                c["dedicated"] = True
            elif d:
                c["notes"].append(d)
        out.append(c)
    return out


def p_internal(row):
    """'128GB 8GB RAM, 256GB 8GB RAM'."""
    out, notes = [], []
    if row.lines == ["Unspecified"]:
        return {"internal_unspecified": True}
    for part in [i for line in row.lines for i in items_of(line, r"\s*,\s*")]:
        m = re.fullmatch(rf"({NUM} ?[KMGT]B)(?: ({NUM} ?[KMGT]B)(?: RAM)?)?", part)
        if m:
            out.append(
                {"storage": size(m.group(1)), "ram": size(m.group(2)) if m.group(2) else None}
            )
        else:
            notes.append(part)
    return {"internal": out, "notes": notes}


def p_storage_type(row):
    """'UFS 4.0', 'UFS 3.1 - 128GB', 'UFS 3.1 (512GB 12GB RAM only)', 'UFS 4.0 or UFS 4.1'."""
    out = []
    for line in row.lines:
        for part in line.split(" or "):
            body, scope = scoped(part)
            m = re.fullmatch(r"(.+?)\s*\((.+)\)", body)
            if m:
                body, scope = m.group(1), m.group(2)
            out.append({"name": body, "scope": scope})
    return out


AF = re.compile(
    r"((?:dual[- ]pixel |multi-directional |omnidirectional |all-pixel |Dual Pixel |"
    r"Laser |LiDAR )?(?:PDAF|AF))(?: \((.+)\))?",
    re.I,
)
ROLES = re.compile(
    r"\((wide|ultrawide|telephoto|periscope telephoto|macro|depth|night vision|monochrome|"
    r"ToF 3D|3D ToF|TOF 3D|ToF|thermal|infrared|dedicated macro|standard|microscope|"
    r"depth/biometrics sensor|night vision camera|auxiliary lens|[a-z]+ telephoto)\)$",
    re.I,
)
RES_NAMES = ("VGA", "QVGA", "CIF", "QCIF", "HD", "SVGA")


def _ois(m, mm, once, p):
    m["ois"] = True
    kind = " ".join(x for x in (mm.group(1), mm.group(2) and f"({mm.group(2)})") if x)
    if kind:
        once("ois_type", kind, p)


def _zoom(m, mm, once, p):
    once("optical_zoom", n(mm.group(1)), p)
    if mm.group(2):
        m["other"].append(f"({mm.group(2)})")


def _aperture(m, mm, once, p):
    once("aperture", n(mm.group(1)), p)
    if mm.group(2):
        m["aperture_max"] = n(mm.group(2))


def _autofocus(m, mm, once, p):
    once("autofocus", mm.group(1), p)
    if mm.group(2):
        m["autofocus_range"] = mm.group(2)


# camera module items: (pattern, handler(module, match, once, item))
CAMERA_ITEMS = [
    (re.compile(rf"f/?({NUM})(?:\s*-\s*(?:f/)?({NUM}))?"), _aperture),
    (re.compile(rf"({NUM}) ?mm"), lambda m, mm, once, p: once("focal_length_mm", n(mm[1]), p)),
    (re.compile(rf"({NUM}) ?˚"), lambda m, mm, once, p: once("field_of_view_deg", n(mm[1]), p)),
    (re.compile(rf'1/{NUM}"|{NUM}"(?:-type)?'), lambda m, mm, once, p: once("sensor_size", p, p)),
    (re.compile(rf"({NUM}) ?[µμ]m"), lambda m, mm, once, p: once("pixel_um", n(mm[1]), p)),
    (AF, _autofocus),
    (re.compile(r"(?:(.+) )?OIS(?: \((.+)\))?"), _ois),
    (re.compile(rf"({NUM})x optical zoom(?: \((.+)\))?"), _zoom),
    (re.compile("|".join(RES_NAMES)), lambda m, mm, once, p: m.update(resolution_name=p)),
    (re.compile("under display"), lambda m, mm, once, p: m.update(under_display=True)),
]


def camera_module(line: str) -> dict:
    """'50 MP, f/1.8, 24mm (wide), 1/1.56", 1.0µm, PDAF, OIS'; a line with no MP figure
    ('Auxiliary lens', '2 infrared night vision lights') starts with a description."""
    body, scope = scoped(line)
    m = {"scope": scope, "other": []}

    def once(key, value, raw):
        if key in m:  # a second aperture / focal length...: keep it as written
            m["other"].append(raw)
        else:
            m[key] = value

    for i, p in enumerate(items_of(body)):
        if mm := re.fullmatch(rf"({NUM}) MP(?: (.+))?", p):
            m["mp"] = n(mm.group(1))
            if not mm.group(2):
                continue
            p = mm.group(2)
        role = ROLES.search(p)
        if role and "role" not in m:
            m["role"] = role.group(1)
            p = p[: role.start()].strip(" ,")
            if not p:
                continue
        for pattern, handle in CAMERA_ITEMS:
            if mm := pattern.fullmatch(p):
                handle(m, mm, once, p)
                break
        else:
            if i == 0 and "mp" not in m:
                m["description"] = p
            else:
                m["other"].append(p)
    return m


def p_camera_modules(row):
    """One module per line; 'Cover camera:' labels the line after it; 'No': none."""
    lines = row.lines
    if lines in (["No"], []):
        return {"count": "No" if lines or row.label == "No" else row.label or None}
    modules, label = [], None
    for line in lines:
        if line.endswith(":"):
            label = line[:-1]
            continue
        modules.append({"label": label, **camera_module(line)})
        label = None
    if label:
        modules.append({"label": label})
    return {"count": row.label or None, "modules": modules}


def p_video(row):
    """'4K@30/60fps (10-bit), 1080p@30fps, gyro-EIS' / 'Yes'."""
    out, present = [], None
    for p in [i for line in row.lines for i in items_of(line)]:
        if presence(p) is not None and not out:
            present = presence(p)
            continue
        m = re.fullmatch(r"(\d+[Kp])(?:@([\d/]+)fps)?(?: \((.+)\))?", p)
        if m:
            fps = [n(x) for x in m.group(2).split("/") if x] if m.group(2) else None
            out.append({"resolution": m.group(1), "fps": fps, "detail": m.group(3)})
        else:
            out.append({"feature": p})
    return {"video": out, "video_present": present}


def p_loudspeaker(row):
    """'Yes, with stereo speakers (with Dolby Atmos)'."""
    parts = items_of(row.text())
    out = {"present": presence(re.sub(r"\s*\(.*", "", parts[0])) if parts else None}
    notes = []
    if parts and "(" in parts[0] and out["present"] is not None:
        notes.append(item(parts[0]).get("detail"))
    for p in parts[1:]:
        if m := re.fullmatch(r"with (stereo|dual) speakers?(?: \((.+)\))?", p):
            out[m.group(1)] = True
            if m.group(2):
                notes.append(m.group(2))
        else:
            notes.append(p)
    if out["present"] is None:
        out["present"] = True
        notes.insert(0, parts[0])
    out["notes"] = [x for x in notes if x] or None
    return out


def p_jack(row):
    """Yes / No / Unspecified (+ notes)."""
    first, _, rest = row.text().partition(",")
    word = first.strip().lower()
    return {
        "jack_3_5mm": word if word in ("yes", "no", "unspecified") else None,
        "jack_notes": (
            [rest.strip()]
            if rest.strip()
            else ([] if word in ("yes", "no", "unspecified") else [row.text()])
        ),
    }


def p_wlan(row):
    """'Wi-Fi 802.11 a/b/g/n/ac/6e, tri-band, Wi-Fi Direct'; market variants in notes."""
    parts = [i for line in row.lines[:1] for i in items_of(line)]
    out = {"features": [], "notes": row.lines[1:]}
    for p in parts:
        if presence(p) is not None and "present" not in out:
            out["present"] = presence(p)
        elif m := re.fullmatch(r"(?:Wi-Fi )?802\.11 ([\w/]+)", p):
            out["present"] = True
            out["standards"] = m.group(1).split("/")
        elif re.fullmatch(r"(dual|tri|single)-band(?: or (dual|tri)-band)?", p):
            out["bands"] = p
        else:
            out["features"].append(item(p))
    out.setdefault("present", True)
    return out


def p_bluetooth(row):
    """'5.3, A2DP, LE, aptX HD'."""
    parts = [i for line in row.lines for i in items_of(line)]
    out = {"features": []}
    for p in parts:
        if presence(p) is not None and "present" not in out:
            out["present"] = presence(p)
        elif re.fullmatch(r"\d\.\d(?:(?:/| or )\d\.\d)*", p) and "version" not in out:
            out["version"] = p
        else:
            out["features"].append(item(p))
    out.setdefault("present", True)
    return out


def p_positioning(row):
    """'GPS (L1+L5), GLONASS, BDS (B1I+B1c+B2a)'."""
    parts = [i for line in row.lines for i in items_of(line)]
    if len(parts) == 1 and presence(parts[0]) is not None:
        return {"present": presence(parts[0])}
    if len(parts) == 1 and parts[0] == "Unspecified":
        return {"unspecified": True}
    systems = []
    for p in parts:
        body, scope = scoped(p)
        i = item(body)
        g = {"system": i["name"], "scope": scope}
        if "detail" in i:
            if re.fullmatch(r"[\w]+(\+[\w]+)*", i["detail"]):
                g["bands"] = i["detail"].split("+")
            else:
                g["scope"] = i["detail"] if not scope else f"{i['detail']}; {scope}"
        systems.append(g)
    return {"present": True, "systems": systems}


def p_presence(row):
    """'Yes (market/region dependent)' / 'No' / 'Unspecified' / 'FM radio, recording'."""
    parts = [i for line in row.lines for i in items_of(line, r"\s*;\s*")]
    out = {"features": []}
    if parts:
        first = item(parts[0])
        word = first["name"].lower()
        if word in ("yes", "no"):
            out["present"] = word == "yes"
            out["detail"] = first.get("detail")
            parts = parts[1:]
        elif word == "unspecified":
            out["unspecified"] = True
            parts = parts[1:]
        else:
            out["present"] = True
    out["features"] = [item(p) for p in parts]
    return out


def p_usb(row):
    """'USB Type-C 3.2 Gen 2, DisplayPort 1.2, OTG'."""
    parts = [i for line in row.lines for i in items_of(line)]
    out = {"features": []}
    if parts:
        m = re.fullmatch(r"(USB Type-C|microUSB|miniUSB|Lightning|Proprietary)(?: (.+))?", parts[0])
        if m:
            out["connector"], out["version"] = m.group(1), m.group(2)
            parts = parts[1:]
    out["features"] = [item(p) for p in parts]
    return out


def p_sensors(row):
    """'Fingerprint (under display, optical), accelerometer, gyro; unspecified sensors'."""
    out = {"sensors": [], "sensors_unspecified": False}
    if row.lines == ["No"]:
        return {"no_sensors": True}
    for p in [i for line in row.lines for i in items_of(line, r"\s*;\s*")]:
        if p.lower() in ("unspecified sensors", "unspecified"):
            out["sensors_unspecified"] = True
        else:
            out["sensors"].append(item(p))
    return out


CHEM = r"(?:Si/C |Si-C )?(?:Li-Po|Li-Ion|Li-ion|Li-Polymer|NiMH)"


def p_battery_type(row):
    """'Si/C Li-Po 5000 mAh, removable' / '7500 mAh (Europe); 8300 mAh (LATAM)'."""
    out = []
    for line in row.lines:
        if line.rstrip(":").lower() in ("market-dependent versions", "market dependent versions"):
            continue
        for part in re.split(r"\s*;\s*| or ", line):
            part, scope = scoped(part)
            b = {"notes": [], "scope": scope}
            for p in items_of(part):
                m = re.fullmatch(rf"({CHEM} )?(\d+)(?: ?mAh)?(?: battery)?(?: \((.+)\))?", p)
                if m and "mah" not in b:
                    b["chemistry"] = (m.group(1) or "").strip() or None
                    b["mah"] = int(m.group(2))
                    b["scope"] = "; ".join(x for x in (m.group(3), b["scope"]) if x) or None
                elif p.lower() in ("removable", "user replaceable", "user-replaceable"):
                    b["removable"] = True
                    if p.lower() != "removable":
                        b["notes"].append(p)
                elif re.fullmatch(CHEM, p) and "chemistry" not in b:
                    b["chemistry"] = p
                else:
                    b["notes"].append(p)
            out.append(b)
    return out


_STD = (
    r"(?:PD ?\d?(?:\.\d)?|PPS|QC ?\d?(?:\.\d)?\+?|Quick Charge ?\d?(?:\.\d)?\+?|Qi2?(?:\.\d)?"
    r"(?: Ready)?|MagSafe|UFCS|AFC|PE ?\d?(?:\.\d)?\+?|Pump Express\S*|SuperVOOC|SuperCharge|"
    r"HyperCharge|FlashCharge|TurboPower|Turbo Power|VOOC|Warp Charge|SuperDart)"
)
CHARGE_STD = re.compile(
    rf"^(?:{NUM}W )?(?:(?:reverse )?wireless )?{_STD}(?:\s*/\s*{_STD})*(?: \(.+\))?$", re.I
)


CHARGE_FIRST = re.compile(
    rf"(?:(?P<w>{NUM})W?(?P<alt>(?:(?: or |/){NUM}W?)*) )?"
    r"(?P<m>reverse wired|reverse wireless|wired|wireless|reverse)(?:ed)?(?: charging)?"
    r"(?: \((?P<paren>.+)\))?(?: (?P<rest>.+))?",
    re.I,
)


def charging_line(line: str) -> dict:
    """'80W wired, PD3.0, 50% in 26 min' / '25W wireless MagSafe/Qi2' / '30W wired - India'."""
    body, scope = scoped(line)
    parts = items_of(body)
    c = {"method": "other", "scope": scope, "standards": [], "times": [], "other": []}
    m = CHARGE_FIRST.fullmatch(parts[0])
    if m:
        c["watts"] = n(m["w"]) if m["w"] else None
        c["method"] = {"reverse": "reverse unspecified"}.get(m["m"].lower(), m["m"].lower())
        if m["alt"]:
            c["other"].append(m["alt"].strip())
        parts = [x for x in (m["paren"], m["rest"]) if x] + parts[1:]
    for p in parts:
        if re.fullmatch(r"\d+% in \d+(?:\.\d+)? ?(?:min|hr?|hours?)(?: \(.+\))?", p):
            c["times"].append(p)
        elif CHARGE_STD.match(p) or re.fullmatch(rf"{_STD}(?:/{_STD})*|MagCharge", p, re.I):
            c["standards"].append(p)
        else:
            c["other"].append(p)
    return c


def p_charging(row):
    """One charging method per line; 'Bypass charging' as a flag, other remarks in notes."""
    out = {"charging": [], "bypass_charging": False, "notes": []}
    for line in row.lines:
        if line.lower().startswith("bypass charging"):
            out["bypass_charging"] = True
            if line.lower() != "bypass charging":
                out["notes"].append(line)
            continue
        c = charging_line(line)
        if c["method"] == "other" and not c["standards"] and not c["times"]:
            out["notes"].append(line)  # '* ... unconfirmed', 'Compatible with a charging cradle'
        else:
            out["charging"].append(c)
    return out


def p_list(row):
    """Comma items as strings: colors, models, messaging."""
    return [i for line in row.lines for i in items_of(line)]


def p_sar(row):
    """'1.19 W/kg (head) 1.20 W/kg (body)'."""
    text = row.text()
    out = {}
    for value, where in re.findall(rf"({NUM}) W/kg \((head|body)\)", text):
        out[f"{where}_w_kg"] = n(value)
    rest = re.sub(rf"{NUM} W/kg \((head|body)\)", "", text).strip()
    if rest:
        out["notes"] = [rest]
    return out


CURRENCIES = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "C$": "CAD", "A$": "AUD", "¥": "JPY"}


def p_price(row):
    """'About 150 EUR' / '$ 374.58 / £ 383.00 / € 475.70'."""
    text = row.text()
    out = {"amounts": [], "notes": []}
    m = re.fullmatch(rf"About ({NUM}) ([A-Z]{{3}})", text)
    if m:
        out["amounts"].append(
            {"currency": m.group(2), "amount": n(m.group(1)), "approximate": True}
        )
    else:
        for part in text.split(" / "):
            mm = re.fullmatch(r"(C\$|A\$|[$£€₹¥]) ?([\d,]+(?:\.\d+)?)", part.strip())
            if mm:
                out["amounts"].append(
                    {"currency": CURRENCIES[mm.group(1)], "amount": n(mm.group(2))}
                )
            else:
                out["notes"].append(part.strip())
    pages = [h for h, _ in row.links if "-price-" in h]
    out["page"] = pages[0] if pages else None
    return out


def p_benchmarks(row):
    """'AnTuTu: 1401105 (v10)' / 'GeekBench: 1452 (v5.1), 1413 (v6)' / 'GFXBench: 17fps (...)'."""
    out, notes, lines = [], [], []
    for line in row.lines:  # a stray <br> before '(v10)' on a few pages
        if line.startswith("(") and lines:
            lines[-1] += " " + line
        else:
            lines.append(line)
    for line in lines:
        name, _, rest = line.partition(":")
        for part in items_of(rest.strip(" ,")):
            m = re.fullmatch(rf"({NUM})\s*(fps)?\s*(?:\((.+)\))?", part)
            if m and rest:
                out.append(
                    {
                        "name": name.strip(),
                        "score": n(m.group(1)),
                        "unit": m.group(2),
                        "version": m.group(3),
                    }
                )
            else:
                notes.append(line)
                break
    return {"performance": out, "performance_notes": notes}


def links(row) -> list[dict]:
    """The cell's links as PageLink."""
    return [{"path": h.removeprefix(BASE), "text": t or None} for h, t in row.links]


def p_test_display(row):
    """'799 nits max brightness (measured)'."""
    m = re.fullmatch(rf"({NUM}) nits max brightness \(measured\)", row.text())
    return {
        "display_nits": n(m.group(1)) if m else None,
        "links": links(row),
        "notes": [] if m else [row.text()],
    }


def p_test_loudspeaker(row):
    """'-25.7 LUFS (Very good)'."""
    m = re.fullmatch(rf"(-?{NUM}) LUFS(?: \((.+)\))?", row.text())
    if not m:
        return {"links": links(row), "notes": [row.text()]}
    return {
        "loudspeaker_lufs": float(m.group(1)),
        "loudspeaker_rating": m.group(2),
        "links": links(row),
    }


BATTERY_V2 = (("calls", 0.2), ("web", 0.3), ("video", 0.3), ("game", 0.2))  # batterytest2.js


def minutes(t: str) -> int:
    """'11:53' -> 713."""
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def p_test_battery(row):
    """'Active use score 11:53h' (+ data-battery2: calls, web, video, game[, mAh tested])
    / 'Endurance rating 117h'. The v2 score must match gsmarena's formula."""
    text = row.text()
    m = re.fullmatch(r"(?:Active use score|Endurance rating) (.+)", text)
    attr = row.attrs.get("data-battery2") or row.attrs.get("data-battery")
    parts = [x.strip() for x in attr.split("_")] if attr else []
    out = {"score": m.group(1) if m else text}
    if parts and parts[-1].isdigit():
        out["tested_mah"] = int(parts.pop())
    if len(parts) == len(BATTERY_V2):
        out.update({k: v for (k, _), v in zip(BATTERY_V2, parts)})
        score = 1 / sum(w / minutes(v) for (_, w), v in zip(BATTERY_V2, parts))
        shown = re.fullmatch(r"(\d+):(\d\d)h", out["score"])
        if shown and abs(score - minutes(shown.group(0)[:-1])) > 1:
            out["warning"] = (
                f"score {out['score']} does not match the popup values ({score:.0f} min)"
            )
    elif parts:
        out["warning"] = f"unexpected popup values {attr!r}"
    if row.links:
        out["review"] = {"path": row.links[0][0].removeprefix(BASE)}
    return out


def p_eu(row):
    """EU LABEL rows."""
    text = row.text()
    if row.label == "Battery":
        m = re.fullmatch(r"(\d+:\d\d)h endurance, (\d+) cycles", text)
        return {"battery_endurance": m.group(1), "battery_cycles": int(m.group(2))} if m else None
    m = re.fullmatch(r"Class ([A-G])(?: \((\d+) falls\))?", text)
    if not m:
        return None
    key = {
        "Energy": "energy_class",
        "Free fall": "free_fall_class",
        "Repairability": "repairability_class",
    }
    out = {key[row.label]: m.group(1)}
    if m.group(2):
        out["free_fall_falls"] = int(m.group(2))
    return out
