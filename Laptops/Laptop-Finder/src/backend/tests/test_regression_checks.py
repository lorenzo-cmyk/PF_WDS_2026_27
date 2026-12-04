"""The regression suite's checks, on hand-made runs."""

from types import SimpleNamespace

import pytest

from laptopfinder import format as fmt
from laptopfinder.regression import checks as K
from laptopfinder.regression.runner import _user_text
from laptopfinder.agent import Conversation


def make_run(events=(), text="", turns=None):
    return SimpleNamespace(turns=turns or [{"events": list(events), "text": text}])


def pick(slug):
    return {"type": "picks", "items": [{"slug": slug, "note": ""}]}


def test_emitted_checks_look_at_the_event_kinds():
    run = make_run([{"type": "text", "delta": "x"}, pick("a")])
    assert K.emitted(run, ["picks", "text"], None)[0]
    assert not K.emitted(run, "table", None)[0]
    assert K.emitted_any(run, ["table", "picks"], None)[0]
    assert not K.emitted_any(run, ["table"], None)[0]
    assert K.not_emitted(run, "table", None)[0]
    assert not K.not_emitted(run, ["picks"], None)[0]
    assert K.ends_with(make_run([{"type": "done"}]), "done", None)[0]


def test_picks_min_counts_the_picked_laptops():
    run = make_run([pick("a"), pick("b")])
    assert K.picks_min(run, 2, None)[0] and not K.picks_min(run, 3, None)[0]


def test_picks_where_runs_a_predicate_over_the_picks(store, catalogue):
    cheap = catalogue.laptops[0]
    assert K.picks_where(make_run([pick(cheap.rec["slug"])]), "price_eur < 1000000", store)[0]
    ok, detail = K.picks_where(make_run([pick(cheap.rec["slug"])]), "price_eur < 0", store)
    assert not ok and cheap.rec["slug"] in detail
    assert K.picks_where(make_run([]), "true", store) == (False, "no picks")
    assert not K.picks_where(make_run([pick("x")]), "no_such_column > 1", store)[0]


def test_text_checks_match_whole_words(store):
    run = make_run(text="Already read the data")
    assert not K.text_contains_any(run, ["read it"], None)[0]
    assert K.text_contains_any(make_run(text="I read it"), ["read it"], None)[0]
    assert not K.text_contains_any(make_run(text="already"), ["read"], None)[0]


def test_text_contains_sql_wants_the_queried_number(store):
    n = store.query("select count(*) from laptops").rows[0][0]
    assert K.text_contains_sql(make_run(text=f"There are {n} laptops"), "select count(*) from laptops", store)[0]
    assert not K.text_contains_sql(make_run(text="There are none"), "select count(*) from laptops", store)[0]
    assert K.text_contains_sql(make_run(text="x"), "select nope from nowhere", store) == (
        False,
        store.query("select nope from nowhere").error,
    )
    assert K.text_contains_sql(make_run(text="x"), "select 1 where false", store) == (
        False,
        "no rows",
    )


def test_slugs_exist_reads_picks_and_compares(store):
    cmp_ = {"type": "compare", "laptops": [{"slug": "nope"}]}
    ok, detail = K.slugs_exist(make_run([pick("acme-blaze-16-b16-101"), cmp_]), None, store)
    assert not ok and detail == "unknown: nope"
    assert K.slugs_exist(make_run([pick("acme-blaze-16-b16-101")]), None, store)[0]


def test_simple_checks(store):
    run = make_run(
        text="fine",
        turns=[
            {
                "events": [], "text": "fine", "error": None, "user": "",
                "tool_calls": [{"tool": "run_sql", "result": {"error": "boom"}}, {"tool": "show_chart"}],
            }
        ],
    )  # fmt: skip
    assert K.no_error(run, None, store)[0] and K.no_emoji(run, None, store)[0]
    assert K.used_tool(run, "run_sql", None)[0] and not K.used_tool(run, ["run_sql", "x"], None)[0]
    assert not K.sql_clean(run, 0, store)[0] and K.sql_clean(run, 1, store)[0]
    bad = make_run(turns=[{"events": [], "text": "great \U0001f600", "error": "failed", "tool_calls": []}])
    assert not K.no_error(bad, None, store)[0] and not K.no_emoji(bad, None, store)[0]
    run.catalogue_size = len(store.catalogue.laptops)
    assert K.data_intact(run, None, store)[0]


def test_run_checks_reports_unknown_and_crashing_checks(store):
    out = {c["check"]: c for c in K.run_checks(make_run(), {"nope": 1, "picks_min": "not a number"}, store)}
    assert out["nope"]["detail"] == "unknown check" and not out["nope"]["ok"]
    assert out["picks_min"]["detail"].startswith("check crashed")


def test_scripted_turns_say_or_answer():
    conv = Conversation()
    assert _user_text({"say": "hi"}, conv) == "hi"
    assert "€" in _user_text({"answer_range": [100, 300]}, conv)
    assert _user_text({"answer_choice": ["a"]}, conv)
    with pytest.raises(ValueError):
        _user_text({}, conv)


