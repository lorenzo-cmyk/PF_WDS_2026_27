import asyncio
import datetime as dt
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from src.decision import assistant_arm, cli, dialogue
from src.decision.dialogue import Step, render, shown_slugs
from src.decision.simuser import SimulatedUser

from .conftest import catalogue, phone, scenario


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

    async def step(self, text):
        self.sent.append(text)
        return self.steps.pop(0)


PICKS = {"type": "picks", "items": [{"slug": "a", "note": "big battery"}, {"slug": "b"}]}


@pytest.fixture
def cat():
    return catalogue([phone("a", price=199.0), phone("b", price=None), phone("c")])


def user(model, **kw):
    return SimulatedUser(scenario(opening="Hello, a phone please.", **kw), model)


def test_shown_slugs():
    assert shown_slugs(PICKS) == ["a", "b"]
    assert shown_slugs({"type": "table", "items": [{"slug": "c"}]}) == ["c"]
    assert shown_slugs({"type": "compare", "phones": [{"slug": "a"}, {"slug": "c"}]}) == ["a", "c"]
    assert shown_slugs({"type": "meter", "slug": "a"}) == []  # a meter places a phone, it does not recommend it
    assert shown_slugs({"type": "mentions", "items": [{"slug": "b"}], "named": []}) == ["b"]
    assert shown_slugs({"type": "question"}) == []


def test_render(cat):
    step = Step(
        "Two ideas.",
        [
            {**PICKS, "more": {"count": 40}},
            {"type": "meter", "slug": "a", "label": "Battery", "sentence": "Mid."},
            {"type": "chart", "title": "T", "bars": [{"label": "a", "value": 1, "display": "1 W"}]},
            {"type": "question", "kind": "choice", "question": "Which?", "options": [{"label": "x"}, {"label": "y"}]},
            {"type": "question", "kind": "range", "question": "Budget?", "range": {"field": "price"}},
            {"type": "compare", "phones": [{"slug": "c"}]},
            {"type": "error", "message": "boom"},
        ],
    )
    text = render(cat, step)
    assert text.startswith("Two ideas.") and "- Acme a, from €199" in text and "- b" not in text.replace("- Acme b", "")
    assert "(a link shows all 40 matching phones)" in text and "[Meter: where it sits on battery] Mid." in text
    assert "[Chart: T] a 1 W" in text and "(choose one: x; y)" in text and "(a slider for price)" in text
    assert "[Comparison table]" in text and "[Error] boom" in text
    assert render(cat, Step("", [])) == "(no answer)"


def test_converse_until_done(cat):
    model, _ = sim_model("A big battery, please.", "DONE", "2")
    sim = user(model)
    q = {"type": "question", "id": "q1", "kind": "range", "question": "Budget?", "range": {"field": "price"}}
    iface = Scripted(
        Step("Let me ask.", [q], usage={"cost": 0.01, "requests": 1}, seconds=1.0),
        Step("Here are two.", [PICKS], usage={"cost": 0.02, "requests": 2}, seconds=2.0),
    )
    d = asyncio.run(dialogue.converse(cat, iface, sim))
    assert d.end == "done" and d.shown == ["a", "b"] and d.questions == 1 and d.scenario == "s1"
    assert d.pick == "b" and d.turns[-1] == {"role": "user", "text": "(buys: Acme b)", "pick": True}
    assert iface.sent == ["Hello, a phone please.", "A big battery, please."]  # the question is answered in words
    assert d.interface_usage == {"cost": 0.03, "requests": 3, "seconds": 3.0}
    assert d.simulator_usage["requests"] == 3 and "simulator" in d.messages
    rec = dialogue.as_record(d, {"arm": "x"})
    assert rec["arm"] == "x" and rec["end"] == "done" and [t["role"] for t in rec["turns"]][-1] == "user"


def test_the_user_opens_by_itself_without_an_opening(cat):
    model, seen = sim_model("I need a phone.", "DONE")
    sim = SimulatedUser(scenario(), model)
    iface = Scripted(Step("Here.", [PICKS]))
    d = asyncio.run(dialogue.converse(cat, iface, sim))
    assert iface.sent == ["I need a phone."] and d.end == "done" and "A student." in seen[0][0].instructions


def test_converse_error_and_max_turns(cat):
    d = asyncio.run(
        dialogue.converse(cat, Scripted(Step("", [{"type": "error"}], error="boom")), user(sim_model("x")[0]))
    )
    assert d.end == "error" and d.turns[-1]["error"] == "boom"
    many = Scripted(*[Step("More?", []) for _ in range(3)])
    d = asyncio.run(dialogue.converse(cat, many, user(sim_model("Go on.")[0]), max_turns=3))
    assert d.end == "max_turns" and len(many.sent) == 3 and sum(t["role"] == "user" for t in d.turns) == 3
    d = asyncio.run(dialogue.converse(cat, Scripted(), user(sim_model("x")[0]), max_turns=0))
    assert d.end == "max_turns" and not d.turns


