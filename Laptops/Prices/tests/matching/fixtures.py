"""Synthetic idealo products and library entries for the matching tests."""

# pylint: disable=missing-function-docstring,too-many-arguments

import json
from pathlib import Path

from src.matching.pool import Notebook


def product(
    pid: int = 1,
    name: str = "Lenovo ThinkPad E14 G6 21M3002BGE",
    brand: str = "Lenovo",
    *,
    processor: str | None = "Intel Core Ultra 7 155U",
    graphics: str | None = None,
    inches: float | None = 14,
    weight: float | None = 1.4,
    price: float = 999.0,
) -> dict:
    """A parsed idealo product with the fields the matching reads."""
    specs: dict = {"category": "Notebook business"}
    display = {}
    if inches:
        display["inches"] = inches
    if display:
        specs["display"] = display
    if processor:
        specs["processor"] = processor
    if graphics:
        specs["graphics"] = graphics
    if weight:
        specs["weight_kg"] = weight
    return {
        "id": pid,
        "name": name,
        "brand": brand,
        "url": f"https://www.idealo.it/confronta-prezzi/{pid}/x.html",
        "price": {"amount": price, "currency": "EUR"},
        "specs": specs,
    }


def notebook(
    nbc_id: int = 100,
    name: str = "Lenovo ThinkPad E14 G6",
    manufacturer: str = "Lenovo",
    *,
    date: str = "2025-06-01",
    category: str | None = "Office",
    inches: float | None = 14.0,
    cpu: str | None = "Meteor Lake-U Ultra 7 155U",
    gpu: str | None = None,
    weight_kg: float | None = 1.5,
) -> Notebook:
    return Notebook(
        nbc_id=nbc_id,
        url=f"https://www.notebookcheck.net/{name.replace(' ', '-')}.{nbc_id}.0.html",
        name=name,
        manufacturer=manufacturer,
        date=date,
        category=category,
        inches=inches,
        cpu=cpu,
        gpu=gpu,
        weight_kg=weight_kg,
    )


def library_doc(nb: Notebook) -> dict:
    """A notebook as a line of Datasheets' library.jsonl."""
    doc = {
        "_schema": "notebookcheck.library/1",
        "snapshot": "2026-11-29",
        "id": nb.nbc_id,
        "url": nb.url,
        "name": nb.name,
        "manufacturer": nb.manufacturer,
        "date": nb.date,
    }
    for key, value in (
        ("category", nb.category),
        ("display_inches", nb.inches),
        ("cpu", nb.cpu),
        ("gpu", nb.gpu),
        ("weight_kg", nb.weight_kg),
    ):
        if value is not None:
            doc[key] = value
    return doc


def write_library(path: Path, notebooks: list[Notebook]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(library_doc(n)) + "\n" for n in notebooks), encoding="utf-8")


def write_products(directory: Path, products: list[dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "products.jsonl").write_text(
        "".join(json.dumps(p) + "\n" for p in products), encoding="utf-8"
    )
