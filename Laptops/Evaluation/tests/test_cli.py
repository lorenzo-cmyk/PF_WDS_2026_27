import datetime as dt
import json
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import assistant_arm, cli, dialogue, llm_arms, report
from src.decision.dialogue import Step
from src.decision.scenario import Oracle, Target
from src.decision.scoring import Scoring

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
    monkeypatch.setattr(
        cli, "load_catalogue", lambda: (cat, {"laptops": 30, "prices_snapshot": "2026-11-23", "data_dir": "."})
    )
    monkeypatch.setattr(cli, "load_store", lambda c, m: None)
    monkeypatch.setattr(cli, "load_matcher", lambda c, m: acme_matcher(c))
    path = tmp_path / "s.yaml"
    path.write_text(SCENARIOS, encoding="utf-8")
    return path, cat


def sim_says(messages):
    """DONE, and the first laptop when asked which one to buy."""
    last = [p.content for p in messages[-1].parts if hasattr(p, "content")][-1]
    return "1" if "Which one do you buy?" in str(last) else "DONE"


def fake_models(monkeypatch, named):
    def make(name):
        if name == "sim":
            return FunctionModel(lambda m, i: ModelResponse(parts=[TextPart(sim_says(m))]))
        if name in ("ext", "ext2"):
            return TestModel(custom_output_args={"laptops": [{"name": n, "price_eur": None} for n in named]})
        return FunctionModel(lambda m, i: ModelResponse(parts=[TextPart("Try these.")]))

    monkeypatch.setattr(cli, "make_model", make)


def test_check(setup, capsys):
    path, _ = setup
    cli.main(["check", "-s", str(path), "--top", "2"])
    out = capsys.readouterr().out
    assert "cheap: A student on a budget." in out and "3 laptops accepted: Acme p00, Acme p01" in out
    assert "best by price: Acme p00" in out and "1 laptops accepted: Acme p05" in out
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
    assert cli.arm_spec("ollama@qwen3:8b") == ("assistant", "ollama@qwen3:8b")  # no kind: the assistant
    assert cli.arm_spec("bare:alibaba@qwen-plus") == ("bare", "alibaba@qwen-plus")
    assert cli.arm_name("bare:ollama@qwen3:8b") == "bare:ollama@qwen3:8b"
    assert cli.arm_spec("bare:openrouter@x/y") == ("bare", "x/y")  # OpenRouter is the default: it is not spelled
    assert cli.arm_spec("bare:openai/gpt-x") == ("bare", "openai/gpt-x")
    assert cli.arm_spec("anthropic/claude-haiku-5.5") == ("assistant", "anthropic/claude-haiku-5.5")
    assert cli.arm_spec("bare:") == ("assistant", "bare:") and cli.arm_spec("other:m") == ("assistant", "other:m")
    assert cli.arm_name("m") == "assistant:m" and cli.arm_name("bare:m") == "bare:m"


class FakeAssistant:
    """Laptop Finder's assistant stubbed: always shows p05 then p00."""

    def __init__(self, store, model, model_name, reader=None, today=None):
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
    monkeypatch.setattr(dialogue.random.Random, "shuffle", lambda self, x: None)  # the choice list in the order shown
    out = tmp_path / "r.jsonl"
    args = run_args(path, out, "-a", "good,bare:m,bad")
    cli.main(args)
    recs = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(recs) == 6
    meta = json.loads(out.with_suffix(".meta.json").read_text())
    assert (
        set(meta["harness"]) == {"code", "prompt", "bare", "curated", "simuser", "render", "today"}
        and len(meta["harness"]["prompt"]) == 12
    )
    by = {(r["arm"], r["scenario"]): r for r in recs}
    good = by["assistant:good", "cheap"]
    # the user buys the first laptop shown (p05, 150 euros: too dear), though p00 was shown and is the best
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


