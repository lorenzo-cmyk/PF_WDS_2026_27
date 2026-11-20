"""The datasheet page: a record turned into groups of labelled rows, in the words of the design
system's Datasheet guidelines. A value the record lacks is left out (the UI says "Not listed").
The small formatters it builds on (numbers, dates, scopes) are in format.py."""

from __future__ import annotations

from .format import CORES, STATUS, cap, chipset_long, date_long, g, item, items, lines, num, scoped, size_text


def _bandset(b: dict, sep: str) -> str:
    parts = []
    if b.get("standard"):
        parts.append(b["standard"])
    if b.get("bands"):
        parts.append(sep.join(b["bands"]))
    if b.get("modes"):
        parts.append("/".join(b["modes"]))
    s = scoped(" ".join(parts), b.get("scope"))
    if b.get("notes"):
        s += " " + "; ".join(b["notes"])
    return s


def _bands(lst: list | None, sep: str) -> str | None:
    return lines([_bandset(b, sep) for b in lst]) if lst else None


def _video(v: dict) -> str:
    if v.get("feature"):
        return v["feature"]
    s = v.get("resolution", "")
    if v.get("fps"):
        s += "@" + "/".join(num(f) for f in v["fps"]) + "fps"
    if v.get("detail"):
        s += f" ({v['detail']})"
    return s


def _module(m: dict) -> str:
    parts: list[str] = []
    if m.get("mp"):
        parts.append(f"{num(m['mp'])} MP")
    if m.get("resolution_name"):
        parts.append(m["resolution_name"])
    if m.get("description"):
        parts.append(m["description"])
    if m.get("aperture"):
        a = f"f/{num(m['aperture'])}"
        if m.get("aperture_max"):
            a += f"-{num(m['aperture_max'])}"
        parts.append(a)
    if m.get("focal_length_mm"):
        parts.append(f"{num(m['focal_length_mm'])}mm" + (f" ({m['role']})" if m.get("role") else ""))
    elif m.get("role"):
        if parts:
            parts[-1] += f" ({m['role']})"
        else:
            parts.append(f"({m['role']})")
    if m.get("field_of_view_deg"):
        parts.append(f"{num(m['field_of_view_deg'])}˚")
    if m.get("sensor_size"):
        parts.append(m["sensor_size"])
    if m.get("pixel_um"):
        parts.append(f"{num(m['pixel_um'])}µm")
    if m.get("optical_zoom"):
        parts.append(f"{num(m['optical_zoom'])}x optical zoom")
    if m.get("autofocus"):
        parts.append(m["autofocus"])
    if m.get("autofocus_range"):
        parts.append(m["autofocus_range"])
    if m.get("ois"):
        t = m.get("ois_type")
        parts.append(("OIS " + t) if t and t.startswith("(") else (f"{t} OIS" if t else "OIS"))
    if m.get("under_display"):
        parts.append("under display")
    parts.extend(m.get("other") or [])
    s = ", ".join(parts)
    if m.get("label"):
        s = f"{m['label']}: {s}"
    return scoped(s, m.get("scope"))


def _camera_rows(cam: dict | None) -> list[tuple[str, str | None]]:
    if not cam:
        return []
    rows: list[tuple[str, str | None]] = []
    mods = [_module(m) for m in cam.get("modules") or []]
    if cam.get("count") or mods:
        rows.append(("Cameras", lines(cam.get("count"), mods)))
    if cam.get("features"):
        rows.append(("Features", items(cam["features"])))
    if cam.get("video"):
        rows.append(("Video", ", ".join(_video(v) for v in cam["video"])))
    elif "video_present" in cam:
        rows.append(("Video", "Yes" if cam["video_present"] else "No"))
    return rows


def _presence(p: dict | None) -> str | None:
    if not p:
        return None
    if p.get("unspecified"):
        return "Unspecified"
    if p.get("present") is False:
        return "No"
    parts = []
    if p.get("features"):
        parts.append(items(p["features"]))
    else:
        parts.append("Yes")
    s = ", ".join(x for x in parts if x)
    if p.get("detail"):
        s += f" ({p['detail']})"
    return s


def _euros(amounts: list[dict] | None) -> str | None:
    """The EUR amounts only: prices in other currencies are not shown (the catalogue is priced in euros)."""
    out = []
    for m in amounts or []:
        if m["currency"] != "EUR":
            continue
        amount = num(m["amount"], 2) if not float(m["amount"]).is_integer() else num(m["amount"])
        out.append(f"About €{amount}" if m.get("approximate") else f"€{amount}")
    return " / ".join(out) or None


