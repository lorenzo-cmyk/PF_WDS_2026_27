import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import assistant_arm, cli, dialogue, report
from src.decision.dialogue import Step, coded_answer, render, shown_slugs
from src.decision.profiles import Profile
from src.decision.simuser import SimulatedUser

from .conftest import catalogue, phone


def prof(**kw):
    base = {"id": "p0001", "family": "compensatory", "vagueness": "low", "weights": {"battery": 1.0}}
    return Profile(**{**base, **kw})


def sim_model(*replies):
    seen = []

    def fn(messages, info):
        seen.append(messages)
        return ModelResponse(parts=[TextPart(replies[min(len(seen), len(replies)) - 1])])

    return FunctionModel(fn), seen


class Scripted:
    """An interface that answers with these steps in turn and records what it was sent."""

    name = "scripted"

    def __init__(self, *steps):
        self.steps, self.sent = list(steps), []

    async def step(self, text, answer):
        self.sent.append((text, answer))
        return self.steps.pop(0)


PICKS = {"type": "picks", "items": [{"slug": "a", "note": "big battery"}, {"slug": "b"}]}


@pytest.fixture
def cat():
    return catalogue([phone("a", price=199.0), phone("b", price=None), phone("c")])


def test_shown_slugs():
    assert shown_slugs(PICKS) == ["a", "b"]
    assert shown_slugs({"type": "table", "items": [{"slug": "c"}]}) == ["c"]
    assert shown_slugs({"type": "compare", "phones": [{"slug": "a"}, {"slug": "c"}]}) == ["a", "c"]
    assert shown_slugs({"type": "meter", "slug": "a"}) == []  # a meter places a phone, it does not recommend it
    assert shown_slugs({"type": "mentions", "items": [{"slug": "b"}], "named": []}) == ["b"]
    assert shown_slugs({"type": "question"}) == []


def test_render(cat):
    events = [
        PICKS,
        {"type": "table", "items": [{"slug": "c"}, {"slug": "zzz"}]},
        {"type": "compare", "phones": [{"slug": "a"}, {"slug": "c"}]},
        {"type": "meter", "slug": "a", "label": "Battery"},
        {"type": "chart", "title": "By brand", "bars": [{"label": "Acme", "value": 3, "display": "3"}]},
        {
            "type": "question",
            "kind": "choice",
            "question": "What first?",
            "multiple": True,
            "options": [{"value": "x", "label": "Battery"}, {"value": "y", "label": "Price"}],
        },
        {"type": "question", "kind": "range", "question": "Budget?", "range": {"field": "price"}},
        {"type": "error", "message": "Oops"},
        {"type": "combos"},
    ]
    s = render(cat, Step("Here you go.", events))
    assert s.startswith("Here you go.")
    assert '- Acme a, from €199 (6.5", 190 g, 5,000 mAh, 33 W, 120 Hz, 8/256 GB): big battery' in s
    assert '- Acme b (6.5"' in s and "- zzz" in s
    assert "[Comparison table]" in s and "[Meter: where it sits on battery]" in s and "Acme 3" in s
    assert "(choose one or more: Battery; Price)" in s and "(a slider for price)" in s and "[Error] Oops" in s
    assert render(cat, Step("", [])) == "(no answer)"
    one = {"type": "question", "kind": "choice", "question": "Q", "options": [{"value": "x", "label": "X"}]}
    assert "(choose one: X)" in render(cat, Step("", [one]))


def test_coded_answer():
    p = prof(budget=400, max_weight=180)
    assert coded_answer(p, {"kind": "range", "id": "q1", "range": {"field": "price"}}) == {
        "questionId": "q1",
        "value": [0, 400],
    }
    assert coded_answer(p, {"kind": "range", "id": "q2", "range": {"field": "weight"}})["value"] == [100, 180]
    assert coded_answer(p, {"kind": "range", "range": {"field": "battery"}}) is None
    assert coded_answer(prof(), {"kind": "range", "range": {"field": "price"}}) is None
    assert coded_answer(p, {"kind": "choice"}) is None


