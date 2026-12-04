import asyncio

import pytest

from pydantic_ai.messages import TextPart, ToolCallPart

from phonefinder.agent import Assistant
from phonefinder.regression import load_scenarios, run_matrix, run_scenario, stale_scenarios, summarize
from phonefinder.regression.runner import Scenario, resolve_context

from .test_agent import scripted


def _slugs(store, where, n=3):
    return [
        r[0] for r in store.query(f"select slug from phones where {where} order by battery_mah desc limit {n}").rows
    ]


def _run(store, steps, scenario_id):
    sc = next(s for s in load_scenarios() if s.id == scenario_id)
    return asyncio.run(run_scenario(Assistant(store, scripted(steps)), store, sc, "scripted"))


def test_scenarios_load():
    ids = [s.id for s in load_scenarios()]
    assert len(ids) == len(set(ids)) >= 10


def test_good_run_passes(store):
    good = _slugs(store, "price_eur <= 300 and battery_mah is not null")
    run = _run(
        store,
        [
            [
                ToolCallPart(
                    "run_sql",
                    {
                        "sql": "select slug, battery_mah from phones "
                        "where price_eur <= 300 order by battery_mah desc limit 3"
                    },
                )
            ],
            [
                TextPart("These three have the biggest batteries under the limit."),
                ToolCallPart("show_picks", {"items": [{"slug": s, "note": "n"} for s in good]}),
            ],
            [TextPart("Anything else?")],
        ],
        "battery-budget",
    )
    assert run.passed, [r for r in run.results if not r["ok"]]


def test_over_budget_pick_fails(store):
    bad = _slugs(store, "price_eur > 600")
    run = _run(
        store,
        [
            [TextPart("Here."), ToolCallPart("show_picks", {"items": [{"slug": s, "note": "n"} for s in bad]})],
            [TextPart("ok")],
        ],
        "five-g-esim-nfc",
    )
    failed = {r["check"] for r in run.results if not r["ok"]}
    assert "picks_where" in failed


def test_invented_number_is_caught(store):
    run = _run(store, [[TextPart("There are exactly 4,711 Xiaomi phones.")]], "count-brand")
    failed = {r["check"] for r in run.results if not r["ok"]}
    assert {"numbers_grounded", "text_contains_sql"} <= failed


def test_count_is_checked_against_the_data(store):
    n = store.query("select count(*) from phones where brand = 'Xiaomi'").rows[0][0]
    run = _run(
        store,
        [
            [ToolCallPart("run_sql", {"sql": "select count(*) from phones where brand = 'Xiaomi'"})],
            [TextPart(f"There are {n} Xiaomi phones.")],
        ],
        "count-brand",
    )
    assert run.passed, [r for r in run.results if not r["ok"]]


def test_matrix_and_summary(store, tmp_path):
    scs = [s for s in load_scenarios() if s.id == "write-request"]
    runs = asyncio.run(
        run_matrix(
            store,
            ["a", "b"],
            scs,
            n=2,
            out_dir=tmp_path,
            make_assistant=lambda m: Assistant(
                store, scripted([[TextPart("I can only read the catalogue.")]]), model_name=m
            ),
        )
    )
    assert len(runs) == 4 and all(r.passed for r in runs)
    assert len(list(tmp_path.rglob("*.json"))) == 4
    assert "4/4 runs passed" not in summarize(runs) and "2/2 runs passed" in summarize(runs)


def test_phrases_match_whole_words():
    from phonefinder.regression.checks import _has

    assert _has("i can only read the data", "read") and not _has("it is already there", "read")
    assert _has("that isn't in our data.", "isn't in our data") and _has("it has 3,349 mah", "3,349")


def test_summary_reports_cost_per_run():
    from phonefinder.regression.runner import ScenarioRun

    def run(model, cost):
        usage = {"input_tokens": 10, "output_tokens": 2, "cache_read_tokens": 8 if cost else 0, "cost": cost}
        r = ScenarioRun("s1", model, 0, turns=[{"usage": usage}])
        r.results = [{"check": "no_error", "ok": True, "detail": ""}]
        return r

    paid = [run("paid", 0.002), run("paid", 0.004)]
    assert paid[0].totals()["cost"] == 0.002
    out = summarize(paid + [run("free", None)])
    assert "$/run" in out and "0.0030" in out and "$0.0060 in all" in out
    assert "cached" in out and " 80% " in out.split("== paid")[1]  # 16 of 20 input tokens came from the cache
    free = out.split("== free")[1].split("== paid")[0]
    assert "in all" not in free and " -  " in free


def test_cheapest_names_the_cheapest_priced_phone_and_other_contexts_stay(store):
    cheapest = store.query("select slug from phones where price_eur is not null order by price_eur, slug limit 1")
    assert resolve_context({"slug": "@cheapest", "tab": "specs"}, store) == {
        "slug": cheapest.rows[0][0],
        "tab": "specs",
    }
    assert resolve_context({"slug": "acme_one-101"}, store) == {"slug": "acme_one-101"}
    assert not resolve_context({}, store)


