"""`python -m src.amazon.products`: what is parsed, written and reported (products.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json

import pytest

from src.amazon import products
from src.common.errors import InputError
from tests.amazon.fixtures import read_jsonl, scraped, write_json


@pytest.fixture(name="env")
def env_fixture(tmp_path):
    """Where the catalogue is and where the parsed files go."""
    return tmp_path / "catalogue.json", tmp_path / "parsed"


def run(env, *extra):
    catalogue, out = env
    return products.main(["--input", str(catalogue), "--output", str(out), *extra])


def test_a_listing_becomes_a_typed_product():
    doc = products.parse_listing(scraped())
    assert doc == {
        "_schema": "amazon.product/1",
        "asin": "B000000001",
        "url": "https://www.amazon.it/dp/B000000001",
        "title": 'Acme Phone 1 256GB: display 6,5" con Batteria 5000mAh',
        "brand": "Acme",
        "model": "Acme Phone 1",
        "name": "Acme Phone 1",
        "specs": {
            "storage": {"amount": 256, "unit": "GB"},
            "display": {"inches": 6.5},
            "battery_mah": 5000,
        },
        "price": {"amount": 299.0, "currency": "EUR"},
        "scraped_at": "2026-11-24T12:18:12+00:00",
        "discovery_query": "Acme smartphone",
        "dedup_key": "acme|acme_phone_1|256gb",
    }


def test_the_scrapers_fields_are_kept_as_written_with_the_spaces_squashed():
    doc = products.parse_listing(scraped(brand="Smartphone ", model="Note 23  "))
    assert (doc["brand"], doc["model"]) == ("Smartphone", "Note 23")


def test_the_scrapers_storage_stands_in_where_the_title_gives_none():
    doc = products.parse_listing(scraped(title="Acme Phone 1 Nero", storage="1TB"))
    assert doc["specs"] == {"storage": {"amount": 1, "unit": "TB"}}
    assert "warnings" not in doc
    unknown = products.parse_listing(scraped(title="Acme Phone 1 Nero", storage="UNKNOWN"))
    assert "specs" not in unknown and "warnings" not in unknown


def test_a_title_and_a_scraper_that_disagree_are_told_and_the_title_wins():
    doc = products.parse_listing(scraped(title="Acme Phone 1 16GB+128GB/SD-2TB", storage="2TB"))
    assert doc["specs"]["storage"] == {"amount": 128, "unit": "GB"}
    assert doc["warnings"] == ["storage: the scraper says 2 TB, the title says 128 GB"]


def test_a_thousand_gb_is_a_terabyte_for_the_comparison():
    doc = products.parse_listing(scraped(title="Acme Phone 1 1000GB", storage="1TB"))
    assert "warnings" not in doc


def test_a_storage_that_is_not_a_size_is_told():
    doc = products.parse_listing(scraped(title="Acme Phone 1", storage="lots"))
    assert doc["warnings"] == ["storage not recognized: 'lots'"]


def test_a_field_the_parse_does_not_read_is_told():
    doc = products.parse_listing(scraped(rating=4.5))
    assert doc["warnings"] == ["field not read: rating"]


def test_a_title_with_no_name_is_told():
    doc = products.parse_listing(scraped(title="Smartphone"))
    assert "name" not in doc and doc["warnings"] == ["no name could be read from the title"]


def test_the_first_availability_is_kept_when_there_is_one():
    assert "first_available" not in products.parse_listing(scraped(amazon_first_available=None))
    doc = products.parse_listing(scraped(amazon_first_available="2026-04-27"))
    assert doc["first_available"] == "2026-04-27"


@pytest.mark.parametrize(
    "stamp,expected",
    [
        ("2026-11-24T12:18:12.656436+00:00", "2026-11-24T12:18:12+00:00"),
        ("2026-11-24T14:18:12+02:00", "2026-11-24T12:18:12+00:00"),
        ("2026-11-24T12:18:12", "2026-11-24T12:18:12+00:00"),  # no zone: it is UTC
        ("2026-11-24T12:18:12Z", "2026-11-24T12:18:12+00:00"),
    ],
)
def test_the_time_is_utc_to_the_second(stamp, expected):
    assert products.scraped_at(stamp) == expected


def test_what_is_written_and_reported(env, capsys):
    write_json(env[0], [scraped("B000000001"), scraped("B000000002", title="Smartphone")])
    assert run(env) == 0
    docs = read_jsonl(env[1] / "products.jsonl")
    assert [d["asin"] for d in docs] == ["B000000001", "B000000002"]
    out = capsys.readouterr().out
    assert "name read from the title: 1 of 2" in out and "storage: 2 of 2" in out
    assert "warnings: {'no name could be read from the title': 1}" in out


def test_a_listing_that_cannot_be_read_writes_nothing(env, capsys):
    broken = scraped("B000000002")
    del broken["price_eur"]
    write_json(env[0], [scraped("B000000001"), broken, scraped("B000000003", price=-1)])
    assert run(env) == 1
    out = capsys.readouterr().out
    assert "listing B000000002: cannot be read (KeyError" in out
    assert "product B000000003" in out and "nothing written" in out
    assert not (env[1] / "products.jsonl").exists()


def test_a_url_that_is_not_the_asins_is_invalid(env, capsys):
    write_json(env[0], [{**scraped(), "url": "https://www.amazon.it/dp/B000000009"}])
    assert run(env) == 1
    assert "url does not match the asin" in capsys.readouterr().out


def test_an_asin_twice_is_a_problem_but_the_files_are_written(env, capsys):
    write_json(env[0], [scraped("B000000001"), scraped("B000000001", price=5)])
    assert run(env) == 1
    assert "problem: asin B000000001 is there more than once" in capsys.readouterr().out
    assert len(read_jsonl(env[1] / "products.jsonl")) == 2


def test_a_time_the_parse_cannot_read_is_said(env, capsys):
    write_json(env[0], [scraped(timestamp_utc="yesterday")])
    assert run(env) == 1
    assert "cannot be read (ValueError" in capsys.readouterr().out


def test_the_catalogue_must_be_there_and_a_list_of_listings(env, tmp_path):
    with pytest.raises(SystemExit, match="no scraped catalogue"):
        run(env)
    env[0].write_text("{oops", encoding="utf-8")
    with pytest.raises(SystemExit, match="not JSON"):
        run(env)
    write_json(env[0], {"asin": "B000000001"})
    with pytest.raises(SystemExit, match="expected a list of objects"):
        run(env)
    with pytest.raises(InputError, match="no scraped catalogue"):
        products.read_catalogue(tmp_path / "nowhere.json")


def test_a_failed_write_leaves_no_partial_files(env, monkeypatch):
    write_json(env[0], [scraped()])
    original = products.Path.replace

    def boom(self, target):
        raise OSError("disk full") if self.name.endswith(".part") else original(self, target)

    monkeypatch.setattr(products.Path, "replace", boom)
    with pytest.raises(OSError):
        run(env)
    assert not list(env[1].glob("*"))


def test_the_default_output_is_shown_relative_to_the_project(monkeypatch, tmp_path, capsys):
    catalogue = tmp_path / "c.json"
    write_json(catalogue, [scraped()])
    monkeypatch.setattr(products, "ROOT", tmp_path)
    assert products.main(["--input", str(catalogue), "--output", str(tmp_path / "out")]) == 0
    assert "written to out/" in capsys.readouterr().out
    assert json.loads((tmp_path / "out" / "products.jsonl").read_text())["asin"] == "B000000001"


def test_a_listing_with_no_title_is_said_not_a_traceback(env, capsys):
    write_json(env[0], [scraped("B000000001"), {**scraped("B000000002"), "amazon_title": None}])
    assert run(env) == 1
    assert "listing B000000002: cannot be read (AttributeError" in capsys.readouterr().out
    assert not (env[1] / "products.jsonl").exists()
