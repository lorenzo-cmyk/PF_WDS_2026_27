import asyncio
import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from src.decision import cli, llm_arms, names, report
from src.decision.dialogue import render, shown_slugs

from .conftest import acme_matcher, catalogue, phone

K = names.Known
DATASET = [
    K("Apple", "Apple iPhone 16", "iphone16", True),
    K("Samsung", "Samsung Galaxy A17 4G", "a17", False),
    K("Samsung", "Samsung Galaxy A17", "a17_5g", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro+ 5G (Global)", "rn14pp", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro 5G", "rn14p", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro 5G (India)", "rn14p_in", True),
    K("Xiaomi", "Xiaomi 15", "x15", True),
    K("OnePlus", "OnePlus 15", "op15", True),
    K("Cubot", "Cubot Note 50", "cubot_n50", False),
    K("Realme", "Realme Note 50", "realme_n50", False),
    K("Honor", "Honor Magic7 Lite", "magic7lite", True),
    K("Nokia", "Nokia 3210", "n3210", False),
    K("Fairphone", "Fairphone 5", "fp5", True),
]
PRICES = {
    "iphone16": 700.0,
    "a17": 150.0,
    "a17_5g": 180.0,
    "rn14pp": 300.0,
    "rn14p": 250.0,
    "rn14p_in": 240.0,
    "x15": 600.0,
    "op15": 650.0,
    "cubot_n50": 90.0,
    "realme_n50": 80.0,
    "magic7lite": 250.0,
    "fp5": 400.0,
}


@pytest.fixture
def matcher():
    return names.Matcher(DATASET, PRICES)


def test_words_and_generation():
    assert names.words("Redmi Note 14 Pro+ 5G (Global) 12 GB/256 GB") == ["redmi", "note", "14", "pro", "plus", "5g"]
    assert names.words("Pixel 9 8/256GB") == ["pixel", "9"]
    assert names.generation("Galaxy A16 5G") == "5g" and names.generation("Galaxy A16") is None


def test_brand_decides(matcher):
    assert matcher.match("Xiaomi 15").slugs == ["x15"]
    assert matcher.match("OnePlus 15").slugs == ["op15"]
    assert matcher.match("15").where == "unknown"  # a bare key of two brands is ambiguous
    assert matcher.match("Note 50").where == "unknown"
    assert matcher.match("Realme Note 50").slugs == ["realme_n50"]
    assert matcher.match("Magic7 Lite").slugs == ["magic7lite"]  # one brand owns the key
    assert matcher.match("Honor Magic 7 Lite").slugs == ["magic7lite"]
    assert matcher.match("Fairphone 5").slugs == ["fp5"]  # the brand is the whole name
    assert matcher.match("iPhone 16").slugs == ["iphone16"] and matcher.match("Apple iPhone 16 128GB").slugs


def test_version_by_the_5g_fact(matcher):
    assert matcher.match("Galaxy A17 5G").slugs == ["a17_5g"]  # its name has no '5G': the fact decides
    assert matcher.match("Samsung Galaxy A17 4G").slugs == ["a17"]
    assert matcher.match("Galaxy A17 LTE").slugs == ["a17"]
    assert matcher.match("Galaxy A17").slugs == ["a17_5g"]  # no generation said: the plain name
    assert matcher.match("Redmi Note 14 Pro+").slugs == ["rn14pp"]
    assert matcher.match("Xiaomi Redmi Note 14 Pro 5G").slugs == ["rn14p_in"]  # regional versions: the cheapest


def test_places(matcher):
    assert matcher.match("Nokia 3210 4G").where == "dataset"
    assert matcher.match("iPhone 13").where == "unknown" and not matcher.match("iPhone 13").slugs
    assert matcher.match("").where == "unknown"
    assert names.Matcher.version("Galaxy A17 5G", [DATASET[1]]) == [DATASET[1]]  # nothing better: keep what there is


def test_load_matcher_command_helper(tmp_path):
    (tmp_path / "parsed").mkdir()
    row = {"brand": "Apple", "name": "Apple iPhone 16", "slug": "iphone16", "network": {"technologies": ["5G"]}}
    (tmp_path / "parsed" / "datasheets.jsonl").write_text(json.dumps(row) + "\n")
    cat = catalogue([phone("iphone16", brand="Apple")])
    m = cli.load_matcher(cat, {"data_dir": str(tmp_path)})
    assert m.match("iPhone 16").slugs == ["iphone16"]


def test_load(tmp_path):
    (tmp_path / "parsed").mkdir()
    rows = [
        {
            "brand": k.brand,
            "name": k.name,
            "slug": k.slug,
            **({"network": {"technologies": ["LTE", "5G"]}} if k.has_5g else {}),
        }
        for k in DATASET
    ]
    (tmp_path / "parsed" / "datasheets.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n\n")
    m = names.load(tmp_path, {"iphone16": 700.0})
    assert m.match("iPhone 16").where == "catalogue" and m.match("Galaxy A17").where == "dataset"
    assert m.match("Galaxy A17 5G").where == "dataset"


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


def reader(matcher, out):
    return llm_arms.MentionReader(matcher, TestModel(custom_output_args=out))


def test_llm_interface(matcher):
    cat = catalogue([phone("iphone16", brand="Apple", price=690.0)])
    model, seen = scripted("Get the iPhone 16, about €700.", "Anything else?")
    iface = llm_arms.LLMInterface("bare", model, "m/x", cat, reader(matcher, MENTIONS))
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
    ctx = llm_arms.LLMInterface("context", scripted("Hm.")[0], "m/x", cat, reader(matcher, {"phones": []}))
    st = asyncio.run(ctx.step("Hi", None))
    assert st.events == [{"type": "mentions", "items": [], "named": []}] and ctx.name == "context:m/x"


def test_llm_interface_error(matcher):
    def boom(messages, info):
        raise RuntimeError("down")

    iface = llm_arms.LLMInterface("bare", FunctionModel(boom), "m", catalogue([]), reader(matcher, {"phones": []}))
    st = asyncio.run(iface.step("Hi", None))
    assert st.error and "down" in st.error and st.events[0]["type"] == "error"


def test_mention_reader_failures_and_empty(matcher):
    def boom(messages, info):
        raise RuntimeError("extractor down")

    r = llm_arms.MentionReader(matcher, FunctionModel(boom))
    ev = asyncio.run(r.read("Take the iPhone 16."))
    assert ev["items"] == [] and "extractor down" in ev["error"]
    assert asyncio.run(r.read("   ")) is None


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
    monkeypatch.setattr(cli, "load_matcher", lambda c, m: acme_matcher(c))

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
    # --resume: the finished dialogues are kept and skipped, a failed one runs again
    lines = out.read_text().splitlines()
    bad = {**json.loads(lines[1]), "end": "error"}
    out.write_text(lines[0] + "\n" + json.dumps(bad) + "\n")
    cli.main(
        ["converse", "-p", str(path), "-a", "bare:m,context:m", "-m", "sim", "--extractor", "ext", "-o", str(out)]
        + ["--resume"]
    )
    again = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(again) == 2 and all(r["end"] != "error" for r in again)
    assert "(1 run now)" in capsys.readouterr().out