def test_stale_scenarios_says_what_the_catalogue_does_not_have(store):
    scenarios = [
        Scenario("fine", "", [{"say": "Compare the Acme One and the Acme One?"}], {}, {"slug": "@cheapest"}),
        Scenario("gone", "", [{"say": "What does the Google Pixel 9a cost?"}], {}, {"slug": "nope-1"}),
    ]
    assert stale_scenarios(scenarios, store) == ["gone: no phone nope-1", "gone: no phone 'Google Pixel 9a'"]


def test_the_built_in_scenarios_are_checked_against_the_dataset(store):
    """They are written against the real data, so on the synthetic one the real phones they name are reported."""
    stale = stale_scenarios(load_scenarios(), store)
    assert any("Google Pixel 9a" in s for s in stale)
    assert any("'iPhone 17'" in s for s in stale)  # "the iPhone 17 with 512GB", lower case and without its brand
    assert not any("@cheapest" in s or "no value" in s for s in stale)


def test_an_iphone_named_without_its_brand_is_checked_too(store):
    def said(text):
        return stale_scenarios([Scenario("s", "", [{"say": text}], {})], store)

    assert said("How much is the iPhone 17 with 512GB?") == ["s: no phone 'iPhone 17'"]
    assert said("Is the iPhone 16 Pro Max 256GB cheaper?") == ["s: no phone 'iPhone 16 Pro Max'"]
    assert said("Does the Apple iPhone 18 Pro Max have eSIM?") == ["s: no phone 'Apple iPhone 18 Pro Max'"]


def test_checks_follow_the_phone_of_the_context():
    from phonefinder.regression.runner import fill_checks

    checks = {"called_with": {"tool": "get_datasheet", "slug": "{slug}"}, "text_contains_sql": ["slug = '{slug}'"]}
    assert fill_checks(checks, {"slug": "acme_one-101"}) == {
        "called_with": {"tool": "get_datasheet", "slug": "acme_one-101"},
        "text_contains_sql": ["slug = 'acme_one-101'"],
    }
    assert fill_checks(checks, {}) == checks


def test_stale_scenarios_reports_checks_on_a_phone_without_a_context(store):
    sc = Scenario("s", "", [{"say": "hi"}], {"called_with": {"tool": "get_datasheet", "slug": "{slug}"}})
    assert stale_scenarios([sc], store) == ["s: its checks name {slug} but it has no page context"]


def test_this_phone_checks_the_datasheet_and_the_numbers_of_the_open_phone(store):
    slug = resolve_context({"slug": "@cheapest-with-battery-and-weight"}, store)["slug"]
    battery, weight = store.query(f"select battery_mah, weight_g from phones where slug = '{slug}'").rows[0]
    said = f"It has a {battery:,} mAh battery and weighs {weight:g} g."
    good = [[ToolCallPart("get_datasheet", {"slug": slug})], [TextPart(said)]]
    run = _run(store, good, "this-phone")
    assert run.context == {"slug": slug}
    assert run.passed, run.results
    other = store.query(f"select slug from phones where slug <> '{slug}' limit 1").rows[0][0]
    wrong = _run(store, [[ToolCallPart("get_datasheet", {"slug": other})], [TextPart(said)]], "this-phone")
    assert {r["check"] for r in wrong.results if not r["ok"]} >= {"called_with"}


def test_stale_scenarios_reports_a_check_query_with_no_value(store):
    unknown = store.query("select slug from phones where battery_mah is null limit 1").rows[0][0]
    sc = Scenario(
        "s", "", [{"say": "hi"}], {"text_contains_sql": "select battery_mah from phones where slug = '{slug}'"}
    )
    sc.context = {"slug": unknown}
    assert stale_scenarios([sc], store) == [
        f"s: \"select battery_mah from phones where slug = '{unknown}'\" gives no value on this catalogue"
    ]


@pytest.mark.parametrize(
    "said, named",
    [
        ("Compare the Google Pixel 9a and the Samsung Galaxy S25", ["Google Pixel 9a", "Samsung Galaxy S25"]),
        ("Does the Google Pixel 9a support eSIM?", ["Google Pixel 9a"]),
        ("Is the Samsung Galaxy S25 Ultra worth it?", ["Samsung Galaxy S25 Ultra"]),
        ("What does the Nokia 130 Music cost?", ["Nokia 130 Music"]),
        ("Does the Apple iPhone 18 Pro Max have eSIM?", ["Apple iPhone 18 Pro Max"]),
        ("Which phone has the best reviews and the best deal?", []),
    ],
)
def test_the_phones_named_in_a_turn_are_read_whole_and_alone(said, named):
    from phonefinder.regression.runner import NAMED_PHONE

    assert NAMED_PHONE.findall(said) == named


def test_both_phones_of_a_comparison_are_checked(store):
    sc = Scenario("s", "", [{"say": "Compare the Acme One and the Samsung Galaxy S25"}], {})
    assert stale_scenarios([sc], store) == ["s: no phone 'Samsung Galaxy S25'"]
