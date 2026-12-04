"""`python -m src.parsers.products`: what is parsed, written and reported (products.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import hashlib
import json

import pytest

from src.common.errors import InputError
from src.parsers import products
from tests.parsers.fixtures import (
    build_snapshot,
    listing,
    read_jsonl,
    sponsored_tile,
    tile,
)

APPLE = [[tile(1, "Apple One"), tile(2, "Apple Two", link=False)], [tile(3, "Apple Three")]]
LENOVO_2023 = [[tile(10, "Lenovo One", rating=("4", "12", None, "80"), energy="B")]]


@pytest.fixture(name="snapshots")
def snapshots_fixture(monkeypatch, tmp_path):
    monkeypatch.setattr(products, "SNAPSHOTS_DIR", tmp_path / "snapshots")
    monkeypatch.setattr(products, "OUT_DIR", tmp_path / "parsed")
    monkeypatch.setattr(products, "ROOT", tmp_path)
    return tmp_path


def parsed(root, name, date="2026-11-20"):
    return read_jsonl(root / "parsed" / date / f"{name}.jsonl")


def test_the_three_collections(snapshots, capsys):
    build_snapshot(snapshots, {"apple-1860030": APPLE, "lenovo-1860041-2023": LENOVO_2023}, 4)
    assert products.main([]) == 0
    out = capsys.readouterr().out
    assert "slices 2, pages 3, products 4" in out
    assert "written to parsed/2026-11-20/" in out
    items = parsed(snapshots, "products")
    assert [p["id"] for p in items] == [1, 2, 3, 10]
    apple, lenovo = items[0], items[3]
    assert (apple["brand"], apple["brand_id"]) == ("Apple", 1860030)
    assert apple["occurrences"][0]["position"] == 1
    assert items[2]["occurrences"][0]["page"] == 2
    assert (lenovo["brand"], lenovo["occurrences"][0]["year"]) == ("Lenovo", 2023)
    assert "year" not in apple["occurrences"][0]  # only slices split by year have one
    assert [s["key"] for s in parsed(snapshots, "slices")] == [
        "apple-1860030",
        "lenovo-1860041-2023",
    ]
    assert parsed(snapshots, "slices")[0] == {
        "_schema": "idealo.slice/1",
        "snapshot": "2026-11-20",
        "key": "apple-1860030",
        "label": "Apple",
        "brand_id": 1860030,
        "brand": "Apple",
        "announced": 3,
        "pages": 2,
        "products": 3,
    }
    pages = parsed(snapshots, "pages")
    assert pages[0]["product_ids"] == [1, 2]
    assert pages[0]["sha256"] == hashlib.sha256(listing(APPLE[0])).hexdigest()
    assert pages[0]["file"] == "apple-1860030/page-0001.html"


def test_the_latest_snapshot_is_the_default_and_a_named_one_can_be_chosen(snapshots):
    build_snapshot(snapshots, {"apple-1860030": APPLE}, date="2026-11-19")
    build_snapshot(snapshots, {"apple-1860030": [[tile(9, "Apple Nine")]]}, date="2026-11-21")
    assert products.main([]) == 0
    assert [p["id"] for p in parsed(snapshots, "products", "2026-11-21")] == [9]
    assert products.main(["--snapshot", "2026-11-19"]) == 0
    assert [p["id"] for p in parsed(snapshots, "products", "2026-11-19")] == [1, 2, 3]


def test_no_snapshot_to_parse(snapshots):
    with pytest.raises(InputError, match="no snapshot"):
        products.latest_snapshot()
    with pytest.raises(SystemExit, match="no snapshot"):
        products.main([])
    (snapshots / "snapshots" / "2026-11-20").mkdir(parents=True)
    with pytest.raises(SystemExit, match="no plan.json"):
        products.main(["--snapshot", "2026-11-20"])


def test_a_product_in_two_slices_has_both_occurrences(snapshots):
    build_snapshot(snapshots, {"apple-1860030": APPLE, "other-1860031": [[tile(1, "Apple One")]]})
    assert products.main([]) == 0
    first = parsed(snapshots, "products")[0]
    assert [o["slice"] for o in first["occurrences"]] == ["apple-1860030", "other-1860031"]
    assert first["brand"] == "Apple"  # the first slice's


def test_a_product_that_differs_between_slices_is_a_problem(snapshots, capsys):
    build_snapshot(
        snapshots, {"apple-1860030": APPLE, "other-1860031": [[tile(1, "Apple One", offers=2)]]}
    )
    assert products.main([]) == 1
    assert "product 1: its tiles differ" in capsys.readouterr().out
    assert (snapshots / "parsed" / "2026-11-20" / "products.jsonl").exists()  # written anyway


def test_a_page_changed_after_saving_is_a_problem(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE})
    page = directory / "apple-1860030" / "page-0001.html"
    page.write_bytes(page.read_bytes() + b"<!-- edited -->")
    assert products.main([]) == 1
    assert "does not match its sha256" in capsys.readouterr().out


def test_tiles_that_do_not_match_the_manifest_or_the_data_layer_are_problems(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE})
    manifest = directory / "apple-1860030" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["pages"]["1"]["items"] = 5
    manifest.write_text(json.dumps(raw))
    page = directory / "apple-1860030" / "page-0002.html"
    page.write_bytes(listing(APPLE[1], ids=[999]))
    raw["pages"]["2"]["sha256"] = hashlib.sha256(page.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(raw))
    assert products.main([]) == 1
    out = capsys.readouterr().out
    assert "2 products and 0 sponsored tiles, the manifest says 5 tiles" in out
    assert "not the products the page announces" in out


def test_a_slice_whose_tiles_are_fewer_than_announced_is_a_problem(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE}, 3)
    manifest = directory / "apple-1860030" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["total"] = 40
    manifest.write_text(json.dumps(raw))
    assert products.main([]) == 1
    out = capsys.readouterr().out
    assert "3 products, the site announced 40" in out
    assert "the slices announce 40 products, the catalogue 3" in out


def test_an_unknown_announced_count_is_the_plans(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE}, 3)
    manifest = directory / "apple-1860030" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["total"] = None  # the site had not said: the manifest has the key with null
    manifest.write_text(json.dumps(raw))
    plan = directory / "plan.json"
    raw = json.loads(plan.read_text())
    raw["slices"][0]["count"] = 40
    plan.write_text(json.dumps(raw))
    assert products.main([]) == 1
    assert "3 products, the site announced 40" in capsys.readouterr().out


def test_a_page_file_that_is_missing_is_a_problem(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE}, 3)
    (directory / "apple-1860030" / "page-0001.html").unlink()
    assert products.main([]) == 1  # reported, files written, not a traceback
    assert "page-0001.html: the manifest lists it, the file is not there" in capsys.readouterr().out
    assert (snapshots / "parsed" / "2026-11-20" / "products.jsonl").exists()


def test_a_slice_never_fetched_is_a_problem(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE, "other-1860031": APPLE})
    (directory / "other-1860031" / "manifest.json").unlink()
    assert products.main([]) == 1
    assert "other-1860031: not fetched" in capsys.readouterr().out


def test_invalid_documents_write_nothing(snapshots, capsys):
    build_snapshot(snapshots, {"apple-1860030": [[tile(1, "Apple One", offers=1, price="€ 5,00")]]})
    html = snapshots / "snapshots/2026-11-20/apple-1860030/page-0001.html"
    # a price "from" with one offer is not valid: force it by editing before the manifest is read
    html.write_bytes(
        html.read_bytes().replace(
            b"<span>\xe2\x82\xac 5,00</span>",
            b"<span>a partire da</span><span>\xe2\x82\xac 5,00</span>",
        )
    )
    manifest = json.loads((html.parent / "manifest.json").read_text())
    manifest["pages"]["1"]["sha256"] = hashlib.sha256(html.read_bytes()).hexdigest()
    (html.parent / "manifest.json").write_text(json.dumps(manifest))
    assert products.main([]) == 1
    out = capsys.readouterr().out
    assert "a partire da' with a single offer" in out
    assert "nothing written" in out
    assert not (snapshots / "parsed").exists()


def test_validate_rejects_a_document_the_model_would_change():
    docs = {
        "slices": [
            {
                "_schema": "idealo.slice/1",
                "snapshot": "2026-11-20",
                "key": "a",
                "label": "A",
                "brand_id": 1,
                "brand": "A",
                "pages": 1,
                "products": 1.0,
            }
        ],
        "pages": [],
        "products": [],
    }
    _, errors = products.validate(docs)
    assert errors and "slices a" in errors[0]


def test_a_failed_write_leaves_no_partial_files(snapshots, monkeypatch):
    target = snapshots / "parsed" / "x"
    original = products.Path.replace

    def boom(self, target_):
        if self.name == "pages.jsonl.part":
            raise OSError("disk full")
        return original(self, target_)

    monkeypatch.setattr(products.Path, "replace", boom)
    with pytest.raises(OSError):
        products.write({"slices": [], "pages": [], "products": []}, target)
    assert not list(target.glob("*.part"))


def test_the_report_counts_fields_and_unrecognized_items(snapshots, capsys):
    build_snapshot(
        snapshots,
        {
            "apple-1860030": [
                [tile(1, "A", description="Notebook AI, 14 Pollici, Mystery item, 1,4 kg")]
            ]
        },
    )
    products.main([])
    out = capsys.readouterr().out
    assert "specs.weight_kg" in out
    assert "unrecognized description item 'Mystery item': 1" in out


def test_a_tile_that_cannot_be_parsed_is_a_problem_not_a_crash(snapshots, capsys):
    directory = build_snapshot(snapshots, {"apple-1860030": APPLE})
    page = directory / "apple-1860030" / "page-0001.html"
    page.write_bytes(page.read_bytes().replace(b'data-testid="result-item-image"', b"", 1))
    manifest = directory / "apple-1860030" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["pages"]["1"]["sha256"] = hashlib.sha256(page.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(raw))
    assert products.main([]) == 1
    out = capsys.readouterr().out
    assert "page-0001.html: tile 1: picture not found" in out
    assert "1 products and 0 sponsored tiles, the manifest says 2 tiles" in out
    items = parsed(snapshots, "products")
    assert [p["id"] for p in items] == [2, 3]
    assert items[0]["occurrences"][0]["position"] == 2  # still where it is on the page


def test_the_year_of_a_slice_comes_from_its_key():
    assert products.slice_year("lenovo-1860041-2024") == 2024
    assert products.slice_year("apple-1860030") is None
    assert products.slice_year("brand-2023-1860030") is None  # a year in the name is not a year


def test_a_sponsored_tile_is_counted_not_parsed(snapshots, capsys):
    # the advert sits among the page's tiles, so it takes a position
    page = [tile(1, "Apple One"), sponsored_tile(2), tile(2, "Apple Two")]
    build_snapshot(snapshots, {"apple-1860030": [page]}, 2)
    assert products.main([]) == 0  # no problem: 2 products + 1 advert = the 3 tiles of the page
    items = parsed(snapshots, "products")
    assert [(p["id"], p["occurrences"][0]["position"]) for p in items] == [(1, 1), (2, 3)]
    doc = parsed(snapshots, "pages")[0]
    assert (doc["items"], doc["sponsored"], doc["product_ids"]) == (2, 1, [1, 2])
    assert parsed(snapshots, "slices")[0]["products"] == 2
    assert "problem" not in capsys.readouterr().out


def test_a_page_without_an_advert_has_no_sponsored_field(snapshots):
    build_snapshot(snapshots, {"apple-1860030": APPLE}, 3)
    products.main([])
    assert all("sponsored" not in page for page in parsed(snapshots, "pages"))


def test_a_sponsored_tile_the_manifest_did_not_count_is_a_problem(snapshots, capsys):
    directory = build_snapshot(
        snapshots, {"apple-1860030": [[tile(1, "One"), sponsored_tile()]]}, 1
    )
    manifest = directory / "apple-1860030" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["pages"]["1"]["items"] = 1
    manifest.write_text(json.dumps(raw))
    assert products.main([]) == 1
    assert "1 products and 1 sponsored tiles, the manifest says 1 tiles" in capsys.readouterr().out