def test_converse_until_done(cat):
    model, seen = sim_model("Battery matters, thanks.", "DONE")
    sim = SimulatedUser(prof(budget=400), model)
    q = {"type": "question", "id": "q1", "kind": "range", "question": "Budget?", "range": {"field": "price"}}
    iface = Scripted(
        Step("Let me ask.", [q], usage={"cost": 0.01, "requests": 1}, seconds=1.0),
        Step("Here are two.", [PICKS], usage={"cost": 0.02, "requests": 2}, seconds=2.0),
        Step("And one more.", [{"type": "meter", "slug": "c"}, {"type": "compare", "phones": [{"slug": "a"}]}]),
    )
    d = asyncio.run(dialogue.converse(cat, iface, sim))
    assert d.end == "done" and d.shown == ["a", "b"] and d.questions == 1 and d.coded_answers == 1
    assert iface.sent[0] == (sim.first_message, None)
    assert iface.sent[1] == ("Between €0 and €400", {"questionId": "q1", "value": [0, 400]})
    assert iface.sent[2] == ("Battery matters, thanks.", None)
    assert d.interface_usage == {"cost": 0.03, "requests": 3, "seconds": 3.0}
    assert d.simulator_usage["requests"] == 2 and d.seconds >= 0
    # the coded exchange is in the simulated user's history
    texts = [p.content for m in seen[0] for p in m.parts if hasattr(p, "content")]
    assert "Between €0 and €400" in texts
    rec = dialogue.as_record(d, {"arm": "x"})
    assert rec["arm"] == "x" and rec["end"] == "done" and [t["role"] for t in rec["turns"]][-1] == "user"


def test_converse_error_and_max_turns(cat):
    sim = SimulatedUser(prof(), sim_model("Tell me more.")[0])
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("", [{"type": "error"}], error="boom")), sim))
    assert d.end == "error" and d.turns[-1]["error"] == "boom"
    many = Scripted(*[Step("More?", []) for _ in range(3)])
    d = asyncio.run(dialogue.converse(cat, many, SimulatedUser(prof(), sim_model("Go on.")[0]), max_turns=3))
    assert d.end == "max_turns" and len(many.sent) == 3 and sum(t["role"] == "user" for t in d.turns) == 3


def test_assistant_interface(monkeypatch):
    calls = []

    async def fake_run(self, conv, turn, sink):
        calls.append(turn)
        sink.text, sink.usage, sink.tool_calls, sink.seconds = "Hi", {"cost": 0.1}, [{"tool": "run_sql"}], 1.5
        for e in ({"type": "typing"}, {"type": "text", "delta": "Hi"}, PICKS, {"type": "done"}):
            yield e

    monkeypatch.setattr(assistant_arm.Assistant, "run", fake_run)
    iface = assistant_arm.AssistantInterface(store=None, model="test", model_name="m/x")
    assert iface.name == "assistant:m/x"
    st = asyncio.run(iface.step("hello", None))
    assert st.text == "Hi" and st.events == [PICKS] and st.usage == {"cost": 0.1} and st.seconds == 1.5
    asyncio.run(iface.step("Between €0 and €400", {"questionId": "q", "value": [0, 400]}))
    assert calls == [
        {"text": "hello", "context": {"lastPicks": []}},
        {
            "text": "Between €0 and €400",
            "context": {"lastPicks": ["a", "b"]},  # the last cards' phones, as the app sends them
            "answer": {"questionId": "q", "value": [0, 400]},
        },
    ]
    assert iface.extractor_usage is None and "extractor" not in iface.messages()


