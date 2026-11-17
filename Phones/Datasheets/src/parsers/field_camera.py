"""Field parsers of the camera rows: modules (resolution, aperture, focal length, ...) and video."""

from __future__ import annotations

import re

from .field_helpers import NUM, items_of, n, presence, scoped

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
        if (mm := re.fullmatch(rf"({NUM}) MP(?: (.+))?", p)) and "mp" not in m:
            m["mp"] = n(mm.group(1))  # a second MP figure is kept as written, in `other`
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
