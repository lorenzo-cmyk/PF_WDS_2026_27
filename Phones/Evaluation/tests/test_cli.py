import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import assistant_arm, cli
from src.decision.dialogue import Step

from .conftest import acme_matcher, catalogue

SCENARIOS = """
- id: cheap
  persona: A student on a budget.
  opening: Hi, something cheap.
  target: {filter: {price: [null, 120]}, best_by: price}
- id: the-one
  persona: You want the Acme p05.
  target: {models: [p05]}
"""


@pytest.fixture
def setup(tmp_path, monkeypatch, big):
    cat = catalogue(big)
    monkeypatch.setattr(cli, "load_catalogue", lambda: (cat, {"phones": 30, "prices_snapshot": "x", "data_dir": "."}))
    monkeypatch.setattr(cli, "load_store", lambda c, m: None)
    monkeypatch.setattr(cli, "load_matcher", lambda c, m: acme_matcher(c))
    path = tmp_path / "s.yaml"
    path.write_text(SCENARIOS, encoding="utf-8")
    return path, cat


def sim_says(messages):
    """DONE, and the first phone when asked which one to buy."""
    last = [p.content for p in messages[-1].parts if hasattr(p, "content")][-1]
    return "1" if "Which one do you buy?" in str(last) else "DONE"


def fake_models(monkeypatch, named):
    def make(name):
        if name == "sim":
            return FunctionModel(lambda m, i: ModelResponse(parts=[TextPart(sim_says(m))]))
        if name in ("ext", "ext2"):
            return TestModel(custom_output_args={"phones": [{"name": n, "price_eur": None} for n in named]})
        return FunctionModel(lambda m, i: ModelResponse(parts=[TextPart("Try these.")]))

    monkeypatch.setattr(cli, "make_model", make)


def test_check(setup, capsys):
    path, _ = setup
    cli.main(["check", "-s", str(path), "--top", "2"])
    out = capsys.readouterr().out
    assert "cheap: A student on a budget." in out and "3 phones accepted: Acme p00, Acme p01" in out
    assert "best by price: Acme p00" in out and "1 phones accepted: Acme p05" in out
    cli.main(["check", "-s", str(path), "--only", "the-one"])
    assert "cheap" not in capsys.readouterr().out


def test_check_refuses_what_is_wrong(setup, tmp_path):
    path, _ = setup
    with pytest.raises(SystemExit, match="no such scenario: zzz"):
        cli.main(["check", "-s", str(path), "--only", "zzz"])
    bad = tmp_path / "bad.yaml"
    bad.write_text("- {id: x, persona: p, target: {models: [nope]}}", encoding="utf-8")
    with pytest.raises(SystemExit, match="not in the catalogue"):
        cli.main(["check", "-s", str(bad)])
    bad.write_text("- {id: x}", encoding="utf-8")
    with pytest.raises(SystemExit, match="persona"):
        cli.main(["check", "-s", str(bad)])
    with pytest.raises(SystemExit):
        cli.main(["check", "-s", str(tmp_path / "missing.yaml")])


def test_arm_spec_and_name():
    assert cli.arm_spec("bare:openai/gpt-x") == ("bare", "openai/gpt-x")
    assert cli.arm_spec("anthropic/claude-haiku-5.5") == ("assistant", "anthropic/claude-haiku-5.5")
    assert cli.arm_spec("bare:") == ("assistant", "bare:") and cli.arm_spec("context:m") == ("assistant", "context:m")
    assert cli.arm_name("m") == "assistant:m" and cli.arm_name("bare:m") == "bare:m"


class FakeAssistant:
    """Phone Finder's assistant stubbed: always shows p05 then p00."""

    def __init__(self, store, model, model_name, reader=None):
        if model_name == "bad":
            raise RuntimeError("no such model")
        self.name = f"assistant:{model_name}"

    async def step(self, text):
        return Step(
            "Try these.", [{"type": "picks", "items": [{"slug": "p05"}, {"slug": "p00"}]}], usage={"cost": 0.05}
        )


def run_args(path, out, *more):
    return ["run", "-s", str(path), "-m", "sim", "--extractor", "ext,ext2", "-o", str(out), *more]


