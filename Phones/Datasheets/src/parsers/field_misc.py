"""Field parsers of the battery, misc, tests and EU label rows."""

from __future__ import annotations

import re

from .field_helpers import NUM, items_of, n, page_path, scoped, split_or, split_outside

CHEM = r"(?:Si/C |Si-C )?(?:Li-Po|Li-Ion|Li-ion|Li-Polymer|NiMH|NiCd)"


def p_battery_type(row):
    """'Si/C Li-Po 5000 mAh, removable' / '7500 mAh (Europe); 8300 mAh (LATAM)'. The model
    has only `removable: true`: 'non-removable' stays in the notes."""
    out = []
    for line in row.lines:
        if line.rstrip(":").lower() in ("market-dependent versions", "market dependent versions"):
            continue
        for item_ in split_outside(line, r"\s*;\s*"):
            chemistry = None  # of the alternatives of 'Si/C Li-Ion 5300 mAh or 6510 mAh': one
            for part in split_or(item_):
                b = _battery_variant(part)
                if b.get("mah") and not b.get("chemistry"):
                    b["chemistry"] = chemistry
                chemistry = b.get("chemistry") or chemistry
                out.append(b)
    return out


def _battery_variant(part: str) -> dict:
    """One variant of the row: 'Si/C Li-Ion 5300 mAh (Europe), removable'."""
    part, scope = scoped(part)
    b = {"notes": [], "scope": scope}
    for p in items_of(part):
        m = re.fullmatch(rf"({CHEM} )?(\d+)(?: ?mAh)?(?: battery)?(?: \((.+)\))?", p)
        if m and "mah" not in b:
            chemistry = (m.group(1) or "").strip() or None
            if b.get("chemistry") and chemistry and b["chemistry"] != chemistry:
                b["notes"].append(b["chemistry"])  # 'Li-Ion, Li-Po 3000 mAh': both kept
            b["chemistry"] = chemistry or b.get("chemistry")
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
    return b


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
    if not parts:  # only separators (','): nothing to read; p_charging keeps it as a note
        return c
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
    rest = re.sub(rf"{NUM} W/kg \((head|body)\)", "", text).strip(" \t\n,;")
    if rest:
        out["notes"] = [rest]
    return out


# '¥' is the yen and the yuan alike: not guessed, it stays in the notes
CURRENCIES = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "C$": "CAD", "A$": "AUD"}


def p_price(row):
    """'About 150 EUR' / '$ 374.58 / £ 383.00 / € 475.70'."""
    text = row.text()
    out = {"amounts": [], "notes": []}
    m = re.fullmatch(r"About (\d+(?:,\d{3})*(?:\.\d+)?) ([A-Z]{3})", text)
    if m:
        out["amounts"].append(
            {"currency": m.group(2), "amount": n(m.group(1)), "approximate": True}
        )
    else:
        for part in text.split(" / "):
            mm = re.fullmatch(r"(C\$|A\$|[$£€₹]) ?([\d,]+(?:\.\d+)?)", part.strip())
            if mm:
                out["amounts"].append(
                    {"currency": CURRENCIES[mm.group(1)], "amount": n(mm.group(2))}
                )
            else:
                out["notes"].append(part.strip())
    pages = [h for h, _ in row.links if "-price-" in h]
    out["page"] = page_path(pages[0]) if pages else None
    if pages and out["page"] is None:
        row.dropped.append(pages[0])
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
        if not items_of(rest.strip(" ,")):  # no ':' or nothing after it
            notes.append(line)
            continue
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
    out = []
    for href, text in row.links:
        path = page_path(href)
        if path is None:  # another site: not kept, the page parser warns
            row.dropped.append(href)
        else:
            out.append({"path": path, "text": text or None})
    return out


def p_test_display(row):
    """'799 nits max brightness (measured)'; also '1822:1 contrast ratio, 534 nits max
    brightness (measured)' and 'Maximum brightness: 1228nits (measured)'. The brightness is
    typed; anything else in the cell is kept in the notes."""
    text = row.text()
    m = re.search(rf"({NUM}) ?nits(?: max brightness)? \(measured\)", text)
    simple = re.fullmatch(rf"{NUM} nits max brightness \(measured\)", text)
    return {
        "display_nits": n(m.group(1)) if m else None,
        "links": links(row),
        "notes": [] if simple else [text],
    }


def p_test_loudspeaker(row):
    """'-25.7 LUFS (Very good)'."""
    m = re.fullmatch(rf"(-?{NUM}) LUFS(?: \((.+)\))?", row.text())
    if not m:
        return {"links": links(row), "notes": [row.text()]}
    return {
        "loudspeaker_lufs": n(m.group(1)),
        "loudspeaker_rating": m.group(2),
        "links": links(row),
    }


BATTERY_V2 = (("calls", 0.2), ("web", 0.3), ("video", 0.3), ("game", 0.2))  # batterytest2.js


def minutes(t: str) -> int:
    """'11:53' -> 713; 0 if `t` is not h:mm or is zero (it cannot be used in the formula)."""
    m = re.fullmatch(r"(\d{1,3}):([0-5]\d)", t.strip())
    return int(m[1]) * 60 + int(m[2]) if m else 0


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
    if len(parts) == len(BATTERY_V2) and all(minutes(v) for v in parts):
        out.update({k: v for (k, _), v in zip(BATTERY_V2, parts)})
        score = 1 / sum(w / minutes(v) for (_, w), v in zip(BATTERY_V2, parts))
        shown = re.fullmatch(r"(\d+):(\d\d)h", out["score"])
        if shown and abs(score - minutes(shown.group(0)[:-1])) > 1:
            out["warning"] = (
                f"score {out['score']} does not match the popup values ({score:.0f} min)"
            )
    elif parts:
        out["warning"] = f"unexpected popup values {attr!r}"
    if row.links and (review := page_path(row.links[0][0])):
        out["review"] = {"path": review}
    elif row.links:
        row.dropped.append(row.links[0][0])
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