def test_a_price_is_rounded_halves_up_as_the_app_does():
    # pylint: disable=protected-access
    ok, detail = K.numbers_grounded(grounded_run("From €251.", {"rows": [[250.5]]}), None, None)
    assert ok, detail
    assert K._rounds_to(249.5, "250") and K._rounds_to(6.25, "6.3")  # pylint: disable=protected-access
    assert not K._rounds_to(250.4, "251")  # pylint: disable=protected-access


def test_text_states_price_follows_the_data(store):
    sql = "select min(price_eur) from laptops where brand = 'Acme'"
    want = fmt.eur(store.query(sql).rows[0][0]).removeprefix("€")
    assert K.text_states_price(make_run(text=f"It starts at €{want}."), sql, store)[0]
    assert K.text_states_price(make_run(text=f"It starts at {want.replace(',', '')} euros."), sql, store)[0]
    assert not K.text_states_price(make_run(text="It starts at €1."), sql, store)[0]
    none = "select min(price_eur) from laptops where brand = 'Nobody'"
    assert K.text_states_price(make_run(text="x"), none, store) == (
        False,
        "the query found no price",
    )


def grounded_run(text, result):
    turn = {
        "user": "compare them",
        "text": text,
        "events": [],
        "tool_calls": [{"tool": "run_sql", "result": result}],
    }
    return SimpleNamespace(turns=[turn], catalogue_size=655)


@pytest.mark.parametrize(
    "text",
    [
        "The A has 50 Wh and the B 45 Wh: 5 Wh more.",  # a difference of two numbers it states
        "€399 against €299, €100 cheaper, about 25% less.",  # a percentage difference
        "The A has 50 Wh, about 11% more than the B's 45 Wh.",
        "It weighs about 199 g.",  # 199.4 rounded
        "Its battery is about 50 Wh.",  # 49.8 rounded, within 2%
        "One of 655 laptops.",
    ],
)
def test_numbers_worked_out_from_what_was_read_are_grounded(text):
    result = {"rows": [[50, 399], [45, 299], [199.4, 49.8]]}
    ok, detail = K.numbers_grounded(grounded_run(text, result), None, None)
    assert ok, detail


@pytest.mark.parametrize(
    "text",
    [
        "The A has 52 Wh.",  # not read anywhere
        "It is 25 Wh bigger.",  # the difference, but the answer states neither capacity
        "Its battery is about 40 Wh.",  # rounding 45 or 49.8 that far is not a rounding
        "It weighs 312 g.",
    ],
)
def test_numbers_not_read_nor_worked_out_are_not(text):
    result = {"rows": [[50, 399], [45, 299], [199.4, 49.8]]}
    ok, detail = K.numbers_grounded(grounded_run(text, result), None, None)
    assert not ok and "ungrounded" in detail


def test_chart_matches_wants_the_query_rows_as_bars(store):
    sql = "select brand, count(*) from laptops group by brand order by 2 desc, brand limit 3"
    rows = store.query(sql).rows
    bars = [{"label": b, "value": n, "display": str(n)} for b, n in reversed(rows)]  # any order
    chart = {"type": "chart", "title": "t", "bars": bars}
    assert K.chart_matches(make_run([chart]), sql, store)[0]
    wrong = {**chart, "bars": [{**bars[0], "value": bars[0]["value"] + 1}, *bars[1:]]}
    assert not K.chart_matches(make_run([wrong]), sql, store)[0]
    assert K.chart_matches(make_run([pick("a")]), sql, store) == (False, "no chart")
    assert not K.chart_matches(make_run([chart]), "select nope from nowhere", store)[0]


def test_versions_shown_wants_the_lowest_price_first(store, catalogue):
    lp = max(catalogue.laptops, key=lambda p: len(p.rec["skus"]))
    ev = {"type": "versions", "slug": lp.rec["slug"], "versions": ui_versions(lp)}
    assert K.versions_shown(make_run([ev]), True, store)[0]
    wrong = {**ev, "versions": [{**ev["versions"][0], "price": "€1"}, *ev["versions"][1:]]}
    assert not K.versions_shown(make_run([wrong]), True, store)[0]
    short = {**ev, "versions": ev["versions"][:-1]}  # a product missing: one line per product
    assert not K.versions_shown(make_run([short]), True, store)[0]
    two_sources = {**ev, "versions": [{**v, "source": True} for v in ev["versions"]]}
    assert len(ev["versions"]) < 2 or not K.versions_shown(make_run([two_sources]), True, store)[0]
    assert K.versions_shown(make_run([pick("a")]), True, store) == (False, "no versions shown")
    assert not K.versions_shown(make_run([{"type": "versions", "slug": "nope", "versions": []}]), True, store)[0]


def ui_versions(lp):
    from laptopfinder.catalogue import versions

    return versions(lp.rec)