def _sar(s: dict | None) -> str | None:
    if not s:
        return None
    parts = []
    if s.get("head_w_kg"):
        parts.append(f"{num(s['head_w_kg'])} W/kg (head)")
    if s.get("body_w_kg"):
        parts.append(f"{num(s['body_w_kg'])} W/kg (body)")
    return ", ".join(parts) or None


def _charging(c: dict) -> str:
    head = f"{num(c['watts'])}W {c['method']}" if c.get("watts") else cap(c["method"])
    parts = [head, *(c.get("standards") or []), *(c.get("times") or []), *(c.get("other") or [])]
    return scoped(", ".join(parts), c.get("scope"))


def _display_type(t: dict) -> str:
    parts = [t["technology"]] if t.get("technology") else []  # optional in the schema
    if t.get("colors"):
        parts.append(f"{t['colors']} colors")
    if t.get("refresh_hz"):
        parts.append("-".join(num(x) for x in t["refresh_hz"]) + "Hz")
    if t.get("pwm_hz"):
        parts.append(f"{num(t['pwm_hz'])}Hz PWM")
    elif t.get("pwm"):
        parts.append("PWM")
    parts.extend(t.get("hdr") or [])
    for b in t.get("brightness") or []:
        s = f"{num(b['nits'])} nits"
        if b.get("mode"):
            s += f" ({b['mode']})"
        parts.append(s + ("*" if b.get("footnote") else ""))
    parts.extend(item(i) for i in t.get("other") or [])
    return ", ".join(parts)


def _secondary(s: dict) -> str:
    parts = []
    if s.get("technology"):
        parts.append(s["technology"])
    if s.get("colors"):
        parts.append(f"{s['colors']} colors")
    if s.get("inches"):
        parts.append(f'{num(s["inches"])}"')
    if s.get("width_px") and s.get("height_px"):
        parts.append(f"{s['width_px']} x {s['height_px']} pixels")
    if s.get("aspect_ratio"):
        parts.append(f"{s['aspect_ratio']} ratio")
    if s.get("ppi"):
        parts.append(f"{num(s['ppi'])} ppi")
    if s.get("refresh_hz"):
        parts.append("-".join(num(x) for x in s["refresh_hz"]) + "Hz")
    if s.get("pwm_hz"):
        parts.append(f"{num(s['pwm_hz'])}Hz PWM")
    parts.extend(s.get("hdr") or [])
    for b in s.get("brightness") or []:
        parts.append(f"{num(b['nits'])} nits" + (f" ({b['mode']})" if b.get("mode") else ""))
    parts.extend(s.get("protection") or [])
    parts.extend(item(i) for i in s.get("other") or [])
    return f"{s['label']}: " + ", ".join(parts)


def _os(o: dict | None) -> str | None:
    if not o:
        return None
    s = " ".join(x for x in (o.get("name"), o.get("version")) if x)
    if o.get("detail"):
        s += f" ({o['detail']})"
    parts = [s]
    if o.get("upgradable_to"):
        parts.append(f"upgradable to {o['upgradable_to']}")
    if o.get("planned_upgrade_to"):
        parts.append(f"planned upgrade to {o['planned_upgrade_to']}")
    if o.get("major_upgrades"):
        parts.append(f"up to {o['major_upgrades']} major {o.get('name', '')} upgrades".replace("  ", " "))
    if o.get("skin"):
        parts.append(o["skin"])
    return lines(", ".join(parts), o.get("notes"))


def _cpu(c: dict) -> str:
    s = CORES.get(c.get("cores"), f"{c['cores']}-core") if c.get("cores") else ""
    cl = []
    for k in c.get("clusters") or []:
        t = f"{k['cores']}x"
        if k.get("ghz"):
            t += f"{num(k['ghz'])} GHz"
        if k.get("core"):
            t += f" {k['core']}"
        cl.append(t)
    if cl:
        s = f"{s} ({' & '.join(cl)})".strip()
    s = scoped(s, c.get("scope"))
    return lines(s, c.get("notes")) or s


def _card_slot(c: dict) -> str:
    if c.get("unspecified"):
        s = "Unspecified"
    elif c.get("present") is False:
        s = "No"
    else:
        s = c.get("type") or "Yes"
        if c.get("shared_with_sim"):
            s += " (uses shared SIM slot)"
        elif c.get("dedicated"):
            s += " (dedicated slot)"
    s = scoped(s, c.get("scope"))
    return lines(s, c.get("notes")) or s


def _memory_option(m: dict) -> str:
    s = size_text(m["storage"]) + " storage"
    if m.get("ram"):
        s += ", " + size_text(m["ram"]) + " RAM"
    return s


