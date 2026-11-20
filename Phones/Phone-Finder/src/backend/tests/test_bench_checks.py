"""The benchmark's checks, on hand-made runs."""

from types import SimpleNamespace

import pytest

from phonefinder.bench import checks as K
from phonefinder.bench.runner import _user_text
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