def test_run_both_arms_and_resume(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05", "Acme p20"])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    args = run_args(path, out, "-a", "good,bare:m,bad")
    cli.main(args)
    recs = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(recs) == 6
    meta = json.loads(out.with_suffix(".meta.json").read_text())
    assert set(meta["harness"]) == {"code", "prompt", "simuser"} and len(meta["harness"]["prompt"]) == 12
    by = {(r["arm"], r["scenario"]): r for r in recs}
    good = by["assistant:good", "cheap"]
    # the user buys the first phone shown (p05, 150 euros: too dear), though p00 was shown and is the best
    assert good["end"] == "done" and good["choice"] == "p05" and not good["correct"] and good["violations"] == ["price"]
    assert good["shown_right"] and good["shown_best"] == "p00" and good["ranked"] and good["tests"] is None
    assert good["prompt"] == meta["harness"]["prompt"] and good["repeat"] == 0 and good["style"] == "corrects"
    assert good["simuser"] == meta["harness"]["simuser"]
    one = by["assistant:good", "the-one"]
    assert one["choice"] == "p05" and one["correct"] and one["top1"] and not one["ranked"]
    cheap = by["bare:m", "cheap"]
    assert cheap["shown"] == ["p05", "p20"] and cheap["extractor_usage"]["requests"] == 2 and not cheap["shown_right"]
    assert cheap["choice"] == "p05" and not cheap["correct"] and not cheap["shown_right"]
    bad = by["assistant:bad", "cheap"]
    assert bad["end"] == "error" and bad["violations"] == ["no_choice"] and "no such model" in bad["crash"]
    text = capsys.readouterr().out
    assert "6 dialogues with simulator" in text and "| assistant:good" in text and "extractors disagree" in text
    # --resume keeps the finished dialogues and runs the failed ones again
    capsys.readouterr()
    cli.main(args + ["--resume"])
    assert "(2 run now)" in capsys.readouterr().out and out.with_suffix(".retried.jsonl").exists()


def test_repeats_and_resume_refuse_another_harness(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good", "-r", "3", "--only", "the-one"))
    assert sorted(json.loads(x)["repeat"] for x in out.read_text().splitlines()) == [0, 1, 2]
    cli.main(run_args(path, out, "-a", "good", "-r", "4", "--only", "the-one", "--resume"))
    assert "(1 run now)" in capsys.readouterr().out
    meta_path = out.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text())
    meta["harness"] = {"code": "other", "prompt": "0" * 12}
    meta_path.write_text(json.dumps(meta))
    with pytest.raises(SystemExit, match="another harness"):
        cli.main(run_args(path, out, "-a", "good", "--resume"))
    cli.main(run_args(path, out, "-a", "good", "--resume", "--force-code", "--only", "the-one"))


def test_run_refuses_a_target_that_accepts_nothing(setup, tmp_path, monkeypatch):
    path, _ = setup
    path.write_text("- {id: none, persona: p, target: {filter: {price: [null, 5]}}}", encoding="utf-8")
    fake_models(monkeypatch, [])
    with pytest.raises(SystemExit, match="no phone is right for none"):
        cli.main(run_args(path, tmp_path / "r.jsonl", "-a", "bare:m"))
    assert not (tmp_path / "r.jsonl").exists()


def test_extractors_disagreeing_are_counted(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05"])

    def make(name):
        if name == "ext2":
            return TestModel(custom_output_args={"phones": [{"name": "Acme p07", "price_eur": None}]})
        return fake_make(name)

    fake_make = cli.make_model
    monkeypatch.setattr(cli, "make_model", make)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "bare:m", "--only", "the-one"))
    (r,) = [json.loads(x) for x in out.read_text().splitlines()]
    ev = [e for t in r["turns"] for e in t.get("events", []) if e["type"] == "mentions"][0]
    assert ev["disagree"] and ev["checked"] == [["p07"]] and r["shown"] == ["p05"]  # the first model's list counts
    assert "100% [" in capsys.readouterr().out.split("extractors disagree")[1]