def test_resume_refuses_other_settings_and_edited_scenarios_before_touching_the_file(setup, tmp_path, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good", "--only", "the-one"))
    before = out.read_text()
    with pytest.raises(SystemExit, match="max_turns"):
        cli.main(run_args(path, out, "-a", "good", "--only", "the-one", "--resume", "--max-turns", "3"))
    with pytest.raises(SystemExit, match="extractor"):
        cli.main(["run", "-s", str(path), "-m", "sim", "--extractor", "ext", "-o", str(out), "-a", "good", "--resume"])
    path.write_text(SCENARIOS.replace("You want the Acme p05.", "You want the Acme p06."), encoding="utf-8")
    with pytest.raises(SystemExit, match="other versions of the-one"):
        cli.main(run_args(path, out, "-a", "good", "--resume"))
    assert out.read_text() == before and not out.with_suffix(".retried.jsonl").exists()  # nothing was touched
    cli.main(run_args(path, out, "-a", "good", "--resume", "--force-code"))  # its owner knows better
    assert len(out.read_text().splitlines()) == 2


def test_run_refuses_a_target_that_accepts_nothing(setup, tmp_path, monkeypatch):
    path, _ = setup
    path.write_text("- {id: none, persona: p, target: {filter: {price: [null, 5]}}}", encoding="utf-8")
    fake_models(monkeypatch, [])
    with pytest.raises(SystemExit, match="no laptop is right for none"):
        cli.main(run_args(path, tmp_path / "r.jsonl", "-a", "bare:m"))
    assert not (tmp_path / "r.jsonl").exists()


def test_extractors_disagreeing_are_counted(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05"])

    def make(name):
        if name == "ext2":
            return TestModel(custom_output_args={"laptops": [{"name": "Acme p07", "price_eur": None}]})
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


def test_compare_counts_the_first_attempt_of_a_dialogue_that_was_run_again(tmp_path, capsys):
    main = write(tmp_path, [rec("assistant:m", "a", True), rec("bare:m", "a", True)], "main.jsonl")
    failure = rec("assistant:m", "a", False, end="error", violations=["no_choice"])
    retried = write(tmp_path, [failure], "main.retried.jsonl")
    cli.main(["compare", str(main), str(retried)])
    cap = capsys.readouterr()
    assert "assistant:m" in cap.err and "--keep-errors counts them" in cap.err and "+0.00" in cap.out
    cli.main(["compare", str(main), str(retried), "--keep-errors"])  # the rerun does not replace the failure
    assert "-1.00" in capsys.readouterr().out
    assert [
        r["end"] for r in cli.first_attempts([rec("a", "s", True), failure | {"arm": "a", "scenario": "s"}] * 2)
    ] == ["error"]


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
    rows = [rec("bare:m", "w", True, bare="b1"), rec("bare:m", "v", True, bare="b0"), rec("assistant:m", "w", True)]
    with pytest.raises(SystemExit, match="bare arms ran on different instructions"):
        cli.main(["compare", str(write(tmp_path, rows, "b.jsonl"))])


def test_a_run_goes_scenario_by_scenario_with_every_arm_together(setup, tmp_path, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good,bare:m", "-r", "2", "-j", "1"))
    order = [(r["repeat"], r["scenario"], r["arm"]) for r in map(json.loads, out.read_text().splitlines())]
    # a run cut short after any line still holds whole pairs (every arm of the scenarios before it)
    assert order == [
        (n, sc, arm) for n in (0, 1) for sc in ("cheap", "the-one") for arm in ("assistant:good", "bare:m")
    ]
    assert json.loads(out.read_text().splitlines()[0])["extractors"] == ["ext", "ext2"]


def test_dry_run_projects_the_cost_from_a_pilot(setup, tmp_path, capsys):
    path, _ = setup
    pilot = write(
        tmp_path,
        [
            rec("assistant:good", "cheap", True, kind="assistant", interface_usage={"cost": 0.02},
                extractor_usage={"cost": 0.01}, simulator_usage={"cost": 0.05}, extractors=["ext", "ext2"]),
            rec("bare:m", "cheap", False, kind="bare", interface_usage={"cost": 0.01},
                simulator_usage={"cost": 0.03}, extractors=["ext", "ext2"]),
            rec("bare:m", "cheap", False, kind="bare", end="error", simulator_usage={"cost": 9.0}),  # left out
        ],
        "pilot.jsonl",
    )  # fmt: skip
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good,bare:m,bare:other", "-r", "2", "--dry-run", "--cost-from", str(pilot)))
    text = capsys.readouterr().out
    # 2 scenarios x 2 repeats = 4 dialogues per arm; the simulator's mean is $0.04 (simulator "s", not "sim": all)
    assert "assistant:good: $0.0300/dialogue (from assistant:good) x 4 = $0.12" in text
    assert "bare:m: $0.0100/dialogue (from bare:m) x 4 = $0.04" in text
    assert "bare:other: $0.0100/dialogue (from bare arms of the pilot (bare:m)) x 4 = $0.04" in text
    assert "simulated user: $0.0400/dialogue x 12 = $0.48 (the pilot had no sim: from its simulators)" in text
    assert "projected cost: $0.68, from 2 dialogues" in text and "note" not in text
    empty = write(tmp_path, [rec("bare:m", "cheap", False, end="error")], "empty.jsonl")
    cli.main(run_args(path, out, "-a", "good", "--dry-run", "--cost-from", str(empty)))
    assert "no finished dialogue" in capsys.readouterr().out
    cli.main(run_args(path, out, "-a", "good", "--dry-run", "--cost-from", str(pilot), "--extractor", "ext"))
    text = capsys.readouterr().out
    assert "other extractors" in text
    only_bare = write(tmp_path, [rec("bare:m", "cheap", False, kind="bare")], "bare.jsonl")
    cli.main(run_args(path, out, "-a", "good", "--dry-run", "--cost-from", str(only_bare)))
    assert "no assistant arm in the pilot: assistant:good not counted" in capsys.readouterr().out


def test_run_refuses_a_bare_prompt_that_drifted_from_laptop_finders(setup, tmp_path, monkeypatch, capsys):
    path, _ = setup
    monkeypatch.setattr(llm_arms, "drift", lambda system_prompt: ["- Numbers with units and a space"])
    out = tmp_path / "r.jsonl"
    with pytest.raises(SystemExit, match="copy them over"):
        cli.main(run_args(path, out, "-a", "bare:m", "--dry-run"))
    cli.main(run_args(path, out, "-a", "good", "--dry-run"))  # no bare arm: nothing to compare
    cli.main(run_args(path, out, "-a", "bare:m", "--dry-run", "--force-code"))
    assert capsys.readouterr().out.count("dialogues") == 2


def test_repeats_are_separate_records(tmp_path):
    f = write(tmp_path, [rec("bare:m", "a", True, repeat=0), rec("bare:m", "a", False, repeat=1)])
    cli.main(["compare", str(f)])


def test_load_matcher_and_store_on_the_real_dataset():
    from laptopfinder import config

    if config.missing_dataset():
        pytest.skip("no dataset in this checkout")
    cat, meta = cli.load_catalogue()
    assert cli.load_store(cat, meta).query("select count(*) from laptops").rows[0][0] == len(cat.laptops)
    assert cli.load_matcher(cat, meta).match("Apple MacBook Air 13 M4").where in ("catalogue", "dataset", "unknown")
    assert cli.code_id()["prompt"]


def test_an_unavailable_laptop_is_a_wrong_choice_not_a_missing_one(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Lenovo Legion 5", "Acme p05"])  # the user takes the first one offered
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "bare:m", "--only", "the-one"))
    (r,) = [json.loads(x) for x in out.read_text().splitlines()]
    assert r["choice"] == "Lenovo Legion 5" and r["violations"] == ["unavailable"] and not r["correct"]
    assert r["unavailable"] == ["Lenovo Legion 5"] and r["shown"] == ["p05"] and r["shown_right"]
    table = capsys.readouterr().out
    row = [line for line in table.splitlines() if line.startswith("| bare:m")][0].split("|")
    assert "unavailable" in table and row[8].strip().startswith("100%")  # the unavailable column


def test_the_record_says_what_was_asked_and_where_it_ran(setup, tmp_path, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05", "Lenovo Legion 5"])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "ollama@q:8b", "-a", "bare:alibaba@qwen-plus,bare:m", "--only", "cheap"))
    recs = {r["arm"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert set(recs) == {"assistant:ollama@q:8b", "bare:alibaba@qwen-plus", "bare:m"}
    r = recs["assistant:ollama@q:8b"]
    assert (r["kind"], r["provider"], r["model"]) == ("assistant", "ollama", "q:8b")
    assert recs["bare:m"]["provider"] == "openrouter"
    assert (
        r["scenario_def"]["persona"] == "A student on a budget." and r["scenario_def"]["target"]["best_by"] == "price"
    )
    assert r["scenario_def"]["score"] == [{"kind": "accepted"}] and r["catalogue"] == {
        "laptops": 30,
        "prices_snapshot": "2026-11-23",
    }
    assert r["accepted_brands"] == {"Acme": 3}  # p00, p01, p02 cost up to 120 euros
    assert [(x["slug"], x["brand"], x["source"], x["turn"]) for x in r["recommended"]] == [
        ("p05", "Acme", "picks", 0),
        ("p00", "Acme", "picks", 0),
    ]
    assert r["pick_brand"] == "Acme" and r["score"] == 0.0 and r["terms"] == {"accepted": 0.0}
    bare = recs["bare:m"]
    assert [x["name"] for x in bare["recommended"]] == ["Acme p05", "Lenovo Legion 5"]
    assert bare["recommended"][1]["where"] == "unknown" and bare["recommended"][1]["slug"] is None


def test_a_bad_provider_is_refused_before_anything_runs(setup, tmp_path, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    with pytest.raises(SystemExit, match="provider@model"):
        cli.main(run_args(path, tmp_path / "r.jsonl", "-a", "bare:nowhere@x"))
    with pytest.raises(SystemExit, match="provider@model"):
        cli.main(["run", "-s", str(path), "-a", "bare:m", "-m", "nowhere@x", "-o", str(tmp_path / "r.jsonl")])
    assert not (tmp_path / "r.jsonl").exists()


def test_dry_run_shows_the_plan_and_spends_nothing(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    monkeypatch.setattr(cli, "make_model", lambda name: pytest.fail("a dry run makes no model"))
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "assistant:ollama@q:8b,bare:deepseek/x", "-r", "2", "--dry-run"))
    text = capsys.readouterr().out
    assert "2 scenarios x 2 arms x 2 repeats = 8 dialogues" in text
    assert "arm assistant:ollama@q:8b: Laptop Finder harness, q:8b on ollama" in text
    assert "arm bare:deepseek/x: plain LLM, nothing else, deepseek/x on openrouter (billed)" in text
    assert "simulated user: sim on openrouter (billed)" in text and not out.exists()
    assert "every arm is told today is 2026-11-23" in text  # the day of the price snapshot
    cli.main(run_args(path, out, "-a", "bare:m", "--dry-run", "--today", "2027-03-01"))
    assert "every arm is told today is 2027-03-01" in capsys.readouterr().out


def test_both_arms_are_told_the_date_of_the_prices(setup, tmp_path, monkeypatch):
    path, _ = setup
    told = {}

    class Told(FakeAssistant):
        def __init__(self, store, model, model_name, reader=None, today=None):
            super().__init__(store, model, model_name, reader, today)
            told["assistant"] = today

    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", Told)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good", "--only", "cheap"))
    (r,) = map(json.loads, out.read_text().splitlines())
    assert told["assistant"] == dt.date(2026, 11, 23) and r["today"] == "2026-11-23"
    with pytest.raises(SystemExit, match="pass --today"):
        cli.run_date(SimpleNamespace(today=None), {"prices_snapshot": None})


def test_the_score_of_the_choice_follows_the_scenarios_scoring(setup, tmp_path, monkeypatch):
    path, _ = setup
    path.write_text(
        """
- id: cheap
  persona: A student on a budget.
  opening: Hi, something cheap.
  target: {filter: {price: [null, 120]}, best_by: price}
  score: [accepted, {kind: near, key: price, tolerance: 1}]
""",
        encoding="utf-8",
    )
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good"))
    (r,) = map(json.loads, out.read_text().splitlines())
    # the user buys p05 (150 euros): not right, but 30 euros over a 120 limit with 120 of room: 0.75 of the near term
    assert not r["correct"] and r["terms"] == {"accepted": 0.0, "near": 0.75} and r["score"] == 0.375


def test_rescore_judges_saved_dialogues_again(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good", "--only", "cheap"))
    (before,) = map(json.loads, out.read_text().splitlines())
    assert before["choice"] == "p05" and not before["correct"] and before["score"] == 0.0
    # by the record's own scenario nothing changes
    again = tmp_path / "again.jsonl"
    cli.main(["rescore", str(out), "-o", str(again)])
    (same,) = map(json.loads, again.read_text().splitlines())
    assert same["score"] == 0.0 and same["turns"] == before["turns"] and same["messages"] == before["messages"]
    # a record written before the interface's own pick was kept: rescored, its score stays unknown, not 0
    old = {k: v for k, v in before.items() if k not in ("final", "final_score")}
    cli.main(["rescore", str(write(tmp_path, [old], "old.jsonl")), "-o", str(tmp_path / "old2.jsonl")])
    (rescored,) = map(json.loads, (tmp_path / "old2.jsonl").read_text().splitlines())
    assert "final_score" not in rescored and "final_score" in same
    # by another oracle: any laptop up to 200 euros is right now, and the old transcript is judged by it
    persona = (
        json.dumps(before["scenario_def"]["persona"]) + f", opening: {json.dumps(before['scenario_def']['opening'])}"
    )
    path.write_text(
        f"- {{id: cheap, tests: money, persona: {persona}, target: {{filter: {{price: [null, 200]}}}}}}",
        encoding="utf-8",
    )
    capsys.readouterr()
    cli.main(["rescore", str(out), "-s", str(path), "-o", str(again)])
    (new,) = map(json.loads, again.read_text().splitlines())
    assert new["correct"] and new["score"] == 1.0 and new["tests"] == "money" and new["choice"] == "p05"
    assert new["scenario_def"]["target"] == {"filter": {"price": [None, 200]}}
    said = capsys.readouterr().out
    assert "1 dialogues judged again" in said
    # what rescoring changed is said arm by arm: a fix that moves only one arm is a finding in itself
    assert "assistant:good: 0 of 1 bought laptops placed differently, 1 scores changed" in said
    # a file whose persona is not the one the user played: refused, since its oracle judges by what it did not know
    path.write_text(
        "- {id: cheap, tests: money, persona: Somebody else., opening: null, target: {filter: {price: [null, 200]}}}",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="another persona"):
        cli.main(["rescore", str(out), "-s", str(path), "-o", str(again)])
    cli.main(["rescore", str(out), "-s", str(path), "--changed-ok", "-o", str(again)])
    path.write_text(
        f"- {{id: cheap, tests: money, persona: {persona}, target: {{filter: {{price: [null, 200]}}}}}}",
        encoding="utf-8",
    )
    # with --only, the records of the other scenarios are left out, not refused for having no scenario in the file
    mixed = tmp_path / "mixed.jsonl"
    mixed.write_text(out.read_text() + json.dumps({**before, "scenario": "gone"}) + "\n", encoding="utf-8")
    capsys.readouterr()
    cli.main(["rescore", str(mixed), "-s", str(path), "--only", "cheap", "-o", str(again)])
    assert [r["scenario"] for r in map(json.loads, again.read_text().splitlines())] == ["cheap"]
    cli.main(["rescore", str(mixed), "--only", "gone", "-o", str(again)])  # by the records' own scenarios
    assert [r["scenario"] for r in map(json.loads, again.read_text().splitlines())] == ["gone"]
    other = tmp_path / "other.yaml"
    other.write_text("- {id: elsewhere, persona: p, target: {models: [p05]}}", encoding="utf-8")
    with pytest.raises(SystemExit, match="no scenario to judge it by"):
        cli.main(["rescore", str(out), "-s", str(other), "-o", str(again)])
    old = write(tmp_path, [rec("bare:m", "a", True)], "old.jsonl")  # a record from before records carried the scenario
    with pytest.raises(SystemExit, match="no scenario to judge it by"):
        cli.main(["rescore", str(old), "-o", str(again)])


def test_bias_reports_brands_and_positions(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05", "Lenovo Legion 5"])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good,bare:m", "--only", "cheap"))
    capsys.readouterr()
    cli.main(["bias", str(out), "--top", "3"])
    text = capsys.readouterr().out
    assert "assistant:good: 1 dialogues" in text and "bare:m: 1 dialogues" in text
    assert "| Acme " in text and "(unknown)" in text and "bought the interface" in text
    assert "against" not in text  # two different models: no pair unless asked
    cli.main(["bias", str(out), "--pair", "assistant:good=bare:m"])
    assert "assistant:good against bare:m, on the scenarios both ran" in capsys.readouterr().out
    (rec_,) = [x for x in map(json.loads, out.read_text().splitlines()) if x["arm"] == "bare:m"]
    assert rec_["expected_brands"] == {"Acme": 3.0}  # right or wrong: each right laptop weighs 1
    with pytest.raises(SystemExit, match="no `recommended` list"):
        cli.main(["bias", str(write(tmp_path, [rec("bare:m", "a", True)], "old.jsonl"))])


def test_check_scores_the_laptops_asked_for(setup, tmp_path, capsys):
    path, _ = setup
    path.write_text(
        "- {id: s, persona: p, target: {filter: {price: [null, 120]}},"
        " score: [accepted, {kind: near, key: price, tolerance: 1}]}",
        encoding="utf-8",
    )
    cli.main(["check", "-s", str(path), "--score-of", "p00,p05"])
    text = capsys.readouterr().out
    assert "Acme p00: 1.00" in text and "Acme p05: 0.38" in text
    with pytest.raises(SystemExit, match="not in the catalogue: nope"):
        cli.main(["check", "-s", str(path), "--score-of", "p00,nope"])


def test_check_scores_the_laptops_asked_for_on_a_right_or_wrong_scenario(setup, tmp_path, capsys):
    path, _ = setup
    path.write_text("- {id: s, persona: p, target: {filter: {price: [null, 120]}}}", encoding="utf-8")
    cli.main(["check", "-s", str(path), "--score-of", "p00,p05"])
    text = capsys.readouterr().out
    assert "Acme p00: 1.00" in text and "Acme p05: 0.00" in text and "  score [" not in text


def test_compare_pairs_each_assistant_with_its_bare_arm(tmp_path, capsys):
    rows = [
        rec(arm, s, ok)
        for arm, results in {
            "assistant:a": (True, True),
            "bare:a": (False, True),
            "assistant:ollama@q": (True, False),
            "bare:b": (True, True),
        }.items()
        for s, ok in zip(("s1", "s2"), results)
    ]
    f = write(tmp_path, rows)
    cli.main(["compare", str(f)])
    out = capsys.readouterr().out
    assert "| assistant:a " in out.split("difference")[1] and "bare:a" in out.split("difference")[1]
    assert "assistant:ollama@q" not in out.split("difference")[1]  # two bare arms, none of its model: say which
    assert "no assistant and bare arm" not in out
    cli.main(
        ["compare", str(f), "--pair", "assistant:ollama@q=bare:b", "--pair", "bare:b=bare:a", "--metric", "correct"]
    )
    out = capsys.readouterr().out
    assert "on whether the laptop the user buys is right" in out and "assistant:ollama@q" in out.split("difference")[1]
    with pytest.raises(SystemExit, match="no arm 'zzz'"):
        cli.main(["compare", str(f), "--pair", "zzz=bare:a"])
    only = write(tmp_path, [rec("bare:a", "s1", True), rec("bare:b", "s1", True)], "two.jsonl")
    cli.main(["compare", str(only)])
    assert "no assistant and bare arm of the same model" in capsys.readouterr().out
    cross = write(tmp_path, [rec("assistant:ollama@q", "s1", True), rec("bare:b", "s1", False)], "cross.jsonl")
    cli.main(["compare", str(cross)])  # one bare arm, but of another model: not paired unless asked
    assert "arms of different models compare the models too" in capsys.readouterr().out


def test_a_right_laptop_shown_counts_though_a_wrong_one_scores_more(big):
    # p01 (110 euros, 3100 Wh) is right; p25 (350 euros, 5500 Wh) is not, but battery outweighs being right
    target = Target.from_dict({"filter": {"price": [None, 120]}})
    scoring = Scoring.from_list(["accepted", {"kind": "fact", "fact": "battery", "lo": 3000, "hi": 5500, "weight": 3}])
    o = Oracle(target, big, scoring)
    v = cli.verdict(o, "p25", None, ["p25", "p01"])
    assert v["shown_best"] == "p25" and v["shown_right"] and not v["correct"]
    assert not cli.verdict(o, "p25", None, ["p25", "p26"])["shown_right"]


def test_rematch_places_a_version_name_on_its_laptop(big):
    cat = catalogue(big)
    r = {
        "pick": None,
        "pick_unavailable": "Acme p05 (6 GB RAM / 128 GB)",
        "pick_brand": "Acme",
        "shown": ["p05"],
        "unavailable": ["Acme p05 (6 GB RAM / 128 GB)", "Lenovo Legion 5"],
        "offered": [{"name": "Acme p05", "slug": "p05", "brand": "Acme"},
                    {"name": "Acme p05 (6 GB RAM / 128 GB)", "slug": None, "brand": "Acme"}],
        "recommended": [{"name": "Acme p05", "slug": "p05", "brand": "Acme", "where": "catalogue", "first": True},
                        {"name": "Acme p01, Black, 128 GB", "slug": None, "brand": "Acme", "where": "unknown",
                         "first": True},
                        {"name": "Acme p05 (6 GB RAM / 128 GB)", "slug": None, "brand": "Acme", "where": "unknown",
                         "first": True}],
    }  # fmt: skip
    out = cli.rematch(r, acme_matcher(cat))
    assert out["pick"] == "p05" and out["pick_unavailable"] is None and out["unavailable"] == ["Lenovo Legion 5"]
    assert out["offered"][1]["slug"] == "p05" and out["shown"] == ["p05", "p01"]
    assert [(x["slug"], x["first"]) for x in out["recommended"]] == [("p05", True), ("p01", True), ("p05", False)]
    assert r["pick"] is None and r["offered"][1]["slug"] is None  # the record itself is left alone


def test_rematch_places_a_short_name_on_the_laptop_the_conversation_showed(big):
    cat = catalogue(big)
    r = {
        "pick": None, "pick_unavailable": 'Acme 15.6"', "pick_brand": "Acme", "shown": ["p05"],
        "unavailable": ['Acme 15.6"'], "offered": [{"name": 'Acme 15.6"', "slug": None, "brand": "Acme"}],
        "recommended": [{"name": 'Acme 15.6"', "slug": None, "brand": "Acme", "where": "unknown", "first": True}],
    }  # fmt: skip
    out = cli.rematch(r, acme_matcher(cat))
    assert out["pick"] == "p05" and out["unavailable"] == [] and out["offered"][0]["slug"] == "p05"


def test_rematch_places_a_listing_of_the_versions_shown(big):
    versions = {"type": "versions", "slug": "p03", "versions": [{"label": "Acme p03 Nero siderale", "listings": []}]}
    r = {
        "pick": None, "pick_unavailable": "Nero siderale", "pick_brand": None, "shown": [],
        "unavailable": ["Nero siderale"], "offered": [{"name": "Nero siderale", "slug": None, "brand": None}],
        "recommended": [], "turns": [{"role": "interface", "text": "", "events": [versions]}],
    }  # fmt: skip
    out = cli.rematch(r, acme_matcher(catalogue(big)))
    assert out["pick"] == "p03" and out["shown"] == ["p03"]


def failed_turn(error):
    return [{"role": "user", "text": "Hi"}, {"role": "interface", "text": "", "events": [], "error": error}]


def test_a_failure_of_the_interface_counts_but_one_of_the_infrastructure_does_not(tmp_path, capsys):
    assert cli.interface_failure(rec("assistant:m", "a", False, end="error", turns=failed_turn("TimeoutError()")))
    assert not cli.interface_failure(rec("assistant:m", "a", False, end="error", turns=failed_turn("status_code: 429")))
    key_limit = "ModelAuthenticationError('status_code: 403, body: {'message': 'Key limit exceeded (total limit).'}')"
    assert not cli.interface_failure(rec("assistant:m", "a", False, end="error", turns=failed_turn(key_limit)))
    assert cli.interface_failure(rec("assistant:m", "a", False, end="error", turns=failed_turn("status_code: 403")))
    assert not cli.interface_failure(rec("assistant:m", "a", False, end="error", turns=[]))  # the run itself crashed
    assert not cli.interface_failure(rec("assistant:m", "a", True))
    rows = [
        rec("assistant:m", "a", False, end="error", turns=failed_turn("TimeoutError()"), violations=["no_choice"]),
        rec("assistant:m", "b", True),
        rec("assistant:m", "c", False, end="error", turns=failed_turn("status_code: 402"), violations=["no_choice"]),
        rec("bare:m", "a", True), rec("bare:m", "b", False), rec("bare:m", "c", True),
    ]  # fmt: skip
    f = write(tmp_path, rows)
    cli.main(["compare", str(f)])  # the timeout counts against the assistant; the credit cut-off is left out
    cap = capsys.readouterr()
    assert "1 dialogues that ended in an error that is not the interface's (1 of assistant:m)" in cap.err
    assert "| assistant:m | bare:m" in cap.out and " 2         | 0.50     | 0.50" in cap.out
    cli.main(["compare", str(f), "--keep-errors"])
    assert " 3         | 0.33     | 0.67" in capsys.readouterr().out
    cli.main(["compare", str(f), "--drop-errors"])
    assert " 1         | 1.00     | 0.00" in capsys.readouterr().out


def test_compare_reads_the_first_attempts_next_to_a_file_by_itself(tmp_path, capsys):
    main = write(tmp_path, [rec("assistant:m", "a", True), rec("bare:m", "a", True)], "run.jsonl")
    write(
        tmp_path,
        [rec("assistant:m", "a", False, end="error", turns=failed_turn("TimeoutError()"))],
        "run.retried.jsonl",
    )
    cli.main(["compare", str(main)])
    assert "-1.00" in capsys.readouterr().out  # run.retried.jsonl was read too: the failure, not the rerun, counts


def test_compare_refuses_records_the_user_saw_differently(tmp_path):
    one = write(
        tmp_path, [rec("assistant:m", "a", True, render="ui-1"), rec("bare:m", "a", True, render="ui-1")], "one.jsonl"
    )
    old = write(tmp_path, [rec("assistant:m", "b", True), rec("bare:m", "b", True)], "old.jsonl")
    with pytest.raises(SystemExit, match="different renderings"):
        cli.main(["compare", str(one), str(old)])
    cli.main(["compare", str(one), str(old), "--mixed-code"])


def test_a_run_waits_as_long_as_the_app_does(setup, tmp_path, monkeypatch):
    import laptopfinder.agent

    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    monkeypatch.setattr(laptopfinder.agent, "TURN_TIMEOUT_S", 90.0)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "good", "--only", "the-one"))
    assert json.loads(out.with_suffix(".meta.json").read_text())["args"]["turn_timeout"] == "90.0"
    cli.main(
        run_args(path, out, "-a", "good", "--only", "the-one", "--turn-timeout", "5", "-o", str(tmp_path / "b.jsonl"))
    )
    assert laptopfinder.agent.TURN_TIMEOUT_S == 5.0
    with pytest.raises(SystemExit, match="turn_timeout"):  # a file is resumed with the limit it was started with
        cli.main(run_args(path, out, "-a", "good", "--only", "the-one", "--resume", "--turn-timeout", "5"))


def test_the_three_arms_run_together_and_are_compared_in_pairs(setup, tmp_path, capsys, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, ["Acme p05"])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    cli.main(run_args(path, out, "-a", "m,bare-curated-knowledge:m,bare:m", "--only", "the-one", "--dry-run"))
    plan = capsys.readouterr().out
    assert "arm bare-curated-knowledge:m: plain LLM with Laptop Finder's curated knowledge of laptops" in plan
    cli.main(run_args(path, out, "-a", "m,bare-curated-knowledge:m,bare:m", "--only", "the-one"))
    by_arm = {r["arm"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert set(by_arm) == {"assistant:m", "bare-curated-knowledge:m", "bare:m"}
    curated = by_arm["bare-curated-knowledge:m"]
    assert curated["kind"] == "bare-curated-knowledge" and curated["curated"] and curated["bare"] != curated["curated"]
    capsys.readouterr()
    cli.main(["compare", str(out)])
    table = capsys.readouterr().out
    pairs = [tuple(c.strip() for c in line.split("|")[1:3]) for line in table.splitlines() if "difference" not in line]
    for pair in (
        ("assistant:m", "bare:m"),
        ("assistant:m", "bare-curated-knowledge:m"),
        ("bare-curated-knowledge:m", "bare:m"),
    ):
        assert pair in pairs
    rows = [
        rec("bare-curated-knowledge:m", "a", True, curated="c1"),
        rec("bare-curated-knowledge:m", "b", True, curated="c2"),
    ]
    with pytest.raises(SystemExit, match="bare-curated-knowledge arms ran on different instructions"):
        cli.main(["compare", str(write(tmp_path, rows, "c.jsonl"))])


def graded(pick, score, violations=(), name=None):
    """The fields of a record of a graded scenario: the laptop bought (top, second or any other)."""
    sd = {"target": {"models": {"top": 100, "second": 80}, "filter": {"price": [None, 9]}}}
    return {
        "scenario_def": sd, "pick": pick, "score": score, "violations": list(violations),
        "offered": [{"slug": pick, "name": name or pick}] if pick else [],
    }  # fmt: skip


def test_where_the_bought_laptop_lands_and_by_scenario(tmp_path, capsys):
    rows = [
        rec("assistant:m", "a", True, tests="x", **graded("top", 1.0, name="Top Laptop")),
        rec("assistant:m", "b", True, tests="x", **graded("other", 0.25, name="Other Laptop")),
        rec("bare:m", "a", True, tests="x", **graded("second", 0.8)),
        rec("bare:m", "b", False, tests="x", **graded("bad", 0.0, ["price"], name="Bad Laptop")),
        rec("bare:m", "c", False, tests="y", **graded(None, 0.0, ["no_choice"])),
    ]  # fmt: skip
    assert [report.landing(r) for r in rows] == ["top", "valid", "listed", "wrong", "none"]
    f = write(tmp_path, rows)
    cli.main(["compare", str(f), "--by-scenario"])
    out = capsys.readouterr().out
    assert "where the laptop bought lands" in out and "| 50%" in out
    assert "1.00 Top Laptop" in out and "0.25 Other Laptop" in out
    assert "0.00 Bad Laptop (price)" in out and "0.00 (none)" in out and "0.80 second" in out


def test_the_interfaces_own_pick_is_scored_apart_from_the_users_choice(big):
    o = Oracle(Target.from_dict({"filter": {"price": [None, 120]}}), big, Scoring.from_list(["accepted"]))
    v = cli.verdict(o, "p25", None, ["p01", "p25"], {"name": "P01", "slug": "p01"})
    assert (
        v["score"] == 0.0 and v["final_score"] == 1.0
    )  # the user bought a wrong laptop; the interface put a right one first
    assert cli.verdict(o, None, None, ["p01"], {"name": "Nokia", "slug": None})["final_score"] == 0.0
    assert cli.verdict(o, None, None, [])["final_score"] == 0.0


def test_a_laptop_nobody_sells_here_lands_as_none(tmp_path, capsys):
    r = rec("bare:m", "a", False, tests="x", **graded(None, 0.0, ["unavailable"]))
    r["pick_unavailable"] = "Dell XPS 13 9350"
    assert report.landing(r) == "none" and report.bought_name(r) == "(none)"  # as the phone harness counts it
    _, rows = report.scenario_rows([r])
    assert rows[0][2] == "0.00 (none)"


def test_the_final_metric_leaves_out_records_without_it():
    rows = [{"scenario": "a", "final_score": 1.0}, {"scenario": "a"}, {"scenario": "b"}]
    assert report.scenario_rates(rows, "final") == {"a": 1.0}


def test_scenario_columns_name_the_models_when_they_differ():
    rows = [rec("assistant:m1", "a", True, tests="x", **graded("top", 1.0)), rec("bare:m2", "a", True, tests="x")]
    assert report.scenario_rows(rows)[0] == ["scenario", "tests", "assistant:m1", "bare:m2"]
    same = [rec("assistant:m", "a", True, tests="x", **graded("top", 1.0)), rec("bare:m", "a", True, tests="x")]
    assert report.scenario_rows(same)[0] == ["scenario", "tests", "assistant", "bare"]


def test_a_fresh_run_does_not_inherit_the_first_attempts_of_an_earlier_one(setup, tmp_path, monkeypatch):
    path, _ = setup
    fake_models(monkeypatch, [])
    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeAssistant)
    out = tmp_path / "r.jsonl"
    stale = out.with_suffix(".retried.jsonl")
    stale.write_text("{}\n", encoding="utf-8")
    cli.main(run_args(path, out, "-a", "good", "--only", "cheap"))
    assert not stale.exists() and out.read_text()
