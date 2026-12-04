"""The regression suite's checks, on hand-made runs."""

from types import SimpleNamespace

import pytest

from phonefinder import format as fmt
from phonefinder.regression import checks as K
from phonefinder.regression.runner import _user_text
from phonefinder.agent import Conversation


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


def test_picks_min_counts_the_picked_phones():
    run = make_run([pick("a"), pick("b")])
    assert K.picks_min(run, 2, None)[0] and not K.picks_min(run, 3, None)[0]


def test_picks_where_runs_a_predicate_over_the_picks(store, catalogue):
    cheap = next(p for p in catalogue.phones if p.facts["price"] and p.facts["price"] < 100000)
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
    n = store.query("select count(*) from phones").rows[0][0]
    assert K.text_contains_sql(make_run(text=f"There are {n} phones"), "select count(*) from phones", store)[0]
    assert not K.text_contains_sql(make_run(text="There are none"), "select count(*) from phones", store)[0]
    assert K.text_contains_sql(make_run(text="x"), "select nope from nowhere", store) == (
        False,
        store.query("select nope from nowhere").error,
    )
    assert K.text_contains_sql(make_run(text="x"), "select 1 where false", store) == (False, "no rows")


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
    ok, detail = K.numbers_grounded(grounded_run("From €251.", {"rows": [[250.5]]}), None, None)
    assert ok, detail
    assert K._rounds_to(249.5, "250") and K._rounds_to(6.25, "6.3")  # pylint: disable=protected-access
    assert not K._rounds_to(250.4, "251")  # pylint: disable=protected-access


def test_text_states_price_follows_the_data(store):
    slug = "acme_one-101"
    sql = f"select min(price_eur) from skus where slug = '{slug}' and storage_gb = 512"
    want = fmt.eur(store.query(sql).rows[0][0]).removeprefix("€")
    assert K.text_states_price(make_run(text=f"It starts at €{want}."), sql, store)[0]
    assert K.text_states_price(make_run(text=f"It starts at {want.replace(',', '')} euros."), sql, store)[0]
    assert not K.text_states_price(make_run(text="It starts at €1."), sql, store)[0]
    none = f"select min(price_eur) from skus where slug = '{slug}' and storage_gb = 64"
    assert K.text_states_price(make_run(text="x"), none, store) == (False, "the query found no price")


def grounded_run(text, result):
    turn = {"user": "compare them", "text": text, "events": [], "tool_calls": [{"tool": "run_sql", "result": result}]}
    return SimpleNamespace(turns=[turn], catalogue_size=655)


@pytest.mark.parametrize(
    "text",
    [
        "The A has 5,000 mAh and the B 4,500 mAh: 500 mAh more.",  # a difference of two numbers it states
        "€399 against €299, €100 cheaper, about 25% less.",  # a percentage difference
        "The A has 5,000 mAh, about 11% more than the B's 4,500 mAh.",
        "It weighs about 199 g.",  # 199.4 rounded
        "Its battery is about 5,000 mAh.",  # 4,980 rounded, within 2%
        "One of 655 phones.",
    ],
)
def test_numbers_worked_out_from_what_was_read_are_grounded(text):
    result = {"rows": [[5000, 399], [4500, 299], [199.4, 4980]]}
    ok, detail = K.numbers_grounded(grounded_run(text, result), None, None)
    assert ok, detail


@pytest.mark.parametrize(
    "text",
    [
        "The A has 5,200 mAh.",  # not read anywhere
        "It is 500 mAh bigger.",  # the difference, but the answer states neither capacity
        "Its battery is about 4,000 mAh.",  # rounding 4,500 or 4,980 that far is not a rounding
        "It weighs 312 g.",
    ],
)
def test_numbers_not_read_nor_worked_out_are_not(text):
    result = {"rows": [[5000, 399], [4500, 299], [199.4, 4980]]}
    ok, detail = K.numbers_grounded(grounded_run(text, result), None, None)
    assert not ok and "ungrounded" in detail


def test_chart_matches_wants_the_query_rows_as_bars(store):
    sql = "select brand, count(*) from phones group by brand order by 2 desc, brand limit 3"
    rows = store.query(sql).rows
    bars = [{"label": b, "value": n, "display": str(n)} for b, n in reversed(rows)]  # any order
    chart = {"type": "chart", "title": "t", "bars": bars}
    assert K.chart_matches(make_run([chart]), sql, store)[0]
    wrong = {**chart, "bars": [{**bars[0], "value": bars[0]["value"] + 1}, *bars[1:]]}
    assert not K.chart_matches(make_run([wrong]), sql, store)[0]
    assert K.chart_matches(make_run([pick("a")]), sql, store) == (False, "no chart")
    assert not K.chart_matches(make_run([chart]), "select nope from nowhere", store)[0]


def test_versions_shown_wants_the_configurations_price(store):
    slug = "acme_one-101"
    sql = f"select min(price_eur) from skus where slug = '{slug}' and storage_gb = 512"
    ev = {"type": "versions", "slug": slug, "versions": [{"label": "512 GB · 8 GB RAM", "price": "€1,159"}]}
    assert K.versions_shown(make_run([ev]), {"slug": slug, "sql": sql}, store)[0]
    lowest = {**ev, "versions": [{"label": "256 GB · 8 GB RAM", "price": "€838"}]}
    assert not K.versions_shown(make_run([lowest]), {"slug": slug, "sql": sql}, store)[0]
    assert K.versions_shown(make_run([pick(slug)]), {"slug": slug, "sql": sql}, store) == (
        False,
        "no versions widget for " + slug,
    )
    assert not K.versions_shown(make_run([ev]), {"slug": slug, "sql": "select nope"}, store)[0]
    none = f"select min(price_eur) from skus where slug = '{slug}' and storage_gb = 64"
    assert K.versions_shown(make_run([ev]), {"slug": slug, "sql": none}, store) == (False, "the query found no price")


def test_called_with_wants_a_call_of_the_tool_with_those_arguments():
    run = make_run(turns=[{"events": [], "text": "", "tool_calls": [{"tool": "get_datasheet", "args": {"slug": "a"}}]}])
    assert K.called_with(run, {"tool": "get_datasheet", "slug": "a"}, None)[0]
    assert not K.called_with(run, {"tool": "get_datasheet", "slug": "b"}, None)[0]
    assert not K.called_with(run, {"tool": "compare", "slug": "a"}, None)[0]


def test_text_contains_sql_takes_several_queries_and_reads_numbers_as_the_app_writes_them(store):
    queries = ["select 5000", "select 185.5"]
    assert K.text_contains_sql(make_run(text="5,000 mAh and 186 g"), queries, store)[0]
    assert K.text_contains_sql(make_run(text="5000 mAh, 185.5 g"), queries, store)[0]
    assert K.text_contains_sql(make_run(text="5,000 mAh"), queries, store) == (False, "expected 185.5")
    assert not K.text_contains_sql(make_run(text="about 5,010 mAh and 186 g"), queries, store)[0]  # whole: exact
    assert K.text_contains_sql(make_run(text="x"), "select null", store) == (False, "no rows")
