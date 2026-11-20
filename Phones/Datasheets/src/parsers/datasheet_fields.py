"""
Field parsers for datasheets.py: one function per spec-table row, each taking the
row (label, lines, links, attrs) and returning the parsed value, before pruning. This file
has the network, launch, body, display, platform, memory, sound, comms and features rows;
field_camera.py, field_misc.py and field_helpers.py have the rest.
"""

from __future__ import annotations

import re

from .field_helpers import (
    NUM,
    date,
    item,
    items_of,
    n,
    presence,
    scoped,
    size,
    split_or,
    split_outside,
)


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
            if "mm" not in m.group(0) and re.match(r"\s*in\b", line[m.end() :]):
                continue  # '6.44 x 2.98 x 0.33 in': inches, left in the notes below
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
        line = re.sub(rf"\s*\({NUM} (?:oz|lb)\)", "", line)  # the conversions, kept nowhere
        line = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", line)  # '1,234 g'
        for part in split_outside(line, r"\s*(?:,| or |/)\s*"):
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


def sim_option(line: str) -> dict:
    """One SIM option: 'Nano-SIM + eSIM (max 2 at a time; International)'."""
    body, scope = scoped(line)
    paren = None
    groups = re.findall(r"\(([^()]*)\)", body)
    if len(groups) > 1:  # 'Nano-SIM (dual stand-by) + eSIM (max 2 at a time)'
        body, paren = re.sub(r"\s*\([^()]*\)", "", body), "; ".join(groups)
    elif m := re.fullmatch(r"(.+?)\s*\((.+)\)", body):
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
        else:
            rest.append(piece)
    notes = [x for x in rest if re.search(r"stand-?by|or more|only$", x)]
    rest = [x for x in rest if x not in notes]
    if len(rest) == 1:
        opt["scope"] = rest[0]
    else:
        notes = rest + notes
    opt["notes"] = notes or None
    return opt


def p_sim(row):
    """One option per line/bullet (' or ' outside parentheses separates two options)."""
    return [sim_option(o) for line in row.lines for o in split_or(line)]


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
    """'Android 14, up to 4 major Android upgrades, One UI 6.1'. Of the items left over, the
    last one is taken for the skin (with several, the earlier ones stay in the notes)."""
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
            c["vendor"], c["name"] = CHIP_SPELLING.get(vendor, vendor), name
        else:
            c["name"] = body or None
        out.append(c)
    return out


# first words of a chipset that are kept apart as its "vendor" (a few are brands: Exynos, Kirin)
CHIP_VENDORS = set(
    "Qualcomm Mediatek MediaTek Apple Samsung Exynos Google Unisoc HiSilicon Kirin Xiaomi "
    "Spreadtrum JLQ Allwinner Rockchip Intel Nvidia Amlogic".split()
)


CHIP_SPELLING = {"Mediatek": "MediaTek"}  # gsmarena writes both; one spelling in the output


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
        for part in split_or(line):
            body, scope = scoped(part)
            m = re.fullmatch(r"(.+?)\s*\((.+)\)", body)
            if m:  # 'UFS 3.1 (512GB) - India': both are kept
                body, scope = m.group(1), "; ".join(x for x in (m.group(2), scope) if x)
            out.append({"name": body, "scope": scope})
    return out


def p_loudspeaker(row):
    """'Yes, with stereo speakers (with Dolby Atmos)'."""
    parts = items_of(row.text())
    if not parts:  # a link with no text: nothing to read
        return None
    out = {"present": presence(re.sub(r"\s*\(.*", "", parts[0]))}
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
    if out["present"] is None and parts[0].strip().lower() == "unspecified":
        del out["present"]
        out["unspecified"] = True
    elif out["present"] is None:  # 'Stereo speakers': there are speakers, the text is kept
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
            if re.fullmatch(r"[A-Z]{1,2}\d\w*(\+[A-Z]{1,2}\d\w*)*", i["detail"]):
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