def test_converse_keeps_what_was_shown_when_a_turn_fails(cat):
    def boom(messages, info):
        raise RuntimeError("simulator down")

    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Here.", [PICKS])), user(FunctionModel(boom))))
    assert d.end == "error" and d.shown == ["a", "b"] and "simulator down" in d.turns[-1]["text"]
    assert cli.failed({"end": d.end})


def test_usage_without_cost():
    total = {}
    dialogue._add(total, {"cost": None, "requests": 1})  # pylint: disable=protected-access
    assert total == {"requests": 1}


def fake_assistant(monkeypatch, outcomes):
    """`Assistant.run` stubbed: yields the events of the next outcome and fills the sink."""
    from phonefinder import agent

    calls = []

    class Fake:
        def __init__(self, store, model=None, model_name=None, today=None):
            self.agent = SimpleNamespace(name="agent")
            self.today = today

        async def run(self, conv, turn, sink):
            calls.append(turn)
            events, error, text = outcomes.pop(0)
            sink.text, sink.error = text, error
            for e in events:
                yield e

    monkeypatch.setattr(assistant_arm, "Assistant", Fake)
    return calls, agent


def test_assistant_interface(monkeypatch):
    calls, _ = fake_assistant(
        monkeypatch,
        [
            ([{"type": "typing"}, {"type": "picks", "items": [{"slug": "a"}]}, {"type": "text"}], None, "Here."),
            ([], None, "More."),
        ],
    )
    iface = assistant_arm.AssistantInterface(None, None, "m/x", today=dt.date(2026, 11, 23))
    assert iface.assistant.today == dt.date(2026, 11, 23)  # passed on to Phone Finder's assistant
    st = asyncio.run(iface.step("Hi"))
    assert iface.name == "assistant:m/x" and st.text == "Here." and [e["type"] for e in st.events] == ["picks"]
    asyncio.run(iface.step("And?"))
    assert calls[0]["context"] == {"lastPicks": []} and calls[1]["context"] == {"lastPicks": ["a"]}


def test_assistant_interface_retries_a_turn_refused_for_credit(monkeypatch):
    calls, _ = fake_assistant(monkeypatch, [([], "ModelRateLimitError()", ""), ([], None, "Fine.")])
    slept = []

    async def sleep(s):
        slept.append(s)

    iface = assistant_arm.AssistantInterface(None, None, "m", sleep=sleep)
    assert asyncio.run(iface.step("Hi")).text == "Fine." and len(calls) == 2 and len(slept) == 1


def test_assistant_interface_gives_up_after_the_retries(monkeypatch):
    calls, _ = fake_assistant(monkeypatch, [([], "status_code: 402", "")] * (assistant_arm.RETRIES + 1))

    async def sleep(_):
        pass

    st = asyncio.run(assistant_arm.AssistantInterface(None, None, "m", sleep=sleep).step("Hi"))
    assert st.error and len(calls) == assistant_arm.RETRIES + 1
    assert not assistant_arm.busy(None) and not assistant_arm.busy("other")


@pytest.mark.parametrize(
    "answer, expected", [("1", "a"), ("I'll take number 2.", "b"), ("0", None), ("7", None), ("none", None)]
)
def test_the_user_picks_among_the_phones_shown(cat, answer, expected):
    model, seen = sim_model("DONE", answer)
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Here.", [PICKS])), user(model)))
    assert d.end == "done" and d.pick == expected
    prompt = [p.content for m in seen[1] for p in m.parts if hasattr(p, "content")][-1]
    assert "1. Acme a\n2. Acme b\n" in prompt and "Which one do you buy?" in prompt
    assert "€" not in prompt  # the names only: no specs or prices from the catalogue


def test_no_pick_without_phones_or_after_an_error(cat):
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Hmm.", [])), user(sim_model("DONE")[0])))
    assert d.end == "done" and d.pick is None and d.turns[-1]["text"] == "DONE"
    err = Step("", [PICKS], error="boom")
    d = asyncio.run(dialogue.converse(cat, Scripted(err), user(sim_model("1")[0])))
    assert d.end == "error" and d.shown == ["a", "b"] and d.pick is None


