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
    out = capsys.readouterr().out
    assert "warning: override 999 (not_in_snapshot): is for a product not in 2026-11-29" in out
    review = (world[1] / "review.tsv").read_text(encoding="utf-8")
    assert "999\t\toverride_not_in_snapshot" in review


def test_an_override_for_an_entry_outside_the_pool_is_reported_in_the_review_too(world, capsys):
    tmp, snapshot, _ = world
    (tmp / "overrides.tsv").write_text("3\t999\n", encoding="utf-8")
    assert run(world) == 1  # a data error: exit 1, the algorithm's answer is used
    assert "warning: override 3 (outside_pool)" in capsys.readouterr().out
    assert "3\tLenovo ThinkPad E14 G7 21Y6000PGE\toverride_outside_pool" in (
        snapshot / "review.tsv"
    ).read_text(encoding="utf-8")


def test_an_override_the_algorithm_clearly_disagrees_with_is_warned_about_but_wins(world, capsys):
    tmp, snapshot, _ = world
    # product 1 is the E14 G6 of entry 100; the person says it is the G5 (102): the entry has a
    # generation conflict and the algorithm's match scores far better
    (tmp / "overrides.tsv").write_text("1\t102\tby hand\n2\tnone\tno page\n", encoding="utf-8")
    assert run(world) == 0  # warnings do not change the exit status
    out = capsys.readouterr().out
    assert "warning: override 1 (conflict): entry 102 conflicts: generation" in out
    assert "warning: override 2 (disagrees): says no page, the algorithm matches 100" in out
    docs = {d["idealo_id"]: d for d in read(snapshot)}
    assert docs[1]["nbc_id"] == 102 and docs[2]["status"] == "unmatched"  # the override wins
    review = (snapshot / "review.tsv").read_text(encoding="utf-8")
    assert "override_conflict" in review and "override_disagrees" in review


def test_an_override_that_scores_well_below_the_algorithms_match_is_flagged_without_a_conflict():
    prod = product(1, "Lenovo ThinkPad E14 G6")
    worse = notebook(
        103, "Lenovo ThinkPad E14 G6 Extra", cpu="Phoenix Ryzen 5 7640U", weight_kg=1.9
    )
    matcher = cli.Matcher([E14, worse], [prod])
    decision = matcher.decide(prod)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 100
    scored = matcher.score_one(prod, worse)
    assert not scored.hard_conflicts and decision.best.score - scored.score >= cli.STRONG
    finding = cli.audit_override(prod, cli.Override(103, "by hand"), decision, scored)
    assert finding.kind == "disagrees" and "the algorithm matches 100" in finding.text
    # the same answer as the algorithm's, or one that scores about the same, is not a finding
    assert cli.audit_override(prod, cli.Override(100, ""), decision, decision.best) is None
    close = notebook(104, "Lenovo ThinkPad E14 G6", date="2024-01-01")
    again = cli.Matcher([E14, close], [prod]).score_one(prod, close)
    assert cli.audit_override(prod, cli.Override(104, ""), decision, again) is None
    assert (
        cli.audit_override(prod, cli.Override(None, "no page"), decision, None).kind == "disagrees"
    )
    unmatched = cli.Matcher([E14_G5], [prod]).decide(prod)
    assert cli.audit_override(prod, cli.Override(None, "no page"), unmatched, None) is None
