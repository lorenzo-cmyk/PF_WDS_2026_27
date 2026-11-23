import asyncio
import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import cli, llm_arms, names, report
from src.decision.dialogue import render, shown_slugs

from .conftest import catalogue, phone

DATASET = [
    ("Apple", "Apple iPhone 16", "iphone16"),
    ("Samsung", "Samsung Galaxy A16", "a16"),
    ("Samsung", "Samsung Galaxy A16 5G", "a16_5g"),
    ("Xiaomi", "Xiaomi Redmi Note 14 Pro+ 5G (Global)", "rn14pp"),
    ("Honor", "Honor Magic7 Lite", "magic7lite"),
    ("Nokia", "Nokia 3210", "n3210"),
]


@pytest.fixture
def matcher():
    return names.Matcher(DATASET, {"iphone16", "a16", "a16_5g", "rn14pp", "magic7lite"})


def test_words_and_generation():
    assert names.words("Redmi Note 14 Pro+ 5G (Global) 12 GB/256 GB") == ["redmi", "note", "14", "pro", "plus", "5g"]
    assert names.words("Pixel 9 8/256GB") == ["pixel", "9"]
    assert names.generation("Galaxy A16 5G") == "5g" and names.generation("Galaxy A16") is None


def test_match(matcher):
    assert matcher.match("iPhone 16").slugs == ["iphone16"]
    assert matcher.match("Apple iPhone 16 128GB").where == "catalogue"
    assert matcher.match("Galaxy A16 5G").slugs == ["a16_5g"]
    assert matcher.match("Samsung Galaxy A16").slugs == ["a16", "a16_5g"]
    assert matcher.match("Galaxy A16 LTE").slugs == ["a16", "a16_5g"]  # no version has LTE: every one
    assert matcher.match("Redmi Note 14 Pro+").slugs == ["rn14pp"]
    assert matcher.match("Honor Magic 7 Lite").slugs == ["magic7lite"]
    assert matcher.match("Nokia 3210 4G").where == "dataset"
    assert matcher.match("iPhone 13").where == "unknown" and not matcher.match("iPhone 13").slugs
    assert matcher.key("Samsung") == "samsung"  # a brand alone stays a word


def test_load_matcher_command_helper(tmp_path):
    (tmp_path / "parsed").mkdir()
    (tmp_path / "parsed" / "datasheets.jsonl").write_text(
        json.dumps({"brand": "Apple", "name": "Apple iPhone 16", "slug": "iphone16"}) + "\n"
    )
    cat = catalogue([phone("iphone16", brand="Apple")])
    m = cli.load_matcher(cat, {"data_dir": str(tmp_path)})
    assert m.match("iPhone 16").slugs == ["iphone16"]


def test_load(tmp_path):
    (tmp_path / "parsed").mkdir()
    rows = [{"brand": b, "name": n, "slug": s} for b, n, s in DATASET]
    (tmp_path / "parsed" / "datasheets.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n\n")
    m = names.load(tmp_path, {"iphone16"})
    assert m.match("iPhone 16").where == "catalogue" and m.match("Galaxy A16").where == "dataset"


def test_catalogue_text():
    cat = catalogue([phone("a", price=199.5, nfc=True, battery=None)])
    t = llm_arms.catalogue_text(cat)
    assert "name | price_eur | screen_in" in t and "Acme a | 199.5 | 6.5 | 190 |  | 120" in t
    assert "| yes |" in t and "| no |" in t and llm_arms.TODAY in t
    assert llm_arms._cell(3) == "3"  # pylint: disable=protected-access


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


def test_llm_interface(matcher):
    cat = catalogue([phone("iphone16", brand="Apple", price=690.0)])
    model, seen = scripted("Get the iPhone 16, about €700.", "Anything else?")
    iface = llm_arms.LLMInterface("bare", model, "m/x", cat, matcher, TestModel(custom_output_args=MENTIONS))
    assert iface.name == "bare:m/x"
    st = asyncio.run(iface.step("Hi", None))
    assert st.text == "Get the iPhone 16, about €700." and st.error is None
    ev = st.events[0]
    assert ev["type"] == "mentions" and ev["items"] == [{"slug": "iphone16"}] and shown_slugs(ev) == ["iphone16"]
    assert [m["where"] for m in ev["named"]] == ["catalogue", "unknown", "catalogue"]
    assert "Italy" in seen[0].instructions and "catalogue below" not in seen[0].instructions
    assert render(cat, st) == st.text  # the simulated user sees only the text
    assert iface.extractor_usage.requests == 1 and st.usage["requests"] == 1
    asyncio.run(iface.step("Thanks", None))
    assert len(iface.history) == 4
    ctx = llm_arms.LLMInterface(
        "context", scripted("Hm.")[0], "m/x", cat, matcher, TestModel(custom_output_args={"phones": []})
    )
    st = asyncio.run(ctx.step("Hi", None))
    assert st.events == [] and ctx.name == "context:m/x"


