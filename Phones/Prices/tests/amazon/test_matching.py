"""`python -m src.amazon.matching`: what is decided, written and printed (matching.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import csv

import pytest

from src.amazon import matching
from src.amazon.makers import Makers
from tests.amazon.fixtures import product, read_jsonl
from tests.matching import fixtures as phones
from tests.matching.fixtures import GB8, GB256, write_acme_datasheets, write_jsonl
from tests.matching.fixtures import product as idealo_product

PRODUCTS = [
    product("B000000001", "Acme Phone 1", storage=GB256, ram=GB8),
    product("B000000002", "Acme Phone 1"),
    product("B000000003", "Acme Zed", title="Acme Zed", display={"inches": 6.5}, battery_mah=5000),
    product("B000000004", "Other Thing", brand="Other"),
    product("B000000005", None, title="Smartphone"),
    product("B000000006", "Acme Zed One", brand="Acme", battery_mah=9000),
]


@pytest.fixture(name="env")
def env_fixture(monkeypatch, tmp_path):
    """Amazon's parsed folder, a Datasheets folder, no idealo snapshot, and the project root."""
    amazon = tmp_path / "amazon"
    amazon.mkdir()
    write_jsonl(amazon / "products.jsonl", PRODUCTS)
    write_acme_datasheets(tmp_path / "Datasheets")
    monkeypatch.setattr(matching, "PARSED_DIR", tmp_path / "parsed")  # idealo's: not there
    monkeypatch.setattr(matching, "ROOT", tmp_path)
    return tmp_path


def run(env, *extra):
    return matching.main(
        ["--directory", str(env / "amazon"), "--datasheets", str(env / "Datasheets"), *extra]
    )


def matches(env):
    return {d["asin"]: d for d in read_jsonl(env / "amazon" / "matches.jsonl")}


def test_every_listing_gets_a_document(env, capsys):
    assert run(env) == 0
    found = matches(env)
    assert list(found) == [p["asin"] for p in PRODUCTS]
    first = found["B000000001"]
    assert (first["status"], first["gsmarena_id"], first["slug"]) == (
        "matched",
        1,
        "acme_phone_1-1",
    )
    assert first["_schema"] == "amazon.match/1" and first["name"] == "Acme Phone 1"
    assert first["memory"] == {"ram_gb": 8, "storage_gb": 256}  # the title's sizes, the datasheet's
    assert {f["name"] for f in first["facts"]} >= {"memory"}
    assert all("amazon" in f or f["name"] == "year" for f in first["facts"])
    assert "memory" not in found["B000000002"]  # the title gives no storage
    assert found["B000000003"]["status"] == "ambiguous"  # Zed One or Zed Two: a close call
    assert found["B000000004"] == {
        "_schema": "amazon.match/1",
        "asin": "B000000004",
        "name": "Other Thing",
        "brand": "Other",
        "status": "unmatched",
        "reason": "no_candidate",
    }
    out = capsys.readouterr().out
    assert "written to amazon/" in out and "memory configuration: 1 of 2 matched" in out
    assert "unmatched: {'no_candidate': 1, 'no_name': 1" in out


def test_a_listing_with_no_name_is_unmatched_for_that_reason(env):
    assert run(env) == 0
    assert matches(env)["B000000005"] == {
        "_schema": "amazon.match/1",
        "asin": "B000000005",
        "brand": "Acme",
        "status": "unmatched",
        "reason": "no_name",
    }


def test_the_makers_name_is_found_from_the_listings_name(env):
    write_jsonl(
        env / "amazon" / "products.jsonl",
        [product("B000000001", "Acme Phone 1", brand="Phone")],  # the scraper's guess
    )
    assert run(env) == 0
    doc = matches(env)["B000000001"]
    assert (doc["brand"], doc["status"]) == ("Acme", "matched")


def test_idealo_teaches_the_colours(env):
    idealo = env / "parsed" / "2026-11-20"
    idealo.mkdir(parents=True)
    # idealo sells the same phone twice, once in a colour: 'blu' is a colour
    write_jsonl(
        idealo / "products.jsonl",
        [
            idealo_product("Acme Phone 1", pid=1),
            idealo_product("Acme Phone 1 Blu", pid=2),
            idealo_product("Acme Phone 1", pid=3),
            idealo_product("Acme Phone 1 Blu", pid=4),
        ],
    )
    write_jsonl(
        env / "amazon" / "products.jsonl",
        [product("B000000001", "Acme Phone 1 Blu", display={"inches": 6.5}, battery_mah=5000)],
    )
    assert run(env) == 0
    doc = matches(env)["B000000001"]
    assert doc["confidence"] == "high" and doc["left_over"] == ["blu"]
    assert run(env, "--idealo", "2026-11-20") == 0


