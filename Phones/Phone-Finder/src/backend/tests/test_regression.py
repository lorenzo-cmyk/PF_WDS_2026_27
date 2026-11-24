import asyncio

from pydantic_ai.messages import TextPart, ToolCallPart

from phonefinder.agent import Assistant
from phonefinder.regression import load_scenarios, run_matrix, run_scenario, summarize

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
        "battery-budget",
    )
    failed = {r["check"] for r in run.results if not r["ok"]}
    assert "picks_where" in failed and "used_tool" in failed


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


def test_scenarios_name_phones_that_exist(catalogue):
    """The scenarios are tied to the dataset: after a new parse this says which one to update."""
    import re

    full = {f"{p.rec['brand']} {p.rec['name']}".lower() for p in catalogue.phones} | {
        p.rec["name"].lower() for p in catalogue.phones
    }
    for sc in load_scenarios():
        slug = sc.context.get("slug")
        assert slug is None or slug in catalogue.by_slug, (sc.id, slug)
        for turn in sc.turns:
            for name in re.findall(
                r"(?:the|Compare the) ((?:[A-Z][\w+]*) [A-Za-z0-9 +]+?)(?: and the | cost|\?|$| have)",
                turn.get("say", ""),
            ):
                if " and the " in turn["say"] or name.split()[0] in {"Sharp", "Apple", "Google", "Samsung"}:
                    assert name.lower() in full, (sc.id, name)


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
