import asyncio
import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import cli, probe, report, simuser, verbal
from src.decision.probe import ProfileGuess, compare, kendall_tau
from src.decision.profiles import Profile


def prof(**kw):
    base = {"id": "p0001", "family": "compensatory", "vagueness": "low", "weights": {"battery": 0.6, "weight": 0.4}}
    return Profile(**{**base, **kw})


# ------------------------------------------------------------------ verbal


def test_strength_and_threshold_words():
    assert [verbal.strength(w) for w in (0.6, 0.3, 0.2, 0.1)] == [
        "by far the most important",
        "important",
        "matters somewhat",
        "a minor plus",
    ]
    assert verbal.threshold_words(0.45).startswith("about average")
    assert verbal.threshold_words(0.6).startswith("should be better")
    assert verbal.threshold_words(0.7).startswith("should be among")


def test_persona_every_family_and_limit():
    p = prof(budget=400, switches=["5g", "nfc"], max_weight=185, max_screen=6.3)
    s = verbal.persona(p)
    assert "at most €400" in s and "5G and NFC" in s and "185 g" in s and "6.3 inches" in s
    assert "1. battery life (by far the most important)" in s and "weigh these against each other" in s
    assert "brick" not in s and "feature" not in s  # implicit constraints are never said
    s = verbal.persona(prof(family="lexicographic"))
    assert "no fixed budget" in s and "nothing in particular" in s and "Battery life comes before everything" in s
    s = verbal.persona(prof(family="satisficing", thresholds={"battery": 0.7, "weight": 0.45}))
    assert "should be among the better ones" in s and "the cheapest" in s


def test_opening_low_states_everything():
    o = verbal.opening(prof(budget=400, switches=["5g"], max_weight=185, max_screen=6.3))
    assert "up to €400" in o and "It needs 5G." in o and "185 g" in o and "6.3 inches" in o
    assert "Battery life matters most, then a light phone." in o
    assert verbal.opening(prof()) == verbal.opening(prof())  # seeded by the id
    assert "fixed budget" in verbal.opening(prof())
    lex = verbal.opening(prof(family="lexicographic"))
    assert "comes before everything; after that a light phone" in lex
    single = verbal.opening(prof(family="lexicographic", weights={"battery": 1.0}))
    assert single.endswith("Battery life comes before everything.")
    sat = verbal.opening(prof(family="satisficing", thresholds={"battery": 0.5, "weight": 0.5}))
    assert "to be good enough, and then the cheapest" in sat


def test_opening_high_has_no_numbers():
    for i in range(30):
        o = verbal.opening(prof(id=f"x{i}", vagueness="high", budget=300, switches=["nfc"], max_weight=170))
        assert not any(ch.isdigit() for ch in o)
        assert o.split(" ", 1)[0] in ("Hi,", "Hello!")


# ------------------------------------------------------------------ simulated user


def scripted(*replies):
    """A model that answers with these texts in turn and records what it was sent."""
    seen = []

    def fn(messages, info):
        seen.append((messages, info))
        return ModelResponse(parts=[TextPart(replies[min(len(seen), len(replies)) - 1])])

    return FunctionModel(fn), seen


def test_simulated_user_talks_from_its_opening():
    model, seen = scripted("Around 400 euros.", "DONE.")
    u = simuser.SimulatedUser(prof(vagueness="high"), model)
    assert u.first_message == verbal.opening(u.profile)
    assert asyncio.run(u.reply("What's your budget?")) == "Around 400 euros."
    msgs, info = seen[0]
    assert "not very forthcoming" in info.instructions and "battery life" in info.instructions
    texts = [p.content for m in msgs for p in m.parts if hasattr(p, "content")]
    assert u.first_message in texts and "What's your budget?" in texts
    assert simuser.SimulatedUser.done(asyncio.run(u.reply("Here are three phones.")))
    assert not simuser.SimulatedUser.done("Done with work, now phones?")
    assert u.usage.requests == 2 and u.usage.cost is None and u.usage.seconds >= 0


def test_usage_add_cost():
    a = simuser.Usage(1, 10, 5, None, 1.0)
    a.add(simuser.Usage(1, 10, 5, 0.25, 1.0))
    a.add(simuser.Usage(1, 10, 5, None, 1.0))
    assert (a.requests, a.input_tokens, a.cost, a.seconds) == (3, 30, 0.25, 3.0)


