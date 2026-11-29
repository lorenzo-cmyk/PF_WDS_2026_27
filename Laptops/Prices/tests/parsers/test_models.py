"""The Pydantic models and the JSON Schemas generated from them (models.py, src/schemas.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import copy

import pytest
from pydantic import ValidationError

from src import schemas
from src.matching.models import DOCUMENTS as MATCH_DOCUMENTS
from src.parsers.models import DOCUMENTS, Product

PRODUCT = {
    "_schema": "idealo.product/1",
    "snapshot": "2026-11-20",
    "id": 207643424,
    "url": "https://www.idealo.it/confronta-prezzi/207643424/lenovo-v15-g5.html",
    "brand_id": 1860030,
    "brand": "Apple",
    "name": "Lenovo V15 G5",
    "description": "Notebook AI, 16 Pollici, RAM 32 GB",
    "specs": {
        "category": "Notebook AI",
        "display": {"inches": 16},
        "ram": {"amount": 32, "unit": "GB"},
    },
    "price": {"amount": 835.9, "currency": "EUR", "from_price": True},
    "offers": 341,
    "image": {"url": "https://cdn.idealo.com/folder/Product/1/a.jpg"},
    "occurrences": [
        {
            "slice": "apple-1860030",
            "file": "apple-1860030/page-0001.html",
            "page": 1,
            "position": 1,
            "fetched_at": "2026-11-20T19:49:09+00:00",
        }
    ],
}


def product(**changes):
    doc = copy.deepcopy(PRODUCT)
    doc.update(changes)
    return doc


def test_a_valid_product():
    dumped = Product.model_validate(PRODUCT).model_dump(by_alias=True, exclude_none=True)
    assert dumped == PRODUCT


@pytest.mark.parametrize(
    "changes",
    [
        {"rating": None},  # null is not "absent"
        {"extra": 1},
        {"url": "https://www.idealo.it/confronta-prezzi/1/x.html"},  # not this product's
        {"url": "https://example.com/confronta-prezzi/207643424/x.html"},
        {"offers": 1},  # 'a partire da' with a single offer
        {"image": {"url": "https://example.com/a.jpg"}},  # not idealo's CDN
        {"occurrences": []},
        {"energy_class": "H"},
        {"badges": [{"type": "discount"}]},  # a discount has its percentage
        {"badges": [{"type": "bestseller", "discount_percent": 5}]},
        {"specs": {"ram": {"amount": 32, "unit": "KB"}}},  # a size has a known unit
        {"specs": {"display": {"aspect_ratio": "wide"}}},  # a ratio is two numbers
    ],
)
def test_an_invalid_product(changes):
    with pytest.raises(ValidationError):
        Product.model_validate(product(**changes))


def test_every_document_has_a_schema_file_that_is_up_to_date():
    files = schemas.schema_files()
    assert {path.name for path in files} == {
        f"{name}.schema.json" for name, _ in (*DOCUMENTS.values(), *MATCH_DOCUMENTS.values())
    }
    for path, content in files.items():
        assert path.read_text(encoding="utf-8") == content, f"{path.name}: run src.schemas"


def test_schemas_main_check_and_write(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(schemas, "SCHEMA_DIR", tmp_path / "schema")
    monkeypatch.setattr(schemas, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["schemas", "--check"])
    assert schemas.main() == 1  # nothing written yet
    assert "out of date" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["schemas"])
    assert schemas.main() == 0
    assert len(list((tmp_path / "schema").glob("*.json"))) == 4
    monkeypatch.setattr("sys.argv", ["schemas", "--check"])
    assert schemas.main() == 0


def test_valid_badges():
    badges = [
        {"type": "bestseller"},
        {"type": "black_friday"},
        {"type": "discount", "discount_percent": 14},
    ]
    dumped = Product.model_validate(product(badges=badges)).model_dump(
        by_alias=True, exclude_none=True
    )
    assert dumped["badges"] == badges


def test_schemas_main_takes_its_arguments(monkeypatch, tmp_path):
    monkeypatch.setattr(schemas, "SCHEMA_DIR", tmp_path / "schema")
    monkeypatch.setattr(schemas, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["schemas"])  # not what is checked
    assert schemas.main(["--check"]) == 1
    assert schemas.main([]) == 0
    assert schemas.main(["--check"]) == 0
