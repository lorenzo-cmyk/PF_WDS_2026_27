"""`python -m src.matching`: what is written, printed and returned (cli.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json

import pytest

from src.matching import cli
from tests.matching.fixtures import listing, product, write_jsonl

CHIPSET = {"name": "Alpha 1"}
SPECS = {
    "display": {"inches": 6.5},
    "battery": {"mah": 5000},
    "chipset": CHIPSET,
    "primary_camera": {"mp": 50},
}
PRODUCTS = [
    product("Acme Phone 1 256GB", pid=100),
    product("Acme Phone 1", pid=101),
    product("Acme Zed One", pid=102, battery_mah=9000, chipset="Gamma"),
    product("Other Thing", pid=103, brand="Other"),
    product("Acme Phone 7", pid=104, battery_mah=9000, chipset="Gamma"),
    product("Acme Zed", pid=105),
]


@pytest.fixture(name="env")
def env_fixture(monkeypatch, tmp_path):
    """A parsed snapshot, a Datasheets folder and where the files go."""
    parsed = tmp_path / "parsed" / "2026-11-20"
    parsed.mkdir(parents=True)
    write_jsonl(parsed / "products.jsonl", PRODUCTS)
    sheets = tmp_path / "Datasheets"
    sheets.mkdir()
    write_jsonl(
        sheets / "devices.jsonl",
        [
            listing(1, "Acme Phone 1", **SPECS),
            listing(2, "Acme Zed One", **SPECS),
            listing(3, "Acme Zed Two", **SPECS),
            listing(4, "Acme Phone 6", **SPECS),
        ],
    )
    monkeypatch.setattr(cli, "PARSED_DIR", tmp_path / "parsed")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    return tmp_path


def run(env, *extra):
    return cli.main(
        ["--datasheets", str(env / "Datasheets"), "--overrides", str(env / "o.tsv"), *extra]
    )


def matches(env):
    path = env / "parsed" / "2026-11-20" / "matches.jsonl"
    return {d["idealo_id"]: d for d in map(json.loads, path.read_text().splitlines())}


def test_every_product_gets_a_document(env, capsys):
    assert run(env) == 0
    found = matches(env)
    assert set(found) == {100, 101, 102, 103, 104, 105}
    assert (found[100]["status"], found[100]["gsmarena_id"]) == ("matched", 1)
    assert found[100]["slug"] == "acme_phone_1-1" and found[100]["method"] == "algorithm"
    assert {f["name"] for f in found[100]["facts"]} >= {"inches", "battery_mah", "chipset"}
    assert found[102]["status"] == "unmatched" and found[102]["reason"] == "low_score"
    assert found[103] == {
        "_schema": "idealo.match/1",
        "snapshot": "2026-11-20",
        "idealo_id": 103,
        "name": "Other Thing",
        "brand": "Other",
        "status": "unmatched",
        "method": "algorithm",
        "reason": "no_candidate",
    }
    out = capsys.readouterr().out
    assert "written to parsed/2026-11-20/" in out and "no phone of the brand on GSMArena: 1" in out


def test_the_review_list_holds_close_calls_not_hopeless_ones(env):
    run(env)
    rows = (env / "parsed" / "2026-11-20" / "review.tsv").read_text().splitlines()
    assert rows[0].startswith("idealo_id\tname\tstatus")
    listed = {row.split("\t")[0] for row in rows[1:]}
    assert "103" not in listed  # no phone of the brand: nothing to review
    assert "100" not in listed  # matched
    ambiguous = next(row for row in rows if row.startswith("105\t")).split("\t")
    assert ambiguous[2] == "ambiguous" and len(ambiguous) == 7  # two phones to choose from


def test_an_override_wins_and_says_so(env):
    (env / "o.tsv").write_text(
        "102\t2\ta person looked\n103\tnone\tnot on GSMArena\n", encoding="utf-8"
    )
    assert run(env) == 0
    found = matches(env)
    assert (found[102]["status"], found[102]["gsmarena_id"], found[102]["method"]) == (
        "matched",
        2,
        "override",
    )
    assert found[102]["note"] == "a person looked" and "facts" in found[102]
    assert found[103]["status"] == "unmatched" and found[103]["method"] == "override"
    assert "reason" not in found[103] and found[103]["note"] == "not on GSMArena"
    rows = (env / "parsed" / "2026-11-20" / "review.tsv").read_text().splitlines()
    assert "102" not in {row.split("\t")[0] for row in rows[1:]}  # decided: off the list


def test_an_override_for_a_phone_gsmarena_does_not_have_is_a_problem(env, capsys):
    (env / "o.tsv").write_text("100\t999\t\n555\t1\t\n", encoding="utf-8")
    assert run(env) == 1
    out = capsys.readouterr().out
    assert "override 100: GSMArena has no phone 999" in out
    assert "note: override 555 is for a product not in 2026-11-20" in out
    assert matches(env)[100]["method"] == "algorithm"  # the algorithm's answer stays


def test_a_bad_overrides_file_stops_the_run(env):
    (env / "o.tsv").write_text("oops\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="expected"):
        run(env)


def test_invalid_documents_write_nothing(env, capsys):
    write_jsonl(env / "parsed" / "2026-11-20" / "products.jsonl", [product("", pid=1)])
    assert run(env) == 1
    assert "nothing written" in capsys.readouterr().out
    assert not (env / "parsed" / "2026-11-20" / "matches.jsonl").exists()


def test_a_snapshot_can_be_named_and_the_latest_is_the_default(env):
    other = env / "parsed" / "2026-11-21"
    other.mkdir()
    write_jsonl(other / "products.jsonl", [PRODUCTS[0]])
    assert run(env) == 0 and (other / "matches.jsonl").exists()
    assert run(env, "--snapshot", "2026-11-20") == 0 and len(matches(env)) == 6


def test_no_parsed_snapshot(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "PARSED_DIR", tmp_path)
    with pytest.raises(SystemExit, match="no parsed snapshot"):
        cli.latest_snapshot()


def test_a_failed_write_leaves_no_partial_files(tmp_path, monkeypatch):
    original = cli.Path.replace

    def boom(self, target):
        if self.name == "review.tsv.part":
            raise OSError("disk full")
        return original(self, target)

    monkeypatch.setattr(cli.Path, "replace", boom)
    with pytest.raises(OSError):
        cli.write([], ["header"], tmp_path)
    assert not list(tmp_path.glob("*.part"))


def test_a_document_the_model_would_change_is_an_error():
    doc = {
        "_schema": "idealo.match/1",
        "snapshot": "2026-11-20",
        "idealo_id": 1,
        "name": "A",
        "brand": "B",
        "status": "unmatched",
        "method": "override",
        "score": "5.0",
    }
    _, errors = cli.validate([doc])
    assert len(errors) == 1 and "changed by the model" in errors[0]
