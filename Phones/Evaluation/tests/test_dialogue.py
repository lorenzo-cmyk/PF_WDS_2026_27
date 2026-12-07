import asyncio
import datetime as dt
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from src.decision import assistant_arm, cli, dialogue
from src.decision.dialogue import Step, render, shown_slugs
from src.decision.simuser import SimulatedUser, undoubled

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


@pytest.fixture
def keep_order(monkeypatch):
    """The choice list is shuffled: these tests read it in the order the phones were shown."""
    monkeypatch.setattr(dialogue.random.Random, "shuffle", lambda self, x: None)


def user(model, **kw):
    return SimulatedUser(scenario(opening="Hello, a phone please.", **kw), model)


def test_a_reply_the_model_doubled_reaches_the_interface_once():
    sim = user(sim_model("Cheaper ones?Cheaper ones?")[0])
    assert asyncio.run(sim.reply("Here.")) == "Cheaper ones?"
    assert undoubled("1111") == "1111" and undoubled("11") == "11"  # a short answer may be a real one
    assert undoubled("Yes, yes.") == "Yes, yes." and undoubled("ab cd ab cd") == "ab cd ab cd"  # odd length: kept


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
            {"type": "meter", "slug": "a", "label": "Battery", "value": "5,000 mAh", "sentence": "Mid."},
            {"type": "chart", "title": "T", "bars": [{"label": "a", "value": 1, "display": "1 W"}]},
            {
                "type": "question",
                "kind": "choice",
                "question": "Which?",
                "options": [{"label": "x"}, {"label": "y", "hint": "cheaper"}],
            },
            {"type": "question", "kind": "range", "question": "Budget?", "range": {"field": "price"}},
            {"type": "compare", "phones": [{"slug": "c"}]},
            {"type": "followups", "items": ["Show cheaper", "Compare them"]},
            {"type": "error", "message": "boom"},
        ],
    )
    text = render(cat, step)
    assert text.startswith("Two ideas.") and "- Acme a\n    big battery" in text
    assert "(a link shows all 40 matching phones)" in text
    assert "[Meter: where it sits on battery] Acme a: 5,000 mAh. Mid." in text
    assert (
        "[Chart: T] a 1 W" in text
        and "(choose one: x; y (cheaper); or Skip)" in text
        and "(a slider for price; or Skip)" in text
    )
    assert "[Comparison table: Acme c]" in text and "[Error] boom" in text
    assert "[Quick replies] Show cheaper | Compare them" in text
    assert render(cat, Step("", [])) == "(no answer)"


def shown_phone():
    """A phone with a card as the catalogue builds one: the rows the frontend draws, and no weight, 5G or NFC."""
    ph = phone("x", price=325.0, weight=179.0, nfc=True, **{"5g": True})
    ph.card.update(
        price="€325",
        released="March 2026",
        status="Coming soon",
        specs={
            "soc": {"value": "Exynos 1680"},
            "memory": {"value": "8 GB RAM", "detail": "128 GB storage"},
            "rearCamera": "50 MP + 12 MP",
            "battery": {"value": "5,000 mAh", "detail": "45 W wired"},
            "screen": {"value": '6.7" AMOLED', "detail": "120 Hz"},
        },
    )
    ph.cells = {
        "released": "Mar 2026",
        "price": "€325",
        "battery": "5,000 mAh",
        "weight": "179 g",
        "soc": "Exynos 1680",
    }
    return ph


