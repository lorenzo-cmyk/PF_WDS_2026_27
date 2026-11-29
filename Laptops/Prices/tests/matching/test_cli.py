"""`python -m src.matching`: what is decided, written and reported (cli.py)."""

# pylint: disable=missing-function-docstring,redefined-outer-name

import csv
import io
import json

import pytest

from src.matching import cli
from .fixtures import notebook, product, write_library, write_products

E14 = notebook(100, "Lenovo ThinkPad E14 G6")
E14_G5 = notebook(102, "Lenovo ThinkPad E14 G5")
PRODUCTS = [
    product(1, "Lenovo ThinkPad E14 G6 21M3002BGE"),  # matched
    product(2, "Lenovo ThinkPad E14 G6"),  # matched, to the same page
    product(3, "Lenovo ThinkPad E14 G7 21Y6000PGE"),  # ambiguous or unmatched: another generation
    product(4, "Medion Akoya E14", brand="Medion"),  # no entry of the brand
]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    parsed = tmp_path / "parsed"
    snapshot = parsed / "2026-11-29"
    write_products(snapshot, PRODUCTS)
    library = tmp_path / "library.jsonl"
    write_library(library, [E14, E14_G5])
    monkeypatch.setattr(cli, "PARSED_DIR", parsed)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    return tmp_path, snapshot, library


def run(world_, *extra):
    tmp, _, library = world_
    return cli.main(["--library", str(library), "--overrides", str(tmp / "overrides.tsv"), *extra])


def read(snapshot, name="matches.jsonl"):
    return [json.loads(line) for line in (snapshot / name).read_text(encoding="utf-8").splitlines()]


def test_the_three_files_and_the_report(world, capsys):
    assert run(world) == 0
    out = capsys.readouterr().out
    docs = {d["idealo_id"]: d for d in read(world[1])}
    assert docs[1]["status"] == docs[2]["status"] == "matched"
    assert docs[1]["nbc_id"] == docs[2]["nbc_id"] == 100
    assert docs[4]["status"] == "unmatched" and docs[4]["reason"] == "no_candidate"
    assert docs[3]["status"] != "matched"
    assert "Notebookcheck pages: 1 for the 2 matched products" in out
    assert "no notebook of the brand on Notebookcheck: 1 products, Medion 1" in out
    assert (world[1] / "matches.csv").is_file() and (world[1] / "review.tsv").is_file()


def test_the_table_puts_the_idealo_side_next_to_the_page(world):
    run(world)
    rows = list(csv.DictReader(io.StringIO((world[1] / "matches.csv").read_text(encoding="utf-8"))))
    first = next(r for r in rows if r["idealo_id"] == "1")
    assert first["status"] == "matched" and first["nbc_id"] == "100"
    assert first["nbc_url"].endswith(".100.0.html") and first["price_eur"] == "999.0"
    assert first["idealo_url"].startswith("https://www.idealo.it/")
    assert len(rows) == len(PRODUCTS)


def test_the_review_list_holds_the_close_calls_only(world):
    run(world)
    lines = (world[1] / "review.tsv").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("idealo_id\tname\tstatus")
    ids = {line.split("\t")[0] for line in lines[1:]}
    assert "1" not in ids and "4" not in ids  # a match, and a product with nothing close


def test_an_override_wins_and_is_marked(world):
    tmp, snapshot, _ = world
    (tmp / "overrides.tsv").write_text(
        "3\t102\ta person looked\n4\tnone\tnot reviewed\n", encoding="utf-8"
    )
    assert run(world) == 0
    docs = {d["idealo_id"]: d for d in read(snapshot)}
    assert (docs[3]["status"], docs[3]["method"], docs[3]["nbc_id"], docs[3]["note"]) == (
        "matched",
        "override",
        102,
        "a person looked",
    )
    assert docs[3]["facts"] and "confidence" not in docs[3]
    assert (docs[4]["status"], docs[4]["method"], docs[4]["note"]) == (
        "unmatched",
        "override",
        "not reviewed",
    )


