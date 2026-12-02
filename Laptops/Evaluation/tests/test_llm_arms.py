import asyncio
import datetime as dt

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import llm_arms, names, report
from src.decision.dialogue import render, shown_slugs

from .conftest import catalogue, laptop

K = names.Known


@pytest.fixture
def matcher():
    return names.Matcher([K("Apple", "Apple MacBook Air 13 M4", "air13")], {"air13": 1100.0})


def scripted(*replies):
    seen = []

    def fn(messages, info):
        seen.append(info)
        return ModelResponse(parts=[TextPart(replies[min(len(seen), len(replies)) - 1])])

    return FunctionModel(fn), seen


MENTIONS = {
    "laptops": [
        {"name": "MacBook Air 13 M4", "price_eur": 1100.0},
        {"name": "MacBook Air 99", "price_eur": None},
        {"name": "Apple MacBook Air 13 M4", "price_eur": 1050.0},
    ]
}


def reader(matcher, out):
    return llm_arms.MentionReader(matcher, TestModel(custom_output_args=out))


TODAY = dt.date(2026, 11, 23)


def test_the_bare_llm_is_told_the_date(matcher):
    model, seen = scripted("Hello.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"laptops": []}), dt.date(2027, 1, 2))
    asyncio.run(iface.step("Hi"))
    assert "Today is 2027-01-02." in seen[0].instructions


def test_the_bare_prompt_holds_laptop_finders_shared_bullets_word_for_word():
    from laptopfinder.agent import SYSTEM_PROMPT

    # fails when Laptop Finder's system prompt changes a bullet the bare prompt shares: copy it into prompts/bare.md
    assert llm_arms.drift(SYSTEM_PROMPT) == []
    assert llm_arms.drift(SYSTEM_PROMPT.replace("Euros as €899", "Euros as 899 EUR")) == [
        "- Numbers with units and a space"
    ]
    assert llm_arms.drift(SYSTEM_PROMPT.replace("a few words; ask only", "a sentence; ask only")) == [
        "- When a question is ambiguous"
    ]
    assert llm_arms.drift("no such sections") == [s for s, _ in llm_arms.SHARED]
    assert llm_arms.section("a  b\n  c", "a", None) == "a b c"  # spacing and indentation do not count


TOOLS = ("run_sql", "get_datasheet", "show_picks", "describe_schema", "suggest_followups", "ILIKE")


def test_the_bare_prompt_has_nothing_but_the_role_and_no_tool_of_laptop_finders():
    text = llm_arms.bare_instructions(TODAY)
    assert "{today}" not in text and "2026-11-23" in text and "Italy" in text
    for tool in TOOLS:
        assert tool not in text
    for knowledge in (
        "### Processor class",
        "### Graphics class",
        "Ryzen AI",
        "EliteBook",
    ):  # none of the curated knowledge
        assert knowledge not in text
    assert llm_arms.instructions("bare", TODAY) == text and len(llm_arms.bare_version()) == 12


def test_the_curated_prompt_is_the_bare_one_plus_laptop_finders_knowledge_read_from_laptop_finder():
    from laptopfinder import agent

    bare = llm_arms.instructions("bare", TODAY)
    text = llm_arms.instructions("bare-curated-knowledge", TODAY)
    assert text.startswith(bare.rstrip("\n")) and "{today}" not in text and "Today is 2026-11-23." in text
    for tool in TOOLS:
        assert tool not in text  # what the knowledge says of tools and columns is read in its place
    assert "`" not in text and "ILIKE" in agent.KNOWLEDGE_PROMPT
    assert "Rank laptops by their processor using these tiers." in text
    # everything else of Laptop Finder's knowledge is in it, word for word
    replaced = [old for old, _ in llm_arms.KNOWLEDGE_NO_TOOL]
    for line in agent.KNOWLEDGE_PROMPT.splitlines():
        if line.strip() and not any(old in line for old in replaced):
            assert line in text
    assert llm_arms.curated_version() != llm_arms.bare_version() and len(llm_arms.curated_version()) == 12


def test_the_curated_arm_refuses_a_knowledge_file_that_changed_under_it(monkeypatch):
    from laptopfinder import agent

    original = agent.KNOWLEDGE_PROMPT
    changed = original.replace("When filtering in `run_sql`", "Filter")
    monkeypatch.setattr(agent, "KNOWLEDGE_PROMPT", changed)
    with pytest.raises(RuntimeError, match="does not have exactly one"):
        llm_arms.curated_knowledge()
    # a new tool or column named in the knowledge is an error too, not a prompt that quietly names it
    monkeypatch.setattr(agent, "KNOWLEDGE_PROMPT", original + "\nUse `run_sql` for it.\n")
    with pytest.raises(RuntimeError, match="still names code"):
        llm_arms.curated_knowledge()


def test_the_system_prompt_is_its_two_parts_in_order():
    from laptopfinder import agent

    assert agent.SYSTEM_PROMPT == agent.ROLE_PROMPT + agent.KNOWLEDGE_PROMPT
    assert agent.KNOWLEDGE_PROMPT.startswith("## What to recommend")


def test_bare_llm_interface(matcher):
    cat = catalogue([laptop("air13", brand="Apple", price=690.0)])
    model, seen = scripted("Get the MacBook Air 13 M4, about €1,100.", "Anything else?")
    iface = llm_arms.LLMInterface(model, "m/x", reader(matcher, MENTIONS), TODAY)
    assert iface.name == "bare:m/x"
    st = asyncio.run(iface.step("Hi"))
    assert st.text == "Get the MacBook Air 13 M4, about €1,100." and st.error is None
    ev = st.events[0]
    assert ev["type"] == "mentions" and ev["items"] == [{"slug": "air13"}] and shown_slugs(ev) == ["air13"]
    assert [m["where"] for m in ev["named"]] == ["catalogue", "unknown", "catalogue"]
    assert "Italy" in seen[0].instructions  # no tools, no data: only the date and where the buyer is
    assert render(cat, st) == st.text  # the simulated user sees only the text
    assert iface.extractor_usage.requests == 1 and st.usage["requests"] == 1
    asyncio.run(iface.step("Thanks"))
    assert len(iface.history) == 4 and set(iface.messages()) == {"interface", "extractor"}


def test_the_bare_llm_has_the_assistants_limits(matcher, monkeypatch):
    from laptopfinder import agent

    assert llm_arms.REPLY_MAX_TOKENS == agent.MAX_OUTPUT_TOKENS
    model, seen = scripted("Hello.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"laptops": []}), TODAY)
    asyncio.run(iface.step("Hi"))
    assert seen[0].model_settings["max_tokens"] == agent.MAX_OUTPUT_TOKENS

    async def slow(messages, info):
        await asyncio.sleep(5)
        return ModelResponse(parts=[TextPart("Late.")])

    monkeypatch.setattr(agent, "TURN_TIMEOUT_S", 0.05)  # a turn over the app's limit is an error the user sees
    st = asyncio.run(
        llm_arms.LLMInterface(FunctionModel(slow), "m", reader(matcher, {"laptops": []}), TODAY).step("Hi")
    )
    assert st.error == "TimeoutError()" and st.events[0]["type"] == "error"


def test_the_bare_llm_is_sent_the_history_the_assistant_keeps(matcher):
    from laptopfinder import agent

    model, _ = scripted("Fine.")
    iface = llm_arms.LLMInterface(model, "m", reader(matcher, {"laptops": []}), TODAY)
    for i in range(agent.MAX_KEPT_TURNS + 3):
        asyncio.run(iface.step(f"turn {i}"))
    assert len(iface.history) == 2 * agent.MAX_KEPT_TURNS  # the oldest turns are not resent...
    assert len(iface.log) == 2 * (agent.MAX_KEPT_TURNS + 3)  # ...and the record keeps them all
    assert len(iface.messages()["interface"]) == len(iface.log)


def test_bare_llm_error(matcher):
    def boom(messages, info):
        raise RuntimeError("down")

    iface = llm_arms.LLMInterface(FunctionModel(boom), "m", reader(matcher, {"laptops": []}), TODAY)
    st = asyncio.run(iface.step("Hi"))
    assert st.error and "down" in st.error and st.events[0]["type"] == "error"


def test_mention_reader_failures_and_empty(matcher):
    def boom(messages, info):
        raise RuntimeError("extractor down")

    r = llm_arms.MentionReader(matcher, FunctionModel(boom))
    ev = asyncio.run(r.read("Take the MacBook Air 13 M4."))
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
    from laptopfinder.agent import TEMPERATURE

    iface = llm_arms.LLMInterface(TestModel(), "m", reader(matcher, {"laptops": []}), TODAY)
    assert iface.agent.model_settings == {"temperature": TEMPERATURE}
    assert llm_arms.LLMInterface("test", "m", reader(matcher, {"laptops": []}), TODAY).agent.model_settings is None


def test_the_reader_drops_what_is_no_laptop(matcher):
    out = {
        "laptops": [
            {"name": "MacBook Air 13 M4", "price_eur": 1100.0},
            {"name": "Lenovo", "price_eur": None},
            {"name": "16/512 GB in silver", "price_eur": 1300.0},
        ]
    }
    ev = asyncio.run(reader(matcher, out).read("Here is the laptop and its versions."))
    assert [n["name"] for n in ev["named"]] == ["MacBook Air 13 M4"]


def test_reader_asks_opencode_models_for_a_json_schema_not_a_forced_tool(monkeypatch):
    from laptopfinder import config, opencode
    from pydantic_ai import NativeOutput

    monkeypatch.setattr(opencode, "models_list", lambda base: {})
    monkeypatch.setattr(config, "OPENCODE_BASE_URL", "https://proxy.example/go")  # any endpoint: still OpenCode
    model = opencode.opencode_model("ds", api_key="k")
    assert llm_arms.mentions_output(TestModel()) is llm_arms.Mentions
    assert isinstance(llm_arms.mentions_output(model), NativeOutput)