def test_llm_interface_error(matcher):
    def boom(messages, info):
        raise RuntimeError("down")

    iface = llm_arms.LLMInterface("bare", FunctionModel(boom), "m", catalogue([]), matcher, TestModel())
    st = asyncio.run(iface.step("Hi", None))
    assert st.error and "down" in st.error and st.events[0]["type"] == "error"


def test_mention_rows():
    cat = catalogue([phone("a", price=100.0), phone("b", price=200.0)])
    named = [
        {"name": "A", "price_eur": 110.0, "where": "catalogue", "slugs": ["a"]},
        {"name": "B", "price_eur": None, "where": "catalogue", "slugs": ["b"]},
        {"name": "C", "price_eur": 50.0, "where": "unknown", "slugs": []},
        {"name": "D", "price_eur": 90.0, "where": "dataset", "slugs": []},
    ]
    recs = [
        {
            "arm": "bare:m",
            "turns": [
                {"role": "user"},
                {"role": "interface", "events": [{"type": "mentions", "items": [], "named": named}, {"type": "picks"}]},
            ],
        },
        {"arm": "assistant:m", "turns": [{"role": "interface", "events": [{"type": "picks"}]}]},
    ]
    rows = report.mention_rows(recs, cat)
    assert len(rows) == 1 and rows[0][:2] == ["bare:m", "4"]
    assert rows[0][2].startswith("50%") and rows[0][3].startswith("25%") and rows[0][4].startswith("25%")
    assert rows[0][5].startswith("75%") and rows[0][6] == "10% (n=1)"
    none = [
        {
            "arm": "bare:m",
            "turns": [
                {
                    "role": "interface",
                    "events": [
                        {
                            "type": "mentions",
                            "items": [],
                            "named": [{"name": "C", "price_eur": None, "where": "unknown", "slugs": []}],
                        }
                    ],
                }
            ],
        }
    ]
    assert report.mention_rows(none, cat)[0][6] == "-"


def test_arm_spec():
    assert cli.arm_spec("bare:openai/gpt-x") == ("bare", "openai/gpt-x")
    assert cli.arm_spec("context:a/b:batch") == ("context", "a/b:batch")
    assert cli.arm_spec("anthropic/claude-haiku-5.5") == ("assistant", "anthropic/claude-haiku-5.5")
    assert cli.arm_spec("bare:") == ("assistant", "bare:")


def test_converse_command_llm_arms(tmp_path, capsys, monkeypatch, big):
    from src.decision import profiles
    from src.decision.profiles import Profile

    cat = catalogue(big)
    monkeypatch.setattr(cli, "load_catalogue", lambda: (cat, {"phones": 30, "prices_snapshot": "x", "data_dir": "."}))
    monkeypatch.setattr(cli, "load_store", lambda c, m: pytest.fail("no store needed without the assistant"))
    monkeypatch.setattr(
        cli,
        "load_matcher",
        lambda c, m: names.Matcher([("Acme", f"Acme p{i:02d}", f"p{i:02d}") for i in range(30)], set(cat.by_slug)),
    )

    def make(name):
        if name == "sim":
            return scripted("DONE")[0]
        if name == "ext":
            return TestModel(custom_output_args={"phones": [{"name": "Acme p29", "price_eur": 400.0}]})
        return scripted("Try the Acme p29.")[0]

    monkeypatch.setattr(cli, "make_model", make)
    path = tmp_path / "p.jsonl"
    profiles.save([Profile(id="p0001", family="compensatory", vagueness="low", weights={"battery": 1.0})], path)
    out = tmp_path / "c.jsonl"
    cli.main(["converse", "-p", str(path), "-a", "bare:m,context:m", "-m", "sim", "--extractor", "ext", "-o", str(out)])
    recs = [json.loads(x) for x in out.read_text().splitlines()]
    assert {r["arm"] for r in recs} == {"bare:m", "context:m"}
    assert all(r["shown"] == ["p29"] and r["top1"] and r["extractor_usage"]["requests"] == 1 for r in recs)
    text = capsys.readouterr().out
    assert "phones named" in text and "| bare:m" in text