def test_render_shows_what_the_frontend_shows_and_not_what_the_oracle_judges_by():
    cat = catalogue([shown_phone()])
    picks = render(cat, Step("", [{"type": "picks", "items": [{"slug": "x", "note": "good value"}]}]))
    assert picks == "[Phone cards]\n- Acme x, €325\n    good value"  # the chat's compact card: no date, status or rows
    assert "Exynos" not in picks and "5,000" not in picks and "Released" not in picks and "179" not in picks
    table = render(cat, Step("", [{"type": "table", "items": [{"slug": "x"}]}]))
    assert table == "[Table of phones]\n- Acme x: released Mar 2026, price €325, battery 5,000 mAh, weight 179 g"
    rows = [
        {"label": "Price", "values": ["€325", None], "raw": [325.0, None], "better": "low"},
        {"label": "Weight", "values": ["179 g", "190 g"], "raw": [179.0, 190.0], "better": "low"},
        {"label": "Battery", "values": ["5,000 mAh", "5,000 mAh"], "raw": [5000, 5000], "better": "high"},
    ]
    compare = render(
        cat, Step("", [{"type": "compare", "phones": [{"slug": "x"}, {"slug": "y"}], "rows": rows, "note": "N."}])
    )
    assert compare == (
        "[Comparison table: Acme x | y]\nPrice: €325 | Not listed\nWeight: 179 g (lower) | 190 g\n"
        "Battery: 5,000 mAh | 5,000 mAh\nN."
    )
    versions = {
        "type": "versions", "slug": "x", "brand": "Acme", "name": "x",
        "versions": [{"label": "8/128 GB", "price": "€325", "detail": "1 offer", "listings": [{"name": "L"}],
                      "amazon": {"price": "€330", "detail": "1 listing"}}, {"label": "Other", "detail": "unknown"}],
    }  # fmt: skip
    assert render(cat, Step("", [versions])) == (
        "[Versions and prices: Acme x]\n8/128 GB: from €325, 1 offer | Amazon.it: from €330, 1 listing\nOther: unknown"
    )
    combos = {"type": "combos", "slug": "x", "capabilities": {"LTE CA": 4}}
    assert "[Network combinations: Acme x] LTE CA: 4" in render(cat, Step("", [combos]))


@pytest.mark.usefixtures("keep_order")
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


def test_the_quick_replies_under_an_answer_reach_the_user(monkeypatch):
    fake_assistant(
        monkeypatch,
        [([{"type": "text"}, {"type": "done", "suggestions": ["Cheaper?", "Compare"]}], None, "Here.")],
    )
    st = asyncio.run(assistant_arm.AssistantInterface(None, None, "m").step("Hi"))
    assert st.events == [{"type": "followups", "items": ["Cheaper?", "Compare"]}]
    fake_assistant(monkeypatch, [([{"type": "done", "suggestions": []}], None, "Here.")])
    assert asyncio.run(assistant_arm.AssistantInterface(None, None, "m").step("Hi")).events == []  # none: nothing shown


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
@pytest.mark.usefixtures("keep_order")
def test_the_user_picks_among_the_phones_shown(cat, answer, expected):
    model, seen = sim_model("DONE", answer)
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Here.", [PICKS])), user(model)))
    assert d.end == "done" and d.pick == expected
    prompt = [p.content for m in seen[1] for p in m.parts if hasattr(p, "content")][-1]
    assert "1. Acme a, €199\n2. Acme b\n" in prompt and "Which one do you buy?" in prompt
    assert "mAh" not in prompt and "€199" in prompt  # the name and the price: no specs from the catalogue


@pytest.mark.usefixtures("keep_order")
def test_a_card_that_names_a_configuration_shows_and_sells_at_its_price(cat):
    dialogue.offer(cat, dialogue.Dialogue("s", "i"), {"type": "followups", "items": ["Cheaper?", "Compare them"]})
    version = {"label": "512 GB · 8 GB RAM", "price": "€449", "amount": 449.0}
    ev = {"type": "picks", "items": [{"slug": "a", "note": "n", "version": version}, {"slug": "b"}]}
    assert ", €449 (512 GB · 8 GB RAM)\n    n" in render(cat, Step("", [ev]))
    model, seen = sim_model("DONE", "1")
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Here.", [ev])), user(model)))
    prompt = [p.content for m in seen[1] for p in m.parts if hasattr(p, "content")][-1]
    assert "1. Acme a, €449\n" in prompt and d.recommended[0]["price"] == 449.0 and d.pick == "a"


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


@pytest.mark.usefixtures("keep_order")
def test_the_brand_of_what_the_user_buys_is_kept(cat):
    model, _ = sim_model("DONE", "3")
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [PICKS, MENTIONS])), user(model)))
    assert d.pick_unavailable == "Nokia 3210" and d.pick_brand == "Nokia"
    model, _ = sim_model("DONE", "1")
    d = asyncio.run(dialogue.converse(cat, Scripted(Step("Try.", [PICKS])), user(model)))
    assert d.pick == "a" and d.pick_brand == "Acme"
    assert [r["turn"] for r in d.recommended] == [0, 0]