def test_assistant_interface_retries_a_turn_refused_for_credit(monkeypatch):
    attempts, waits = [], []

    async def fake_run(self, conv, turn, sink):
        attempts.append(conv.pending_question)
        conv.pending_question = None  # as the assistant does at the start of every turn
        if len(attempts) < 3:
            sink.error = "ModelQuotaExceededError('status_code: 402, ...')"
            yield {"type": "error", "message": "out of credit"}
            return
        sink.text = "Here."
        yield PICKS

    async def no_wait(s):
        waits.append(s)

    monkeypatch.setattr(assistant_arm.Assistant, "run", fake_run)
    iface = assistant_arm.AssistantInterface(None, "test", "m/x", sleep=no_wait)
    iface.conv.pending_question = {"id": "q"}
    st = asyncio.run(iface.step("Between €0 and €400", {"questionId": "q", "value": [0, 400]}))
    assert st.events == [PICKS] and not st.error and len(waits) == 2
    assert attempts == [{"id": "q"}] * 3  # every attempt answers the same question
    assert assistant_arm.busy("ModelHTTPError(status_code: 429)") and not assistant_arm.busy("UsageLimitExceeded()")
    assert not assistant_arm.busy(None)


def test_assistant_interface_gives_up_after_the_retries(monkeypatch):
    async def fake_run(self, conv, turn, sink):
        sink.error = "ModelQuotaExceededError('402')"
        yield {"type": "error", "message": "out of credit"}

    async def no_wait(s):
        pass

    monkeypatch.setattr(assistant_arm.Assistant, "run", fake_run)
    iface = assistant_arm.AssistantInterface(None, "test", "m/x", sleep=no_wait)
    st = asyncio.run(iface.step("hi", None))
    assert st.error and st.events == [{"type": "error", "message": "out of credit"}]


def test_assistant_interface_reads_its_text(monkeypatch):
    from src.decision.llm_arms import MentionReader
    from src.decision.names import Known, Matcher

    async def fake_run(self, conv, turn, sink):
        sink.text = "The Acme c is also worth a look."
        yield PICKS

    monkeypatch.setattr(assistant_arm.Assistant, "run", fake_run)
    matcher = Matcher([Known("Acme", "Acme c", "c", False)], {"c": 300.0})
    reader = MentionReader(matcher, TestModel(custom_output_args={"phones": [{"name": "Acme c", "price_eur": None}]}))
    iface = assistant_arm.AssistantInterface(None, "test", "m/x", reader)
    st = asyncio.run(iface.step("hi", None))
    assert st.events[0] == PICKS and st.events[1]["items"] == [{"slug": "c"}]
    assert iface.extractor_usage.requests == 1 and "extractor" in iface.messages()


def test_converse_keeps_what_was_shown_when_a_turn_fails(cat):
    def boom(messages, info):
        raise RuntimeError("simulator down")

    sim = SimulatedUser(prof(), FunctionModel(boom))
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Here.", [PICKS])), sim))
    assert d.end == "error" and d.shown == ["a", "b"] and "simulator down" in d.turns[-1]["text"]


def drec(arm, end="done", cost=0.01, **kw):
    return {
        "arm": arm,
        "end": end,
        "turns": [{"role": "user"}, {"role": "interface"}],
        "questions": 1,
        "shown": ["a"],
        "interface_usage": {"cost": cost} if cost is not None else {},
        "seconds": 10.0,
        **kw,
    }


def test_dialogue_rows():
    rows = report.dialogue_rows([drec("assistant:x"), drec("assistant:x", end="error", cost=None), drec("random")])
    assert [r[0] for r in rows] == ["random", "assistant:x"]
    assert rows[1][2].startswith("50%") and rows[1][3].startswith("50%") and rows[1][7] == "0.0100"
    assert report.dialogue_rows([drec("a", cost=None)])[0][7] == "-"


