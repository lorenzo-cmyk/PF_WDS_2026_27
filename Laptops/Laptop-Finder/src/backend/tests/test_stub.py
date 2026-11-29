"""The scripted demo assistant, flow by flow, on the made-up catalogue (no waiting, no network)."""

import copy
from types import SimpleNamespace

import pytest

from laptopfinder import stub
from laptopfinder.stub import Script, budget_words, note


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    async def instant(_seconds):
        return None

    monkeypatch.setattr(stub.asyncio, "sleep", instant)


async def play(catalogue, **req):
    return [e async for e in Script(catalogue, req).run()]


def kinds(events):
    return [e["type"] for e in events]


def said(events):
    return "".join(e["delta"] for e in events if e["type"] == "text")


def named_pair(catalogue):
    """Two laptops whose names the stub finds in a sentence, together (one name inside the other would hide it)."""
    s = Script(catalogue, {})
    found: list = []
    for ph in catalogue.laptops:
        if len(ph.rec["name"]) >= 6 and s.find_named(ph.rec["name"].lower())[:1] == [ph]:
            for other in found:
                both = s.find_named(f"{other.rec['name']} vs {ph.rec['name']}".lower())
                if {p.rec["slug"] for p in both[:3]} >= {other.rec["slug"], ph.rec["slug"]}:
                    return [other, ph]
            found.append(ph)
    raise AssertionError("no two findable laptops")


def test_budget_words():
    assert budget_words(None, None) == "at any price"
    assert budget_words(None, 300) == "up to €300"
    assert budget_words(200, None) == "from €200 up"
    assert budget_words(200, 300) == "between €200 and €300"


def test_note_falls_back_when_nothing_is_listed():
    bare = SimpleNamespace(facts={"screen": None, "weight": None, "battery": None, "ram": None})
    assert note(bare) == "Not listed"
    assert note(bare, "extra") == "extra"


@pytest.mark.parametrize("value", [True, float("nan"), "7", None])
def test_numbers_from_the_client_must_be_numbers(value):
    assert stub._num(value) is None  # pylint: disable=protected-access


def test_a_real_number_passes():
    assert stub._num(3) == 3.0  # pylint: disable=protected-access


async def test_help_me_choose_asks_the_budget_then_the_priorities_then_suggests(catalogue):
    ev = await play(catalogue, text="Help me choose")
    assert kinds(ev)[0] == "typing" and ev[-2]["id"] == "budget" and ev[-1]["suggestions"] == []
    ev = await play(
        catalogue,
        answer={"questionId": "budget", "value": [200, 3000], "context": {"flow": "help"}},
    )
    q = next(e for e in ev if e["type"] == "question")
    assert q["id"] == "priorities" and q["multiple"] and q["context"]["price"] == [200, 3000]
    ev = await play(
        catalogue,
        answer={"questionId": "priorities", "value": ["battery", "ram"], "context": q["context"]},
    )
    assert ev[-1]["type"] == "done"
    for part in ("70 Wh or more", "16 GB of RAM or more"):
        assert part in said(ev)
    for one, words in (("light", "1.4 kg or less"), ("gaming", "suit gaming"), ("oled", "OLED")):
        ev = await play(catalogue, answer={"questionId": "priorities", "value": [one], "context": q["context"]})
        assert words in said(ev)
    ev = await play(catalogue, answer={"questionId": "priorities", "value": ["light"], "context": q["context"]})
    assert len(next(e for e in ev if e["type"] == "picks")["items"]) <= 3


async def test_the_budget_ends_are_open_and_a_single_choice_works(catalogue):
    ev = await play(catalogue, answer={"questionId": "budget", "value": [0, 99999]})
    q = next(e for e in ev if e["type"] == "question")
    assert q["context"]["price"] == [None, None]
    ev = await play(
        catalogue,
        answer={"questionId": "priorities", "value": "oled", "context": {"price": [None, None]}},
    )
    assert "OLED" in said(ev) and "picks" in kinds(ev)


async def test_battery_flow(catalogue):
    ev = await play(catalogue, text="Best battery for my budget")
    assert ev[-2]["context"] == {"flow": "battery"}
    ev = await play(
        catalogue,
        answer={"questionId": "budget", "value": [0, 3000], "context": {"flow": "battery"}},
    )
    picks = next(e for e in ev if e["type"] == "picks")
    assert "biggest batteries" in said(ev) and len(picks["items"]) == 3
    assert picks["more"]["href"].startswith("/?") and "sort=battery" in picks["more"]["href"]


async def test_an_unknown_answer_is_politely_declined(catalogue):
    ev = await play(catalogue, answer={"questionId": "unknown", "value": 1})
    assert "scripted demo" in said(ev) and ev[-1]["suggestions"] == ["Help me choose"]