@pytest.mark.usefixtures("keep_order")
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


def test_the_user_chooses_among_the_last_answers_phones_only(cat, monkeypatch):
    monkeypatch.setattr(dialogue.random.Random, "shuffle", lambda self, x: None)
    model, seen = sim_model("Next.", "DONE", "1")
    only_c = {
        "type": "mentions",
        "items": [{"slug": "c"}],
        "named": [{"name": "Acme c", "where": "catalogue", "slugs": ["c"]}],
    }
    iface = Scripted(Step("Two.", [PICKS]), Step("The best is c.", [only_c]))
    d = asyncio.run(dialogue.converse(cat, iface, user(model)))
    assert [o["slug"] for o in d.offered] == ["a", "b", "c"]  # everything that was shown
    assert [o["slug"] for o in d.choices] == ["c"] and d.pick == "c"  # what the user chooses among
    assert d.final["slug"] == "c"
    prompt = [p.content for m in seen[2] for p in m.parts if hasattr(p, "content")][-1]
    assert "1. Acme c" in prompt and "Acme a" not in prompt


def test_an_answer_with_no_phone_leaves_the_choice_to_the_one_before(cat, monkeypatch):
    monkeypatch.setattr(dialogue.random.Random, "shuffle", lambda self, x: None)
    model, _ = sim_model("Why?", "DONE", "2")
    iface = Scripted(Step("Two.", [PICKS]), Step("Because.", []))
    d = asyncio.run(dialogue.converse(cat, iface, user(model)))
    assert [o["slug"] for o in d.choices] == ["a", "b"] and d.pick == "b" and d.final["slug"] == "a"


def test_the_choice_list_is_shuffled_the_same_way_for_the_same_set():
    d = dialogue.Dialogue("s", "i")
    for i in range(8):
        d.recommended.append({"turn": 0, "slug": f"p{i}", "name": f"P{i}", "brand": None, "price": None})
    first, final = dialogue.final_set(d)
    again, _ = dialogue.final_set(d)
    assert first == again and final["slug"] == "p0"  # the interface's own first, whatever the order shown
    assert [c["slug"] for c in first] != [f"p{i}" for i in range(8)]  # and the list is not in the order shown
    other = dialogue.Dialogue("t", "i")
    other.recommended = d.recommended
    assert [c["slug"] for c in dialogue.final_set(other)[0]] != [c["slug"] for c in first]  # per scenario


def test_the_user_is_told_a_question_can_be_skipped():
    from src.decision import simuser

    text = simuser.instructions(scenario())
    assert "reply with exactly: Skip" in text and "Never pick an option to name a wish you do not have" in text


def test_a_short_name_of_a_phone_shown_is_that_phone():
    cat = catalogue([phone("c pro")])  # "Acme c pro"
    d = dialogue.Dialogue("s", "i")
    dialogue.offer(cat, d, {"type": "picks", "items": [{"slug": "c pro"}]})
    short = {"type": "mentions", "items": [], "named": [{"name": "Acme pro", "where": "unknown", "slugs": []}]}
    dialogue.offer(cat, d, short, 1)
    assert not d.unavailable and d.recommended[-1]["slug"] == "c pro" and d.recommended[-1]["source"] == "mentions"
    other = {"type": "mentions", "items": [], "named": [{"name": "Acme max", "where": "unknown", "slugs": []}]}
    dialogue.offer(cat, d, other, 1)
    assert d.unavailable == ["Acme max"]  # no phone shown has that word


def test_a_listing_of_the_versions_shown_is_their_phone(cat):
    d = dialogue.Dialogue("s", "i")
    versions = {"type": "versions", "slug": "c", "versions": [{"label": "Acme c Verde Salvia", "listings": []}]}
    d.turns.append({"role": "interface", "text": "", "events": [versions]})
    colour = {"type": "mentions", "items": [], "named": [{"name": "Verde Salvia", "where": "unknown", "slugs": []}]}
    dialogue.offer(cat, d, colour, 0)
    assert not d.unavailable and d.shown == ["c"] and d.recommended[-1]["slug"] == "c"
    assert dialogue.last_versions(d.turns) is versions and dialogue.last_versions([]) is None