def test_without_idealo_the_run_goes_on_and_says_so(env, caplog):
    assert run(env) == 0
    assert "no idealo products" in caplog.text
    assert matching.idealo_products("1999-01-01") == []


def test_the_listing_is_put_in_the_shape_of_an_idealo_product():
    makers = Makers([phones.device(1, "Acme Phone 1")])
    shaped = matching.as_idealo(PRODUCTS[0], makers)
    assert shaped == {
        "id": "B000000001",
        "name": "Acme Phone 1",
        "brand": "Acme",
        "specs": {"storage": GB256, "ram": GB8},
        "occurrences": [{}],
    }
    assert matching.as_idealo(PRODUCTS[4], makers)["name"] == ""


def test_the_table_has_the_listing_next_to_its_phone(env):
    write_jsonl(
        env / "amazon" / "products.jsonl",
        [*PRODUCTS[:1], product("B000000009", "Acme Phone 1", title="=SUM(A1) Acme Phone 1")],
    )
    assert run(env) == 0
    rows = list(csv.DictReader((env / "amazon" / "matches.csv").open(encoding="utf-8")))
    assert [r["asin"] for r in rows] == ["B000000001", "B000000009"]
    first = rows[0]
    assert first["amazon_title"] == "Acme Phone 1 256GB" and first["status"] == "matched"
    assert first["amazon_url"] == "https://www.amazon.it/dp/B000000001"
    assert (first["gsmarena_id"], first["gsmarena_name"]) == ("1", "Acme Phone 1")
    assert first["gsmarena_memory"] == "8/256 GB" and first["price_eur"] == "299.0"
    assert first["gsmarena_url"] == "https://www.gsmarena.com/acme_phone_1-1.php"
    assert rows[1]["amazon_title"] == "'=SUM(A1) Acme Phone 1"  # not a formula to a spreadsheet


def test_the_table_of_nothing_is_its_header():
    assert matching.table([], []).startswith("asin,amazon_title,amazon_url,price_eur")


def test_invalid_documents_write_nothing(env, monkeypatch, capsys):
    monkeypatch.setattr(matching, "validate", lambda docs: (docs, ["match B000000001: bad"]))
    assert run(env) == 1
    assert "nothing written" in capsys.readouterr().out
    assert not (env / "amazon" / "matches.jsonl").exists()


def test_the_models_refuse_what_is_not_consistent():
    base = {"_schema": "amazon.match/1", "asin": "B000000001", "brand": "A"}
    named = {**base, "name": "N"}
    for doc, why in [
        ({**named, "status": "matched"}, "gsmarena_id and a slug"),
        ({**named, "status": "unmatched"}, "says why"),
        ({**named, "status": "unmatched", "reason": "no_name"}, "exactly when"),
        ({**base, "status": "unmatched", "reason": "low_score"}, "exactly when"),
        ({**named, "status": "ambiguous", "confidence": "high"}, "only a match"),
        ({**named, "status": "ambiguous", "memory": {"storage_gb": 8}}, "only a match"),
    ]:
        _, errors = matching.validate([doc])
        assert len(errors) == 1 and why in errors[0], doc


def test_a_document_the_model_would_change_is_an_error():
    doc = {
        "_schema": "amazon.match/1",
        "asin": "B000000001",
        "name": "A",
        "brand": "B",
        "status": "unmatched",
        "reason": "low_score",
        "score": "5.0",
    }
    _, errors = matching.validate([doc])
    assert len(errors) == 1 and "changed by the model" in errors[0]


def test_missing_inputs_are_said_not_a_traceback(env):
    with pytest.raises(SystemExit, match="no products.jsonl"):
        matching.main(["--directory", str(env / "nowhere"), "--datasheets", str(env)])
    with pytest.raises(SystemExit, match="no devices.jsonl"):
        matching.main(["--directory", str(env / "amazon"), "--datasheets", str(env / "nowhere")])


def test_a_failed_write_leaves_no_partial_files(tmp_path, monkeypatch):
    original = matching.Path.replace

    def boom(self, target):
        if self.name == "matches.csv.part":
            raise OSError("disk full")
        return original(self, target)

    monkeypatch.setattr(matching.Path, "replace", boom)
    with pytest.raises(OSError):
        matching.write([], "header", tmp_path)
    assert not list(tmp_path.glob("*"))