def _sim(s: dict) -> str:
    t = " + ".join(s["slots"])
    if s.get("max_active"):
        t += f", max {s['max_active']} at a time"
    t = scoped(t, s.get("scope"))
    if s.get("notes"):
        t += "; " + "; ".join(s["notes"])
    return t


def _dimensions(d: dict) -> str:
    dims = []
    if d.get("height_mm"):
        dims.append(num(d["height_mm"]))
    if d.get("width_mm"):
        dims.append(num(d["width_mm"]))
    if d.get("thickness_mm"):
        dims.append(" or ".join(num(x) for x in d["thickness_mm"]))
    s = " x ".join(dims) + " mm" if dims else ""  # a record may hold only a note, e.g. "126.1 x 50.5 x X.X mm"
    if d.get("state"):
        s = f"{cap(d['state'])}: {s}" if s else cap(d["state"])
    if d.get("notes"):
        notes = "; ".join(d["notes"])
        s = f"{s} ({notes})" if s else notes
    return s


def _build(parts: list[dict]) -> str:
    out = []
    for p in parts:
        s = " ".join(x for x in (p.get("material"), p.get("part")) if x)
        if p.get("detail"):
            s += f" ({p['detail']})"
        out.append(s)
    return cap(", ".join(out))


def _gnss(s: dict) -> str:
    t = s["system"]
    if s.get("bands"):
        t += " (" + "+".join(s["bands"]) + ")"
    return scoped(t, s.get("scope"))


def _status(st: dict) -> str:
    state = st.get("state")  # absent when the page's first words are none of the known states
    s = {"available": "Available", **STATUS}.get(state, cap(str(state)) if state else "")
    if st.get("released"):
        s += f". Released {date_long(st['released'])}"
    elif st.get("expected_release"):
        s += f". Expected release {date_long(st['expected_release'])}"
    s = s.removeprefix(". ")
    return lines(s, st.get("notes")) or s


def _battery_test(t: dict | None, old: bool = False) -> str | None:
    if not t:
        return None
    label = "Endurance rating" if old or ":" not in t["score"] else "Active use score"
    s = f"{label} {t['score']}"
    detail = [f"{k} {t[k]}h" for k in ("calls", "web", "video", "game") if t.get(k)]
    if detail:
        s += (
            " ("
            + ", ".join(
                d.replace("calls", "Calls").replace("web", "Web").replace("video", "Video").replace("game", "Gaming")
                for d in detail
            )
            + ")"
        )
    return s