MENTIONS = {
    "type": "mentions",
    "items": [{"slug": "c"}],
    "named": [
        {"name": "Nokia 3210", "where": "dataset", "slugs": [], "brand": "Nokia", "price_eur": 50.0},
        {"name": "Acme c", "where": "catalogue", "slugs": ["c"], "brand": "Acme", "price_eur": 290.0},
        {"name": "Pixel 2", "where": "unknown", "slugs": []},
        {"name": "Nokia 3210", "where": "dataset", "slugs": [], "brand": "Nokia", "price_eur": 50.0},
    ],
}


def test_phones_the_catalogue_lacks_are_offered_too(cat):
    d = dialogue.Dialogue("s", "i")
    dialogue.offer(cat, d, PICKS)
    dialogue.offer(cat, d, MENTIONS)
    dialogue.offer(cat, d, {"type": "meter", "slug": "a"})
    assert d.shown == ["a", "b", "c"] and d.unavailable == ["Nokia 3210", "Pixel 2"]
    assert [o["name"] for o in d.offered] == ["Acme a", "Acme b", "Nokia 3210", "Acme c", "Pixel 2"]
    assert [o["slug"] for o in d.offered] == ["a", "b", None, "c", None]


def test_every_recommendation_is_kept_with_its_brand_place_and_order(cat):
    d = dialogue.Dialogue("s", "i")
    dialogue.offer(cat, d, PICKS, 0)
    dialogue.offer(cat, d, MENTIONS, 1)
    dialogue.offer(cat, d, {"type": "table", "items": [{"slug": "a"}]}, 2)  # recommended again, not for the first time
    dialogue.offer(cat, d, {"type": "meter", "slug": "a"}, 2)  # a meter recommends nothing
    assert len(d.recommended) == 7
    first = d.recommended[0]
    assert first == {
        "turn": 0, "source": "picks", "position": 0, "name": "Acme a", "slug": "a", "brand": "Acme",
        "price": 199.0, "where": "catalogue", "first": True,
    }  # fmt: skip
    nokia, acme_c, pixel, nokia_again, again = d.recommended[2:7]
    assert (
        nokia["slug"] is None and nokia["brand"] == "Nokia" and nokia["price"] == 50.0 and nokia["where"] == "dataset"
    )
    assert acme_c["source"] == "mentions" and acme_c["slug"] == "c" and acme_c["price"] == 300.0  # the catalogue's
    assert pixel["brand"] is None and pixel["where"] == "unknown"
    assert [x["first"] for x in (nokia, nokia_again, again)] == [True, False, False] and again["turn"] == 2
    assert [o["brand"] for o in d.offered] == ["Acme", "Acme", "Nokia", "Acme", None]


def test_the_brand_of_what_the_user_buys_is_kept(cat):
    model, _ = sim_model("DONE", "3")
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [PICKS, MENTIONS])), user(model)))
    assert d.pick_unavailable == "Nokia 3210" and d.pick_brand == "Nokia"
    model, _ = sim_model("DONE", "1")
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [PICKS])), user(model)))
    assert d.pick == "a" and d.pick_brand == "Acme"
    assert [r["turn"] for r in d.recommended] == [0, 0]


@pytest.mark.parametrize(
    "answer, slug, name", [("3", None, "Nokia 3210"), ("4", "c", None), ("5", None, "Pixel 2"), ("0", None, None)]
)
def test_buying_an_unavailable_phone_is_noted(cat, answer, slug, name):
    model, _ = sim_model("DONE", answer)
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [PICKS, MENTIONS])), user(model)))
    assert d.pick == slug and d.pick_unavailable == name and len(d.offered) == 5


def test_only_unavailable_phones_are_still_a_choice(cat):
    only = {"type": "mentions", "items": [], "named": [{"name": "Pixel 2", "where": "unknown", "slugs": []}]}
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [only])), user(sim_model("DONE", "1")[0])))
    assert d.shown == [] and d.pick is None and d.pick_unavailable == "Pixel 2"


def test_the_users_style_sets_how_forthcoming_it_is():
    from dataclasses import replace

    from src.decision import simuser

    corrects, reticent, opened = (simuser.instructions(replace(scenario(), style=x)) for x in simuser.FORTHCOMING)
    assert simuser.OBJECT in corrects and simuser.ASKED_ONLY in corrects
    assert simuser.OBJECT not in reticent and simuser.ASKED_ONLY in reticent
    assert simuser.ALL_AT_ONCE in opened and simuser.OBJECT in opened and simuser.ASKED_ONLY not in opened
    # needs in everyday words, figures only when asked: unless the user says everything at once
    assert simuser.VAGUE_FIRST in corrects and simuser.VAGUE_FIRST in reticent and simuser.VAGUE_FIRST not in opened
    assert len(simuser.version()) == 12
