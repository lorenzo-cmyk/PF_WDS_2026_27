import asyncio
import datetime as dt

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import llm_arms, names, report
from src.decision.dialogue import render, shown_slugs

from .conftest import catalogue, phone

K = names.Known


@pytest.fixture
def matcher():
    return names.Matcher([K("Apple", "Apple iPhone 16", "iphone16", True)], {"iphone16": 700.0})


def scripted(*replies):
    seen = []

    def fn(messages, info):
        seen.append(info)
        return ModelResponse(parts=[TextPart(replies[min(len(seen), len(replies)) - 1])])

    return FunctionModel(fn), seen


MENTIONS = {
    "phones": [
        {"name": "iPhone 16", "price_eur": 700.0},
        {"name": "iPhone 13", "price_eur": None},
        {"name": "Apple iPhone 16", "price_eur": 650.0},
    ]
}


def reader(matcher, out):
    return llm_arms.MentionReader(matcher, TestModel(custom_output_args=out))


TODAY = dt.date(2026, 11, 23)


def test_the_bare_llm_is_told_the_date(matcher):
    model, seen = scripted("Hello.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"phones": []}), dt.date(2027, 1, 2))
    asyncio.run(iface.step("Hi"))
    assert "Today is 2027-01-02." in seen[0].instructions


def test_the_bare_prompt_holds_phone_finders_shared_sections_word_for_word():
    from phonefinder.agent import SYSTEM_PROMPT

    # fails when Phone Finder's system prompt changes a section the bare prompt shares: copy it into prompts/bare.md
    assert llm_arms.drift(SYSTEM_PROMPT) == []
    changed = SYSTEM_PROMPT.replace("Unisoc chipsets", "MediaTek Helio chipsets")
    assert llm_arms.drift(changed) == ["- **Raw performance"]
    # two bullets the prompts share verbatim outside those sections are guarded too
    assert llm_arms.drift(SYSTEM_PROMPT.replace("Euros as €279", "Euros as 279 EUR")) == [
        "- Numbers with units and a space"
    ]
    assert llm_arms.drift(SYSTEM_PROMPT.replace("a few words; ask only", "a sentence; ask only")) == [
        "- When a question is ambiguous"
    ]
    assert llm_arms.drift("no such sections") == [s for s, _ in llm_arms.SHARED]
    assert llm_arms.section("a  b\n  c", "a", None) == "a b c"  # spacing and indentation do not count


def test_the_bare_prompt_has_no_tool_of_phone_finders():
    text = llm_arms.bare_instructions(TODAY)
    assert "{today}" not in text and "2026-11-23" in text and "announced 2023 to 2026" in text
    for tool in ("run_sql", "get_datasheet", "show_picks", "describe_schema", "suggest_followups"):
        assert tool not in text
    assert len(llm_arms.bare_version()) == 12


def test_bare_llm_interface(matcher):
    cat = catalogue([phone("iphone16", brand="Apple", price=690.0)])
    model, seen = scripted("Get the iPhone 16, about €700.", "Anything else?")
    iface = llm_arms.LLMInterface(model, "m/x", reader(matcher, MENTIONS), TODAY)
    assert iface.name == "bare:m/x"
    st = asyncio.run(iface.step("Hi"))
    assert st.text == "Get the iPhone 16, about €700." and st.error is None
    ev = st.events[0]
    assert ev["type"] == "mentions" and ev["items"] == [{"slug": "iphone16"}] and shown_slugs(ev) == ["iphone16"]
    assert [m["where"] for m in ev["named"]] == ["catalogue", "unknown", "catalogue"]
    assert "Italy" in seen[0].instructions  # no tools, no data: only the date and where the buyer is
    assert render(cat, st) == st.text  # the simulated user sees only the text
    assert iface.extractor_usage.requests == 1 and st.usage["requests"] == 1
    asyncio.run(iface.step("Thanks"))
    assert len(iface.history) == 4 and set(iface.messages()) == {"interface", "extractor"}


def test_the_bare_llm_has_the_assistants_limits(matcher, monkeypatch):
    from phonefinder import agent

    assert llm_arms.REPLY_MAX_TOKENS == agent.MAX_OUTPUT_TOKENS
    model, seen = scripted("Hello.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"phones": []}), TODAY)
    asyncio.run(iface.step("Hi"))
    assert seen[0].model_settings["max_tokens"] == agent.MAX_OUTPUT_TOKENS

    async def slow(messages, info):
        await asyncio.sleep(5)
        return ModelResponse(parts=[TextPart("Late.")])

    monkeypatch.setattr(agent, "TURN_TIMEOUT_S", 0.05)  # a turn over the app's limit is an error the user sees
    st = asyncio.run(llm_arms.LLMInterface(FunctionModel(slow), "m", reader(matcher, {"phones": []}), TODAY).step("Hi"))
    assert st.error == "TimeoutError()" and st.events[0]["type"] == "error"


def test_the_bare_llm_is_sent_the_history_the_assistant_keeps(matcher):
    from phonefinder import agent

    model, seen = scripted("Fine.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"phones": []}), TODAY)
    for i in range(agent.MAX_KEPT_TURNS + 3):
        asyncio.run(iface.step(f"turn {i}"))
    assert len(iface.history) == 2 * agent.MAX_KEPT_TURNS  # the oldest turns are not resent...
    assert len(iface.log) == 2 * (agent.MAX_KEPT_TURNS + 3)  # ...and the record keeps them all
    assert len(iface.messages()["interface"]) == len(iface.log)


def test_bare_llm_error(matcher):
    def boom(messages, info):
        raise RuntimeError("down")

    iface = llm_arms.LLMInterface(FunctionModel(boom), "m", reader(matcher, {"phones": []}), TODAY)
    st = asyncio.run(iface.step("Hi"))
    assert st.error and "down" in st.error and st.events[0]["type"] == "error"


def test_mention_reader_failures_and_empty(matcher):
    def boom(messages, info):
        raise RuntimeError("extractor down")

    r = llm_arms.MentionReader(matcher, FunctionModel(boom))
    ev = asyncio.run(r.read("Take the iPhone 16."))
    assert ev["items"] == [] and "extractor down" in ev["error"]
    assert asyncio.run(r.read("   ")) is None


def test_mention_rows():
    named = [
        {"name": "A", "where": "catalogue", "slugs": ["a"]},
        {"name": "B", "where": "catalogue", "slugs": ["b"]},
        {"name": "C", "where": "unknown", "slugs": []},
        {"name": "D", "where": "dataset", "slugs": []},
    ]
    recs = [
        {"arm": "bare:m", "turns": [{"role": "interface", "events": [{"type": "mentions", "named": named}]}]},
        {"arm": "assistant:m", "turns": [{"role": "interface", "events": [{"type": "picks"}]}]},
    ]
    rows = report.mention_rows(recs)
    assert len(rows) == 1 and rows[0][:2] == ["bare:m", "4"]
    assert rows[0][2].startswith("50%") and rows[0][3].startswith("25%") and rows[0][4].startswith("25%")


def test_the_bare_llm_samples_like_the_assistant(matcher):
    from phonefinder.agent import TEMPERATURE

    iface = llm_arms.LLMInterface(TestModel(), "m", reader(matcher, {"phones": []}), TODAY)
    assert iface.agent.model_settings == {"temperature": TEMPERATURE}
    assert llm_arms.LLMInterface("test", "m", reader(matcher, {"phones": []}), TODAY).agent.model_settings is None
