"""The regression suite's command line (python -m laptopfinder.regression), offline."""

import runpy
import sys

import pytest

from laptopfinder.regression import __main__ as cli


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["regression", *args])
    cli.main()


def test_list_prints_every_scenario(monkeypatch, capsys):
    run_cli(monkeypatch, "list")
    out = capsys.readouterr().out
    assert "gaming-budget" in out and "guided-choice" in out


def test_run_with_the_offline_model_writes_traces_and_a_summary(monkeypatch, capsys, tmp_path, store):
    monkeypatch.setattr(cli, "_store", lambda data_dir: store)
    run_cli(monkeypatch, "run", "-m", "test", "--only", "gaming-budget", "-o", str(tmp_path), "-j", "1")
    cap = capsys.readouterr()
    assert "gaming-budget" in cap.out and f"traces: {tmp_path}" in cap.out
    assert "[1/1] test gaming-budget#0" in cap.err
    assert list(tmp_path.glob("*/gaming-budget-0.json"))


def test_run_with_a_scenario_file(monkeypatch, capsys, tmp_path, store):
    scenarios = tmp_path / "mine.yaml"
    scenarios.write_text(
        '- id: hello\n  description: One turn\n  turns: [{ say: "hi" }]\n  checks: {}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "_store", lambda data_dir: store)
    run_cli(monkeypatch, "run", "-m", "test, ", "-s", str(scenarios), "-o", str(tmp_path / "out"))
    assert "hello" in capsys.readouterr().out


def test_run_without_scenarios_stops(monkeypatch):
    with pytest.raises(SystemExit, match="no scenarios"):
        run_cli(monkeypatch, "run", "-m", "test", "--only", "nope")


def test_run_without_a_key_stops(monkeypatch, store):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(cli, "_store", lambda data_dir: store)
    with pytest.raises(SystemExit, match="OPENROUTER_API_KEY"):
        run_cli(monkeypatch, "run", "-m", "some/model", "--only", "gaming-budget")


def test_a_real_model_gets_an_assistant_on_the_same_store(monkeypatch, capsys, tmp_path, store):
    """With a key and a model id, the matrix is built the usual way (no call is made: the model fails to start)."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(cli, "_store", lambda data_dir: store)
    seen = {}

    async def fake_matrix(st, models, scenarios, n, conc, out, make, progress):
        seen.update(models=models, make=make, n=n)
        return []

    monkeypatch.setattr("laptopfinder.regression.runner.run_matrix", fake_matrix)
    monkeypatch.setattr("laptopfinder.regression.runner.summarize", lambda runs: "summary")
    run_cli(
        monkeypatch,
        "run",
        "-m",
        "a/b,c/d",
        "--only",
        "gaming-budget",
        "-n",
        "2",
        "-o",
        str(tmp_path),
    )
    assert seen == {"models": ["a/b", "c/d"], "make": None, "n": 2}
    assert "summary" in capsys.readouterr().out


def test_the_offline_factory_builds_a_test_assistant_for_test_only(monkeypatch, tmp_path, store):
    monkeypatch.setattr(cli, "_store", lambda data_dir: store)
    made = {}

    async def fake_matrix(st, models, scenarios, n, conc, out, make, progress):
        made["test"] = make("test")
        made["other"] = make("x/y")
        return []

    monkeypatch.setattr("laptopfinder.regression.runner.run_matrix", fake_matrix)
    run_cli(monkeypatch, "run", "-m", "test,x/y", "--only", "gaming-budget", "-o", str(tmp_path))
    assert made["test"].model_name == "test" and made["other"].model_name == "x/y"


def test_store_stops_without_a_dataset(tmp_path):
    with pytest.raises(SystemExit, match="no dataset"):
        cli._store(str(tmp_path))  # pylint: disable=protected-access


def test_store_loads_the_default_dataset(catalogue):
    # pylint: disable=protected-access
    assert len(cli._store(None).catalogue.laptops) == len(catalogue.laptops)  # pylint: disable=protected-access


@pytest.mark.filterwarnings("ignore:.*found in sys.modules")
def test_running_the_module_calls_main(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["regression", "list"])
    runpy.run_module("laptopfinder.regression.__main__", run_name="__main__")
    assert "gaming-budget" in capsys.readouterr().out