def rec(arm, scenario, correct, end="done", **kw):
    return {
        "arm": arm, "simulator": "s", "scenario": scenario, "correct": correct, "top1": correct, "ranked": True,
        "violations": [], "shown": ["a"], "turns": [], "end": end, "code": "v1", "prompt": "p1", "simuser": "u1", **kw,
    }  # fmt: skip


def write(tmp_path, rows, name="r.jsonl"):
    f = tmp_path / name
    f.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    return f


def test_compare(tmp_path, capsys):
    rows = [rec("assistant:m", "a", True, tests="x"), rec("assistant:m", "b", True, tests="y"),
            rec("bare:m", "a", False, tests="x"), rec("bare:m", "b", True, tests="y"),
            rec("bare:m", "c", False), rec("bare:m", "d", True, end="error")]  # fmt: skip
    f = write(tmp_path, rows)
    cli.main(["compare", str(f), "--baseline", "bare:m", "--common", "--by-tests"])
    cap = capsys.readouterr()
    assert "left out 1 dialogues" in cap.err and "difference [95% CI]" in cap.out and "| assistant:m" in cap.out
    assert "tests: x" in cap.out and "tests: y" in cap.out
    with pytest.raises(SystemExit, match="no arm 'x'"):
        cli.main(["compare", str(f), "--baseline", "x"])
    with pytest.raises(SystemExit, match="twice"):
        cli.main(["compare", str(f), str(f)])
    cli.main(["compare", str(f), "--keep-errors"])
    cli.main(["compare", str(f), "--by-tests"])
    assert "tests: -" in capsys.readouterr().out


def test_compare_keeps_simulators_apart_and_refuses_mixed_harnesses(tmp_path, capsys):
    one = write(tmp_path, [rec("bare:m", "a", True), rec("assistant:m", "a", True)], "one.jsonl")
    two = write(tmp_path, [rec("bare:m", "a", False, simulator="x/other")], "two.jsonl")
    cli.main(["compare", str(one), str(two), "--baseline", "bare:m@s"])
    out = capsys.readouterr().out
    assert "bare:m@other" in out and "bare:m@s" in out
    old = write(
        tmp_path, [rec("assistant:m", "z", True, prompt="p0"), rec("bare:m", "z", True, prompt="p0")], "old.jsonl"
    )
    with pytest.raises(SystemExit, match="different harness versions"):
        cli.main(["compare", str(one), str(old)])
    cli.main(["compare", str(one), str(old), "--mixed-code"])
    other = write(tmp_path, [rec("bare:m", "y", True, simuser="u0"), rec("assistant:m", "y", True)], "u.jsonl")
    with pytest.raises(SystemExit, match="different simulated users"):
        cli.main(["compare", str(other)])
    cli.main(["compare", str(other), "--mixed-code"])


def test_repeats_are_separate_records(tmp_path):
    f = write(tmp_path, [rec("bare:m", "a", True, repeat=0), rec("bare:m", "a", False, repeat=1)])
    cli.main(["compare", str(f)])


def test_load_matcher_and_store_on_the_real_dataset():
    from phonefinder import config

    if config.missing_dataset() or config.missing_prices():
        pytest.skip("no dataset in this checkout")
    cat, meta = cli.load_catalogue()
    assert cli.load_store(cat, meta).query("select count(*) from phones").rows[0][0] == len(cat.phones)
    assert cli.load_matcher(cat, meta).match("Google Pixel 10").where in ("catalogue", "dataset", "unknown")
    assert cli.code_id()["prompt"]


def test_an_unavailable_phone_is_a_wrong_choice_not_a_missing_one(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Nokia 3210", "Acme p05"])  # the user takes the first one offered
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "bare:m", "--only", "the-one"))
    (r,) = [json.loads(x) for x in out.read_text().splitlines()]
    assert r["choice"] == "Nokia 3210" and r["violations"] == ["unavailable"] and not r["correct"]
    assert r["unavailable"] == ["Nokia 3210"] and r["shown"] == ["p05"] and r["shown_right"]
    table = capsys.readouterr().out
    assert "unavailable" in table and "100% [" in table.split("unavailable")[1]