def test_converse_command(tmp_path, capsys, monkeypatch, big):
    from src.decision import profiles

    cat = catalogue(big)
    monkeypatch.setattr(cli, "load_catalogue", lambda: (cat, {"phones": 30, "prices_snapshot": "x", "data_dir": "."}))
    monkeypatch.setattr(cli, "load_store", lambda c, m: None)
    monkeypatch.setattr(cli, "load_matcher", lambda c, m: None)

    def make(name):
        if name == "sim":
            return sim_model("DONE")[0]
        if name == "ext":
            return TestModel(custom_output_args={"phones": []})
        return name

    monkeypatch.setattr(cli, "make_model", make)

    class FakeIface:
        def __init__(self, store, model, model_name, reader=None, questions=True):
            if model_name == "bad":
                raise RuntimeError("no such model")
            self.name = f"assistant:{model_name}"

        async def step(self, text, answer):
            return Step(
                "Try these.", [{"type": "picks", "items": [{"slug": "p29"}, {"slug": "p00"}]}], usage={"cost": 0.05}
            )

    monkeypatch.setattr(assistant_arm, "AssistantInterface", FakeIface)
    path = tmp_path / "p.jsonl"
    profiles.save([prof(), prof(id="p0002", family="lexicographic")], path)
    out = tmp_path / "c.jsonl"
    cli.main(["converse", "-p", str(path), "-a", "good,bad", "-m", "sim", "--extractor", "ext", "-o", str(out)])
    recs = [json.loads(x) for x in out.read_text().splitlines()]
    good = [r for r in recs if r["arm"] == "assistant:good"]
    assert len(recs) == 4 and all(r["end"] == "done" and r["slug"] == "p29" and r["top1"] for r in good)
    bad = [r for r in recs if r["arm"] == "assistant:bad"]
    assert all(r["end"] == "error" and r["violations"] == ["no_choice"] and "no such model" in r["crash"] for r in bad)
    text = capsys.readouterr().out
    assert "4 dialogues with simulator sim" in text and "| assistant:good" in text and "no such model" in text


def test_converse_with_no_turns_and_usage_without_cost(cat):
    d = asyncio.run(dialogue.converse(cat, Scripted(), SimulatedUser(prof(), sim_model("x")[0]), max_turns=0))
    assert d.end == "max_turns" and not d.turns
    total = {}
    dialogue._add(total, {"cost": None, "requests": 1})  # pylint: disable=protected-access
    assert total == {"requests": 1}


def test_load_store_real_dataset():
    """The read-only store on the real catalogue, when this checkout has the data (skipped otherwise)."""
    from phonefinder import config

    if config.missing_dataset() or config.missing_prices():
        pytest.skip("no dataset in this checkout")
    cat, meta = cli.load_catalogue()
    store = cli.load_store(cat, meta)
    assert store.query("select count(*) from phones").rows[0][0] == len(cat.phones)


def test_noq_assistant_has_no_question_tools():
    seen = []

    async def stream(messages, info):
        seen.append(info)
        yield "Take the Acme a."

    store = SimpleNamespace(catalogue=catalogue([phone("a")]))
    with_q = assistant_arm.AssistantInterface(store, FunctionModel(stream_function=stream), "m/x")
    assert asyncio.run(with_q.step("Hi", None)).text == "Take the Acme a."
    noq = assistant_arm.AssistantInterface(store, FunctionModel(stream_function=stream), "m/x", questions=False)
    assert noq.name == "noq:m/x"
    st = asyncio.run(noq.step("Hi", None))
    assert st.text == "Take the Acme a." and st.error is None
    asked = {t.name for t in seen[0].output_tools}
    assert {"ask_range", "ask_choice"} <= asked and not {t.name for t in seen[1].output_tools}
    assert assistant_arm.NO_QUESTIONS in seen[1].instructions and "Phone Finder" in seen[1].instructions
    assert noq.assistant.agent.name == with_q.assistant.agent.name  # everything else is the same agent's
    msgs = with_q.messages()["interface"]
    assert [m["kind"] for m in msgs] == ["request", "response"]
    assert msgs[1]["parts"][0]["content"] == "Take the Acme a."


def test_an_interface_error_after_picks_ends_the_dialogue_keeping_them(cat):
    """A turn that showed cards and then failed (out of credit, a usage limit): the dialogue ends in an error, the
    cards still count as shown, and `compare` / `--resume` treat it as failed."""
    sim = SimulatedUser(prof(), FunctionModel(lambda m, i: ModelResponse(parts=[TextPart("more?")])))
    err = Step("", [PICKS, {"type": "error", "message": "out of credit"}], error="ModelQuotaExceededError()")
    d = asyncio.run(dialogue.converse(cat, Scripted(err), sim))
    assert d.end == "error" and d.shown == ["a", "b"] and cli.failed({"end": d.end})