def test_an_override_for_an_entry_that_is_not_there_is_a_problem_but_files_are_written(
    world, capsys
):
    tmp, snapshot, _ = world
    (tmp / "overrides.tsv").write_text("3\t999\n", encoding="utf-8")
    assert run(world) == 1
    assert "override 3: no library entry 999" in capsys.readouterr().out
    assert next(d for d in read(snapshot) if d["idealo_id"] == 3)["method"] == "algorithm"


def test_an_override_for_a_product_that_is_not_in_the_snapshot_is_noted(world, capsys):
    (world[0] / "overrides.tsv").write_text("999\tnone\n", encoding="utf-8")
    assert run(world) == 0
    assert "note: override 999 is for a product not in 2026-11-29" in capsys.readouterr().out


def test_a_bad_overrides_file_stops_the_run(world):
    (world[0] / "overrides.tsv").write_text("nonsense\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="expected"):
        run(world)
    assert not (world[1] / "matches.jsonl").exists()


def test_the_snapshot_can_be_named(world):
    assert run(world, "--snapshot", "2026-11-29") == 0


def test_the_inputs_must_be_there(world, tmp_path):
    with pytest.raises(SystemExit, match="no products.jsonl"):
        run(world, "--snapshot", "1999-01-01")
    with pytest.raises(SystemExit, match="python -m src.parsers.library"):
        cli.main(["--library", str(tmp_path / "nope.jsonl")])


def test_without_a_parsed_snapshot_the_run_says_what_to_run_first(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "PARSED_DIR", tmp_path / "empty")
    with pytest.raises(SystemExit, match="src.parsers.products"):
        cli.main(["--library", str(tmp_path / "x.jsonl")])


def test_nothing_is_written_when_a_document_is_invalid(world, monkeypatch, capsys):
    real = cli.match_doc

    def broken(*args):
        doc = real(*args)
        doc["surprise"] = 1  # the model forbids unknown fields
        return doc

    monkeypatch.setattr(cli, "match_doc", broken)
    assert run(world) == 1
    assert "nothing written" in capsys.readouterr().out
    assert not (world[1] / "matches.jsonl").exists()


def test_pages_counts_the_distinct_entries():
    docs = [
        {"status": "matched", "nbc_id": 1},
        {"status": "matched", "nbc_id": 1},
        {
            "status": "ambiguous",
            "candidates": [
                {"nbc_id": 1, "score": 5.0},
                {"nbc_id": 2, "score": 4.0},
                {"nbc_id": 3, "score": 3.5},
            ],
        },
        {"status": "ambiguous", "candidates": [{"nbc_id": 4, "score": 2.8}]},  # too far off
        {"status": "unmatched", "candidates": [{"nbc_id": 9, "score": 4.0}]},
    ]
    assert cli.pages(docs) == ({1}, {2})  # the best two of an ambiguous product, not yet matched


def test_page_rows_list_the_matched_pages_first_then_the_candidates():
    def candidate(nbc_id):
        return {"nbc_id": nbc_id, "url": f"https://www.notebookcheck.net/N{nbc_id}.{nbc_id}.0.html",
                "name": f"N {nbc_id}", "score": 4.0}  # fmt: skip

    docs = [
        {"status": "matched", "nbc_id": 5, "nbc_name": "N 5", "url": candidate(5)["url"]},
        {"status": "matched", "nbc_id": 2, "nbc_name": "N 2", "url": candidate(2)["url"]},
        {"status": "matched", "nbc_id": 2, "nbc_name": "N 2", "url": candidate(2)["url"]},
        {"status": "ambiguous", "candidates": [candidate(9), candidate(5), candidate(7)]},
    ]
    rows = cli.page_rows(docs)
    assert rows[0].startswith("# url")  # a comment: Datasheets skips it
    assert [row.split("\t")[1:4] for row in rows[1:]] == [
        ["2", "matched", "2"],  # the page the most products point at first
        ["5", "matched", "1"],
        ["9", "candidate", "0"],  # only the best two of the ambiguous, and not a matched page again
    ]
    assert rows[1].split("\t")[0] == "https://www.notebookcheck.net/N2.2.0.html"