# ------------------------------------------------------------------ probe


def test_kendall_tau():
    assert kendall_tau(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert kendall_tau(["a", "b", "c"], ["c", "b", "a"]) == -1.0
    assert kendall_tau(["a", "b"], ["a", "x"]) is None


def test_compare_satisficing_counts_price():
    p = prof(family="satisficing", thresholds={"battery": 0.5, "weight": 0.5})
    c = compare(p, ProfileGuess(budget="no_limit", priorities=["battery", "weight", "price"]))
    assert c["priorities_invented"] == [] and c["priorities_recall"] == 1.0


def test_compare():
    p = prof(budget=400, switches=["5g"], max_weight=185)
    g = ProfileGuess(
        budget="amount",
        budget_eur=410,
        must_have=["5g", "nfc"],
        max_weight_g=185,
        priorities=["battery", "storage"],
        other_wishes=["a good camera"],
    )
    c = compare(p, g)
    assert c["budget_said"] and c["budget_ok"] and not c["must_have_ok"] and c["must_have_invented"] == ["nfc"]
    assert c["max_weight_ok"] and c["max_screen_ok"] and c["top_ok"] and c["priorities_recall"] == 0.5
    assert c["priorities_invented"] == ["storage"] and c["order_tau"] is None and c["other_wishes"]
    none = compare(prof(), ProfileGuess(budget="no_limit"))
    assert none["budget_ok"] and not none["top_ok"] and none["must_have_ok"]
    assert not compare(prof(), ProfileGuess(budget="not_said"))["budget_said"]
    assert not compare(p, ProfileGuess(budget="amount", budget_eur=None))["budget_ok"]


GUESS = {"budget": "no_limit", "must_have": [], "priorities": ["battery", "weight"], "other_wishes": []}


def test_run_probe():
    sim, seen = scripted("Battery first, then weight.", "No limit.", "None of those.", "Not really.", "Not much.")
    r = asyncio.run(probe.run_probe(prof(), sim, TestModel(custom_output_args=GUESS)))
    assert len(seen) == len(probe.QUESTIONS)
    assert [w for w, _ in r["turns"]] == ["user"] + ["assistant", "user"] * len(probe.QUESTIONS)
    assert r["full"]["top_ok"] and r["full"]["order_tau"] == 1.0 and r["opening"]["budget_ok"]
    assert r["simulator_usage"]["requests"] == 5 and r["extractor_usage"]["requests"] == 2
    assert "Buyer: " in probe.transcript(r["turns"]) and "Assistant: " in probe.transcript(r["turns"])


def test_probe_rows():
    stage = {
        "budget_ok": True,
        "must_have_ok": True,
        "top_ok": False,
        "priorities_recall": 0.5,
        "order_tau": None,
        "must_have_invented": [],
        "priorities_invented": [],
        "other_wishes": ["camera"],
    }
    recs = [
        {"simulator": "m", "vagueness": "low", "opening": stage, "full": {**stage, "order_tau": 1.0}},
        {"simulator": "m", "vagueness": "low", "error": "boom"},
    ]
    rows = report.probe_rows(recs)
    assert [r[:4] for r in rows] == [["m", "low", "opening", "1"], ["m", "low", "full", "1"]]
    assert rows[0][8] == "-" and rows[1][8].startswith("1.00") and rows[0][9].startswith("100%")


# ------------------------------------------------------------------ cli


@pytest.fixture
def profile_file(tmp_path):
    path = tmp_path / "p.jsonl"
    from src.decision import profiles

    profiles.save([prof(), prof(id="p0002", vagueness="high")], path)
    return path


def test_persona_command(profile_file, capsys):
    cli.main(["persona", "-p", str(profile_file), "--first", "1"])
    out = capsys.readouterr().out
    assert "== p0001" in out and "Opening: " in out and "What you know about yourself" in out


def test_probe_command(profile_file, tmp_path, capsys, monkeypatch):
    def fake_model(name):
        if name == "bad":
            raise RuntimeError("no key")
        if name == "ext":
            return TestModel(custom_output_args=GUESS)
        return scripted("Battery, then weight.")[0]

    monkeypatch.setattr(cli, "make_model", fake_model)
    out_file = tmp_path / "probe.jsonl"
    cli.main(["probe", "-p", str(profile_file), "-m", "sim", "--extractor", "ext", "-j", "2", "-o", str(out_file)])
    recs = [json.loads(x) for x in out_file.read_text().splitlines()]
    assert len(recs) == 2 and all(r["simulator"] == "sim" for r in recs)
    out = capsys.readouterr().out
    assert "2 interviews (0 failed)" in out and "| sim" in out and "sim: cost not reported" in out
    cli.main(["probe", "-p", str(profile_file), "-m", "bad", "--extractor", "ext", "-o", str(out_file)])
    out = capsys.readouterr().out
    assert "2 interviews (2 failed)" in out and "RuntimeError: no key" in out
    cli.main(["probe", "-p", str(profile_file), "-m", "sim", "--extractor", "ext", "-o", str(out_file), "--resume"])
    recs = [json.loads(x) for x in out_file.read_text().splitlines()]
    assert len(recs) == 2 and not any(r.get("error") for r in recs)  # the two failed interviews ran again


def test_probe_command_reports_cost(profile_file, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        cli,
        "make_model",
        lambda name: TestModel(custom_output_args=GUESS) if name == "ext" else scripted("Battery.")[0],
    )
    monkeypatch.setattr(simuser, "usage_of", lambda res, s: simuser.Usage(1, 1, 1, 0.5, s))
    monkeypatch.setattr(probe, "usage_of", lambda res, s: simuser.Usage(1, 1, 1, 0.5, s))
    cli.main(["probe", "-p", str(profile_file), "-m", "sim", "--extractor", "ext", "-o", str(tmp_path / "x.jsonl")])
    assert "sim: simulator $5.0000, with extraction $7.0000" in capsys.readouterr().out


def test_run_with_retry():
    from pydantic_ai.exceptions import ModelHTTPError

    calls, waits = [], []

    class Flaky:
        def __init__(self, fails, status=402):
            self.fails, self.status = fails, status

        async def run(self, _prompt, **kw):
            calls.append(kw)
            if len(calls) <= self.fails:
                raise ModelHTTPError(self.status, "m", {"message": "busy"})
            return "ok"

    async def wait(s):
        waits.append(s)

    assert asyncio.run(simuser.run_with_retry(Flaky(2), "hi", sleep=wait, x=1)) == "ok"
    assert len(calls) == 3 and calls[0] == {"x": 1} and waits == [10.0, 20.0]
    calls.clear()
    with pytest.raises(ModelHTTPError):
        asyncio.run(simuser.run_with_retry(Flaky(1, status=500), "hi", sleep=wait))
    calls.clear()
    with pytest.raises(ModelHTTPError):
        asyncio.run(simuser.run_with_retry(Flaky(99), "hi", sleep=wait))
    assert len(calls) == simuser.RETRIES + 1


def test_thinking_is_kept_in_the_messages():
    from pydantic_ai.messages import ThinkingPart

    def fn(messages, info):
        return ModelResponse(parts=[ThinkingPart("They want battery first."), TextPart("Battery, mostly.")])

    u = simuser.SimulatedUser(prof(), FunctionModel(fn))
    assert asyncio.run(u.reply("What matters?")) == "Battery, mostly."
    dumped = simuser.dump_messages(u.history)
    parts = [p for m in dumped for p in m["parts"]]
    assert {"part_kind": "thinking", "content": "They want battery first."}.items() <= next(
        p for p in parts if p["part_kind"] == "thinking"
    ).items()
    assert json.dumps(dumped)  # plain JSON


def test_new_messages_keeps_a_trimmed_history_whole():
    a, b, c = object(), object(), object()
    log = simuser.new_messages([], [a, b])
    assert simuser.new_messages(log, [b, c]) == [a, b, c]  # `a` was trimmed from what the model is resent


def test_probe_records_messages():
    sim, _ = scripted("Battery.", "No limit.", "None.", "No.", "No.")
    r = asyncio.run(probe.run_probe(prof(), sim, TestModel(custom_output_args=GUESS)))
    assert len(r["messages"]["simulator"]) == 2 + 2 * len(probe.QUESTIONS)
    assert len(r["messages"]["extractor"]) >= 4  # two extractions, request and reply each
    g, _ = asyncio.run(probe.extract(TestModel(custom_output_args=GUESS), [("user", "Hi")]))
    assert g.budget == "no_limit"
