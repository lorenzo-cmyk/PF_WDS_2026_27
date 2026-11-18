"""The assistant's loop and guards, with a scripted model instead of a real one."""
import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart, RetryPromptPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from phonefinder.agent import Assistant, Conversation, answer_text


def model_from(next_parts):
    """A FunctionModel (streaming, as the assistant uses it) from `next_parts(messages) -> [parts]`."""
    def fn(messages, info):
        return ModelResponse(parts=next_parts(messages))

    async def stream(messages, info):
        delta = {}
        for part in next_parts(messages):
            if isinstance(part, TextPart):
                if part.content:
                    yield part.content
            else:
                delta[len(delta) + 1] = DeltaToolCall(name=part.tool_name, json_args=json.dumps(part.args), tool_call_id=f"c{len(delta)}")
        if delta:
            yield delta

    return FunctionModel(fn, stream_function=stream)


def scripted(steps):
    """A model that plays `steps`: a list of lists of parts, one list per model request."""
    state = {"i": 0}

    def next_parts(messages):
        parts = steps[min(state["i"], len(steps) - 1)]
        state["i"] += 1
        return parts

    return model_from(next_parts)


def first_slugs(store, n=3):
    return [r[0] for r in store.query(f"select slug from phones where price_eur is not null order by battery_mah desc nulls last limit {n}").rows]


def test_picks_text_and_followups(store):
    slugs = first_slugs(store)
    m = scripted([
        [ToolCallPart("run_sql", {"sql": "select count(*) from phones"})],
        [TextPart("Here are three."), ToolCallPart("show_picks", {"items": [{"slug": s, "note": "n"} for s in slugs]}),
         ToolCallPart("suggest_followups", {"suggestions": ["Show cheaper ones"]})],
        [TextPart("Done.")],
    ])
    r = Assistant(store, m).run_sync(Conversation(), "battery")
    kinds = [e["type"] for e in r.events]
    assert kinds[0] == "typing" and kinds[-1] == "done"
    assert "picks" in kinds and "text" in kinds
    assert r.events[-1]["suggestions"] == ["Show cheaper ones"]
    assert [t["tool"] for t in r.tool_calls][:2] == ["run_sql", "show_picks"]
    assert r.usage["requests"] == 3 and not r.error


def test_unknown_slug_is_sent_back_to_the_model(store):
    good = first_slugs(store, 1)[0]
    m = scripted([
        [ToolCallPart("show_picks", {"items": [{"slug": "no_such_phone-1", "note": "x"}]})],
        [ToolCallPart("show_picks", {"items": [{"slug": good, "note": "ok"}]})],
        [TextPart("Done.")],
    ])
    r = Assistant(store, m).run_sync(Conversation(), "x")
    picks = [e for e in r.events if e["type"] == "picks"]
    assert len(picks) == 1 and picks[0]["items"][0]["slug"] == good


def test_picks_limits(store):
    four = first_slugs(store, 4)
    m = scripted([[ToolCallPart("show_picks", {"items": [{"slug": s, "note": "x"} for s in four]})], [TextPart("ok")]])
    r = Assistant(store, m).run_sync(Conversation(), "x")
    assert not [e for e in r.events if e["type"] == "picks"]


def test_compare_table_values_come_from_the_catalogue(store, catalogue):
    a, b = first_slugs(store, 2)
    m = scripted([[ToolCallPart("compare", {"slugs": [a, b]})], [TextPart("ok")]])
    r = Assistant(store, m).run_sync(Conversation(), "x")
    ev = next(e for e in r.events if e["type"] == "compare")
    assert [p["slug"] for p in ev["phones"]] == [a, b]
    price = next(row for row in ev["rows"] if row["label"] == "Price")
    assert price["values"][0] == catalogue.by_slug[a].card.get("price")


def test_question_ends_the_turn_and_answer_becomes_text(store):
    m = scripted([
        [TextPart("First, your budget."), ToolCallPart("ask_range", {"question": "What's your budget?", "field": "price", "low": 200, "high": 500})],
    ])
    a = Assistant(store, m)
    conv = Conversation()
    r = a.run_sync(conv, "help me choose")
    texts = "".join(e["delta"] for e in r.events if e["type"] == "text")
    assert texts == "First, your budget."
    assert [e["type"] for e in r.events if e["type"] in ("question", "picks")] == ["question"]
    assert r.usage["requests"] == 1  # asking ends the turn
    assert r.events[-1] == {"type": "done", "suggestions": []}
    assert conv.pending_question["range"]["field"] == "price"
    assert answer_text({"questionId": "x", "value": [200, 500]}, conv.pending_question) == "Between €200 and €500"


def test_choice_answer_text():
    q = {"kind": "choice", "options": [{"value": "battery", "label": "Long battery"}, {"value": "5g", "label": "5G"}]}
    assert answer_text({"value": ["battery", "5g"]}, q) == "Long battery, 5G"


def test_meter_and_combos_and_table(store, catalogue):
    with_combos = next(iter(catalogue.combos))
    priced = first_slugs(store, 2)
    m = scripted([[
        ToolCallPart("show_meter", {"slug": priced[0], "field": "price"}),
        ToolCallPart("show_combos", {"slug": with_combos}),
        ToolCallPart("show_table", {"slugs": priced, "sort": "price", "dir": "asc"}),
    ], [TextPart("ok")]])
    r = Assistant(store, m).run_sync(Conversation(), "x")
    kinds = [e["type"] for e in r.events]
    assert {"meter", "combos", "table"} <= set(kinds)
    t = next(e for e in r.events if e["type"] == "table")
    prices = [catalogue.by_slug[i["slug"]].facts["price"] for i in t["items"]]
    assert prices == sorted(prices)


def test_sql_tool_is_read_only(store):
    m = scripted([[ToolCallPart("run_sql", {"sql": "drop table phones"})], [TextPart("ok")]])
    r = Assistant(store, m).run_sync(Conversation(), "x")
    assert "Read-only" in str(r.tool_calls[0]["result"])
    assert store.query("select count(*) from phones").rows[0][0] > 0


def test_history_is_kept_and_round_trips(store):
    seen = []

    def parts(messages):
        seen.append(len(messages))
        return [TextPart("hello")]

    a = Assistant(store, model_from(parts))
    conv = Conversation()
    a.run_sync(conv, "one")
    conv2 = Conversation.load(conv.dump())
    a.run_sync(conv2, "two")
    assert seen[1] > seen[0]


def test_failure_becomes_an_error_event(store):
    def boom(messages):
        raise RuntimeError("provider down")

    r = Assistant(store, model_from(boom)).run_sync(Conversation(), "x")
    assert r.events[-1]["type"] == "error" and r.error