async def test_no_match_says_so(catalogue):
    ev = await play(catalogue, text="laptops under 1")
    assert "No laptop in the catalogue" in said(ev)
    assert ev[-1]["suggestions"] == ["Help me choose", "Best battery for my budget"]


async def test_free_requests_combine(catalogue):
    ev = await play(catalogue, text="a small, light gaming laptop with a good battery under €3,000")
    assert ev[-1]["type"] == "done"
    for part in (
        "under €3,000",
        "biggest battery first",
        '14" or smaller',
        "1.4 kg or less",
        "suit gaming",
    ):
        assert part in said(ev) or "No laptop" in said(ev)
    assert "Notebookcheck pages only" in said(ev) or "No laptop" in said(ev)


async def test_lists_are_capped_at_three(catalogue):
    ev = await play(catalogue, text="laptops under 5000")
    picks = next(e for e in ev if e["type"] == "picks")
    assert len(picks["items"]) == 3 and "Here are the first three" in said(ev)
    assert ev[-1]["suggestions"][0] == "Compare the first two"
    ev = await play(catalogue, text="gaming")
    assert "laptops fit" in said(ev)


async def test_one_laptop_fits(catalogue):
    ev = await play(catalogue, text="laptops under 300")
    assert "One laptop fits" in said(ev) and "Here are the first three" not in said(ev)
    assert [e["type"] for e in ev].count("picks") == 1 and "more" not in next(e for e in ev if e["type"] == "picks")
    assert ev[-1]["suggestions"] == ["Show cheaper ones", "Best battery for my budget"]


async def test_cheaper_uses_the_last_picks_or_sorts_by_price(catalogue):
    priced = catalogue.laptops[:2]
    ev = await play(catalogue, text="show cheaper ones", context={"lastPicks": [p.rec["slug"] for p in priced]})
    assert "under €" in said(ev) or "No laptop" in said(ev)
    ev = await play(catalogue, text="show cheaper ones")
    assert "cheapest first" in said(ev)
    ev = await play(catalogue, text="cheaper", context={"lastPicks": ["not-in-the-catalogue"]})
    assert "cheapest first" in said(ev)


async def test_a_request_it_does_not_understand(catalogue):
    ev = await play(catalogue, text="what is the meaning of life")
    assert "scripted demo" in said(ev) and "Under €800" in ev[-1]["suggestions"]


async def test_tell_me_about_a_laptop_by_name_and_from_the_page(catalogue):
    ph = named_pair(catalogue)[0]
    ev = await play(catalogue, text=f"Tell me about the {ph.rec['name']}")
    assert ph.rec["full_name"] in said(ev)
    picks = next(e for e in ev if e["type"] == "picks")
    assert picks["items"][0]["slug"] == ph.rec["slug"]
    ev = await play(catalogue, text="what about this one?", context={"slug": ph.rec["slug"]})
    assert ph.rec["full_name"] in said(ev)
    ev = await play(catalogue, text="tell me about zzzz", context={})
    assert "scripted demo" in said(ev)


async def test_describe_says_the_price_and_the_specs(catalogue):
    lp = next(p for p in catalogue.laptops if p.card["specs"].get("cpu") and p.card["specs"].get("screen"))
    ev = [e async for e in Script(catalogue, {}).describe(lp)]
    assert f"Its lowest price on idealo.it is {lp.card['price']}" in said(ev) and "the " in said(ev)
    assert "picks" in kinds(ev)


async def test_describe_handles_missing_values(catalogue):
    bare = copy.deepcopy(catalogue.laptops[0])
    bare.card["specs"] = {}
    bare.facts["weight"] = None
    assert "few values listed" in said([e async for e in Script(catalogue, {}).describe(bare)])
    one = copy.deepcopy(catalogue.laptops[0])
    one.card["specs"] = {"screen": {"value": '15.6"'}}
    one.facts["weight"] = None
    assert 'a 15.6" screen' in said([e async for e in Script(catalogue, {}).describe(one)])


async def test_compare_two_named_laptops(catalogue):
    a, b = named_pair(catalogue)  # pylint: disable=unbalanced-tuple-unpacking
    ev = await play(catalogue, text=f"compare {a.rec['name']} vs {b.rec['name']}")
    assert "compare" in kinds(ev) and "side by side" in said(ev)


async def test_compare_falls_back_to_the_last_picks_then_asks(catalogue):
    a, b = named_pair(catalogue)  # pylint: disable=unbalanced-tuple-unpacking
    ev = await play(
        catalogue,
        text="compare them",
        context={"lastPicks": [a.rec["slug"], b.rec["slug"], "nope"]},
    )
    assert "compare" in kinds(ev)
    ev = await play(catalogue, text="compare", context={"lastPicks": ["nope"]})
    assert "Which laptops?" in said(ev) and ev[-1]["type"] == "done"
