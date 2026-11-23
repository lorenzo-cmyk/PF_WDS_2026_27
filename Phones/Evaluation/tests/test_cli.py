import json

import pytest

from src.decision import cli

from .conftest import catalogue


@pytest.fixture
def fake_catalogue(monkeypatch, big):
    cat = catalogue(big)
    monkeypatch.setattr(cli, "load_catalogue", lambda: (cat, {"phones": len(big), "prices_snapshot": "2026-01-01"}))
    return cat


@pytest.mark.usefixtures("fake_catalogue")
def test_profiles_show_run(tmp_path, capsys):
    path = tmp_path / "p.jsonl"
    assert cli.main(["profiles", "-n", "9", "--seed", "3", "--min-feasible", "2", "-o", str(path)]) == 0
    meta = json.loads(path.with_suffix(".meta.json").read_text())
    assert meta["seed"] == 3 and meta["catalogue"]["phones"] == 30
    cli.main(["show", "-p", str(path), "--first", "2", "--top", "3"])
    out = capsys.readouterr().out
    assert out.count("feasible") == 2 and "#1" in out
    res = tmp_path / "r.jsonl"
    cli.main(["run", "-p", str(path), "-N", "1,5", "-o", str(res)])
    out = capsys.readouterr().out
    lines = [json.loads(x) for x in res.read_text().splitlines()]
    assert len(lines) == 9 * 3 and {x["arm"] for x in lines} == {"random", "filters@1", "filters@5"}
    assert "Feasible phones per profile" in out and "| filters@5" in out and "| all" in out


def test_load_catalogue_real_dataset():
    """The real catalogue, when this checkout has the data (skipped otherwise)."""
    from phonefinder import config

    if config.missing_dataset() or config.missing_prices():
        pytest.skip("no dataset in this checkout")
    cat, meta = cli.load_catalogue()
    assert meta["phones"] == len(cat.phones) > 0 and meta["prices_snapshot"]