def datasheet_groups(rec: dict) -> list[dict]:
    """Groups in the dataset's order, with row labels from the Datasheet README.

    A group with no data is skipped. The "Network combos" group is placed by the caller.
    """
    groups: list[dict] = []

    def add(title: str, rows: list[tuple[str, str | None]]):
        rows = [r for r in rows if r[1] not in (None, "")]
        if rows:
            groups.append({"title": title, "rows": [{"label": label, "value": v} for label, v in rows]})

    n = rec.get("network") or {}
    add(
        "Network",
        [
            ("Technology", " / ".join(n.get("technologies") or []) or None),
            ("2G bands", _bands(n.get("bands_2g"), " / ")),
            ("3G bands", _bands(n.get("bands_3g"), " / ")),
            ("4G bands", _bands(n.get("bands_4g"), ", ")),
            ("5G bands", _bands(n.get("bands_5g"), ", ")),
            ("Speed", items(n.get("speed"))),
            ("GPRS", n.get("gprs")),
            ("EDGE", n.get("edge")),
        ],
    )

    la = rec.get("launch") or {}
    ann = la.get("announced") or {}
    add(
        "Launch",
        [
            (
                "Announced",
                lines(date_long(ann.get("date")), ann.get("notes")) or ("Not announced yet" if ann else None),
            ),
            ("Status", _status(la["status"]) if la.get("status") else None),
        ],
    )

    b = rec.get("body") or {}
    add(
        "Body",
        [
            ("Dimensions", lines([_dimensions(d) for d in b.get("dimensions") or []])),
            (
                "Weight",
                lines(
                    [
                        scoped(f"{num(w['grams'])} g", w.get("scope"))
                        + (" (" + "; ".join(w["notes"]) + ")" if w.get("notes") else "")
                        for w in b.get("weight") or []
                    ]
                ),
            ),
            ("Build", _build(b["build"]) if b.get("build") else None),
            ("SIM", lines([_sim(s) for s in b.get("sim") or []])),
            (
                "Water and dust",
                lines(
                    [
                        scoped(" ".join(x for x in ("/".join(i["ratings"]), i.get("description")) if x), i.get("scope"))
                        for i in b.get("ingress") or []
                    ]
                ),
            ),
            ("Drop resistance", f"Up to {num(b['drop_resistance_m'])} m" if b.get("drop_resistance_m") else None),
            ("Military standard", ", ".join(b["military_standard"]) if b.get("military_standard") else None),
            ("Other", lines([item(i) for i in b.get("other") or []])),
        ],
    )

    d = rec.get("display") or {}
    sz = d.get("size") or {}
    size = None
    if sz.get("inches"):
        size = f"{num(sz['inches'])} inches"
        if sz.get("area_cm2"):
            size += f", {num(sz['area_cm2'])} cm²"
        if sz.get("screen_to_body_percent"):
            size += f" (~{num(sz['screen_to_body_percent'])}% screen-to-body ratio)"
    res = d.get("resolution") or {}
    resolution = None
    if res.get("width_px"):
        resolution = f"{res['width_px']} x {res['height_px']} pixels"
        if res.get("aspect_ratio"):
            resolution += f", {res['aspect_ratio']} ratio"
        if res.get("ppi"):
            resolution += f" (~{num(res['ppi'])} ppi density)"
    add(
        "Display",
        [
            ("Type", _display_type(d["type"]) if d.get("type") else None),
            ("Size", size),
            ("Resolution", resolution),
            ("Protection", items(d.get("protection"))),
            ("Second display", lines([_secondary(s) for s in d.get("secondary") or []])),
            ("Other", lines(d.get("other"))),
        ],
    )

    p = rec.get("platform") or {}
    add(
        "Platform",
        [
            ("OS", _os(p.get("os"))),
            ("Chipset", lines([chipset_long(c) for c in p.get("chipset") or []])),
            ("CPU", lines([_cpu(c) for c in p.get("cpu") or []])),
            (
                "GPU",
                lines(
                    [
                        scoped(g_["name"] + (f" ({g_['detail']})" if g_.get("detail") else ""), g_.get("scope"))
                        for g_ in p.get("gpu") or []
                    ]
                ),
            ),
        ],
    )

    m = rec.get("memory") or {}
    add(
        "Memory",
        [
            ("Card slot", lines([_card_slot(c) for c in m.get("card_slot") or []])),
            (
                "Internal",
                lines([_memory_option(o) for o in m.get("internal") or []])
                or ("Unspecified" if m.get("internal_unspecified") else None),
            ),
            ("Storage type", ", ".join(scoped(s["name"], s.get("scope")) for s in m.get("storage_type") or []) or None),
            ("Phonebook", m.get("phonebook")),
            ("Call records", m.get("call_records")),
            ("Notes", lines(m.get("notes"))),
        ],
    )

    add("Main camera", _camera_rows(rec.get("main_camera")))
    add("Selfie camera", _camera_rows(rec.get("selfie_camera")))

    s = rec.get("sound") or {}
    ls = s.get("loudspeaker")
    loud = None
    if ls:
        if ls.get("unspecified") or "present" not in ls:
            loud = "Unspecified"
        elif not ls["present"]:
            loud = "No"
        else:
            loud = (
                "Yes, with stereo speakers"
                if ls.get("stereo")
                else ("Yes, with dual speakers" if ls.get("dual") else "Yes")
            )
            if ls.get("notes"):
                loud += " (" + "; ".join(ls["notes"]) + ")"
    jack = {"yes": "Yes", "no": "No", "unspecified": "Unspecified"}.get(s.get("jack_3_5mm") or "")
    if jack and s.get("jack_notes"):
        jack += " (" + "; ".join(s["jack_notes"]) + ")"
    add("Sound", [("Loudspeaker", loud), ("3.5 mm jack", jack), ("Other", lines(s.get("other")))])

    c = rec.get("comms") or {}
    wl = c.get("wlan")
    wlan = None
    if wl:
        if not wl.get("present"):
            wlan = "No"
        else:
            parts = ["Wi-Fi" + (" 802.11 " + "/".join(wl["standards"]) if wl.get("standards") else "")]
            if wl.get("bands"):
                parts.append(wl["bands"])
            if wl.get("features"):
                parts.append(items(wl["features"]))
            wlan = lines(", ".join(parts), wl.get("notes"))
    bt = c.get("bluetooth")
    bluetooth = None
    if bt:
        if not bt.get("present"):
            bluetooth = "No"
        else:
            bluetooth = ", ".join(x for x in [bt.get("version"), items(bt.get("features"))] if x) or "Yes"
    pos = c.get("positioning")
    positioning = None
    if pos:
        positioning = (
            "Unspecified"
            if pos.get("unspecified")
            else (
                "No"
                if pos.get("present") is False
                else (", ".join(_gnss(x) for x in pos.get("systems") or []) or "Yes")
            )
        )
    usb = c.get("usb")
    usb_t = None
    if usb:
        usb_t = (
            ", ".join(
                x
                for x in [
                    " ".join(y for y in (usb.get("connector"), usb.get("version")) if y),
                    items(usb.get("features")),
                ]
                if x
            )
            or None
        )
    add(
        "Comms",
        [
            ("Wi-Fi", wlan),
            ("Bluetooth", bluetooth),
            ("Positioning", positioning),
            ("NFC", _presence(c.get("nfc"))),
            ("Infrared", _presence(c.get("infrared"))),
            ("Radio", _presence(c.get("radio"))),
            ("USB", usb_t),
        ],
    )

    f = rec.get("features") or {}
    sensors = items(f.get("sensors")) or (
        "Unspecified sensors" if f.get("sensors_unspecified") else ("No" if f.get("no_sensors") else None)
    )
    add(
        "Features",
        [
            ("Sensors", sensors),
            ("Messaging", ", ".join(f["messaging"]) if f.get("messaging") else None),
            ("Games", f.get("games")),
            ("Java", f.get("java")),
            ("Other", lines(f.get("other"))),
        ],
    )

    bat = rec.get("battery") or {}
    btype = []
    for t in bat.get("type") or []:
        s_ = " ".join(x for x in (t.get("chemistry"), f"{num(t['mah'])} mAh" if t.get("mah") else None) if x)
        if t.get("removable"):
            s_ += ", removable"
        s_ = scoped(s_, t.get("scope"))
        if t.get("notes"):
            s_ += "; " + "; ".join(t["notes"])
        btype.append(s_)
    notes = list(bat.get("notes") or [])
    if bat.get("bypass_charging") and not any("ypass" in x for x in notes):
        notes.insert(0, "Bypass charging")
    add(
        "Battery",
        [
            ("Battery", lines(btype)),
            ("Charging", lines([_charging(x) for x in bat.get("charging") or []])),
            ("Notes", lines(notes)),
        ],
    )

    mi = rec.get("misc") or {}
    add(
        "Misc",
        [
            ("Colors", ", ".join(mi["colors"]) if mi.get("colors") else None),
            ("Models", ", ".join(mi["models"]) if mi.get("models") else None),
            ("SAR (US)", _sar(mi.get("sar_us"))),
            ("SAR (EU)", _sar(mi.get("sar_eu"))),
            ("Price", _euros(g(mi, "price", "amounts"))),
        ],
    )

    t = rec.get("tests") or {}
    perf = [
        f"{x['name']}: {num(x['score'])}{(' ' + x['unit']) if x.get('unit') else ''}"
        + (f" ({x['version']})" if x.get("version") else "")
        for x in t.get("performance") or []
    ]
    loud_t = None
    if t.get("loudspeaker_lufs") is not None:
        loud_t = f"{num(t['loudspeaker_lufs'])} LUFS" + (
            f" ({t['loudspeaker_rating']})" if t.get("loudspeaker_rating") else ""
        )
    add(
        "Tests",
        [
            ("Performance", lines(perf)),
            ("Display", f"{num(t['display_nits'])} nits max brightness (measured)" if t.get("display_nits") else None),
            ("Loudspeaker", loud_t),
            ("Battery", lines(_battery_test(t.get("battery")), _battery_test(t.get("battery_old"), old=True))),
        ],
    )

    eu = rec.get("eu_label") or {}
    eb = None
    if eu.get("battery_endurance") or eu.get("battery_cycles"):
        eb = ", ".join(
            x
            for x in [
                f"{eu['battery_endurance']}h endurance" if eu.get("battery_endurance") else None,
                f"{num(eu['battery_cycles'])} cycles" if eu.get("battery_cycles") else None,
            ]
            if x
        )
    ff = None
    if eu.get("free_fall_class"):
        ff = f"Class {eu['free_fall_class']}" + (
            f" ({num(eu['free_fall_falls'])} falls)" if eu.get("free_fall_falls") else ""
        )
    add(
        "EU label",
        [
            ("Energy", f"Class {eu['energy_class']}" if eu.get("energy_class") else None),
            ("Battery", eb),
            ("Free fall", ff),
            ("Repairability", f"Class {eu['repairability_class']}" if eu.get("repairability_class") else None),
        ],
    )
    return groups
