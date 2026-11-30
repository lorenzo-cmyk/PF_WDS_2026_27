"""A laptop record as the datasheet's groups of rows (title, rows). A row the record lacks is left out, and a
group with no rows is left out; the UI says "Not listed" for what is not there."""

from __future__ import annotations

from . import classes
from . import format as fmt

PAGE_ROWS = ("Connections", "Networking", "Camera", "Additional features")


def _rows(*pairs: tuple[str, str | None]) -> list[dict]:
    return [{"label": label, "value": value} for label, value in pairs if value]


def _cpu(s: dict) -> list[dict]:
    c = s.get("cpu") or {}
    cores = f"{c['cores']} cores, {c['threads']} threads" if c.get("cores") and c.get("threads") else None
    return _rows(
        ("Model", c.get("name")),
        ("Maker", c.get("vendor")),
        ("Class", f"{classes.CPU_CLASSES[c['class']]} ({c['class']} of 4)" if c.get("class") else None),
        ("Cores", cores),
        ("Max clock", f"{fmt.num(c['max_ghz'])} GHz" if c.get("max_ghz") else None),
    )


def _gpu(s: dict) -> list[dict]:
    c = s.get("gpu") or {}
    return _rows(
        ("Model", c.get("name")),
        ("Type", (c.get("kind") or "").capitalize() or None),
        ("Class", f"{classes.GPU_CLASSES[c['class']]} ({c['class']} of 4)" if c.get("class") else None),
        ("Video memory", fmt.gb_text(c.get("vram_gb"))),
    )


def _memory(s: dict) -> list[dict]:
    ram, sto = s.get("ram") or {}, s.get("storage") or {}
    return _rows(
        ("RAM", fmt.gb_text(ram.get("gb"))),
        ("RAM type", ram.get("type")),
        ("Storage", f"{fmt.gb_text(sto['gb'])} {sto.get('kind', '')}".strip() if sto.get("gb") else None),
    )


def _display(rec: dict) -> list[dict]:
    d = rec["specs"].get("display") or {}
    return _rows(
        ("Size", f'{fmt.num(d["inches"])}"' if d.get("inches") else None),
        ("Resolution", fmt.resolution(rec)),
        ("Aspect ratio", d.get("aspect_ratio")),
        ("Pixel density", f"{fmt.num(d['ppi'])} ppi" if d.get("ppi") else None),
        ("Panel", d.get("panel")),
        ("Surface", None if d.get("glossy") is None else "Glossy" if d["glossy"] else "Matte"),
        ("Refresh rate", f"{fmt.num(d['refresh_hz'])} Hz" if d.get("refresh_hz") else None),
    )


def _body(s: dict) -> list[dict]:
    bat, dim = s.get("battery") or {}, s.get("dimensions") or {}
    sizes = [dim.get(k) for k in ("width_mm", "depth_mm", "height_mm")]
    return _rows(
        ("Weight", f"{fmt.num(s['weight_kg'])} kg" if s.get("weight_kg") else None),
        ("Dimensions", " × ".join(fmt.num(x) for x in sizes) + " mm (W × D × H)" if all(sizes) else None),
        (
            "Battery",
            (
                f"{fmt.num(bat['wh'])} Wh" + (f", {bat['chemistry']}" if bat.get("chemistry") else "")
                if bat.get("wh")
                else None
            ),
        ),
        ("Battery life", f"{fmt.num(bat['hours'])} h (idealo)" if bat.get("hours") else None),
        ("System", s.get("os")),
    )


def _review(page: dict) -> list[dict]:
    sc = page.get("score") or {}
    ratings = ", ".join(f"{k} {v}%" for k, v in (sc.get("ratings") or {}).items() if v is not None)
    return _rows(
        (
            "Score",
            (
                f"{sc['average_percent']}% ({sc['label']})"
                if sc.get("average_percent") is not None and sc.get("label")
                else None
            ),
        ),
        ("Based on", f"{sc['reviews']} review{'s' * (sc['reviews'] != 1)}" if sc.get("reviews") else None),
        ("Ratings", ratings or None),
        ("Pros", "\n".join(page.get("pros") or []) or None),
        ("Cons", "\n".join(page.get("cons") or []) or None),
    )


def datasheet_groups(rec: dict) -> list[dict]:
    """The groups in order: Processor, Graphics, Memory and storage, Display, Body, then Connectivity
    and Notebookcheck's review, in Notebookcheck's own words."""
    s = rec["specs"]
    page = rec.get("notebookcheck") or {}
    page_rows = {r["label"]: r["text"] for r in page.get("rows", [])}
    groups = [
        ("Processor", _cpu(s)),
        ("Graphics", _gpu(s)),
        ("Memory and storage", _memory(s)),
        ("Display", _display(rec)),
        ("Body and system", _body(s)),
        ("Connectivity (Notebookcheck)", _rows(*((label, page_rows.get(label)) for label in PAGE_ROWS))),
        ("Notebookcheck's review", _review(page)),
    ]
    return [{"title": title, "rows": rows} for title, rows in groups if rows]
