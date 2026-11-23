import random

import pytest

from src.decision import arms, report
from src.decision.attributes import Scorer
from src.decision.oracle import Oracle
from src.decision.profiles import Profile

from .conftest import catalogue


def prof(**kw):
    return Profile(id="t", vagueness="low", **{"family": "compensatory", **kw})


def test_filters_query():
    q = arms.filters_query(
        prof(budget=400, switches=["nfc"], max_weight=200, max_screen=6.5, weights={"weight": 0.7, "battery": 0.3})
    )
    assert q.price == (None, 400) and q.weight == 200 and q.screen == (None, 6.5) and q.features == ["nfc"]
    assert (q.sort, q.dir) == ("weight", "asc")
    q = arms.filters_query(prof(weights={"battery": 1.0}))
    assert q.price == (None, None) and (q.sort, q.dir) == ("battery", "desc")


def test_filters_arm_pages_and_caps(big):
    cat = catalogue(big)
    p = prof(weights={"battery": 1.0})
    sh = arms.filters_arm(cat, p, 27)
    assert sh.arm == "filters@27" and sh.profile == "t"
    assert sh.shown[:3] == ["p29", "p28", "p27"] and len(sh.shown) == 27
    assert len(arms.filters_arm(cat, p, 100).shown) == 30  # every phone, then it stops
    budget = arms.filters_arm(cat, prof(budget=150, weights={"price": 1.0}), 10)
    assert budget.shown == ["p00", "p01", "p02", "p03", "p04", "p05"]


def test_random_arm(small):
    o = Oracle(prof(weights={"battery": 1.0}, switches=["5g"]), small, Scorer(small))
    sh = arms.random_arm(o, random.Random(0))
    assert sh.arm == "random" and len(sh.shown) == 1 and sh.shown[0] in {"a", "b", "d"}
    none = Oracle(prof(weights={"battery": 1.0}, budget=1), small, Scorer(small))
    assert not arms.random_arm(none, random.Random(0)).shown


def test_wilson_and_bootstrap():
    lo, hi = report.wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    assert report.wilson(0, 0) == (0.0, 0.0)
    assert report.bootstrap_mean([]) == (0.0, 0.0)
    lo, hi = report.bootstrap_mean([1.0, 2.0, 3.0, 4.0])
    assert 1.0 <= lo <= 2.5 <= hi <= 4.0
    assert report.bootstrap_mean([1.0, 2.0]) == report.bootstrap_mean([1.0, 2.0])


def rec(arm, family, **kw):
    base = {
        "top1": False,
        "optimal": False,
        "regret_rank": 0.5,
        "dominated": True,
        "violations": [],
        "utility_regret": None,
    }
    return {"arm": arm, "family": family, **base, **kw}


def test_summary_rows_order_and_values():
    records = [
        rec(
            "filters@10", "compensatory", top1=True, optimal=True, regret_rank=0.0, dominated=False, utility_regret=0.0
        ),
        rec("filters@3", "compensatory"),
        rec("random", "compensatory", dominated=None, violations=["no_choice"]),
        rec("assistant", "compensatory"),
    ]
    rows = report.summary_rows(records)
    assert [r[0] for r in rows] == ["random", "filters@3", "filters@10", "assistant"]
    assert rows[0][6] == "-" and rows[0][7].startswith("0%") and rows[0][8].startswith("100%")  # no phone apart
    assert rows[2][3].startswith("100%") and rows[2][10].startswith("0.00")
    assert rows[1][10] == "-" and rows[1][9] == "0"
    assert report.breaks({"violations": ["budget", "no_choice"]}) and not report.breaks({"violations": ["no_choice"]})
    assert report.dialogue_cost({"interface_usage": {"cost": 0.5}, "extractor_usage": {"cost": 0.25}}) == 0.75
    assert report.dialogue_cost({"interface_usage": {}}) is None
    assert report.share([], lambda r: True) == "-"
    assert report.mean([]) == "-"


def test_table_and_oracle_stats():
    t = report.table(["a", "bb"], [["x", "1"], ["yyy", "22"]])
    assert t.splitlines()[0] == "| a   | bb |" and t.splitlines()[1] == "|-----|----|"
    s = report.oracle_stats([10, 20, 30], [1, 1, 2], ["A", "A", "B"], ["A", "B", "B", "C"])
    assert "median 20" in s and "| A " in s and "66.7%" in s
    assert "median 5" in report.oracle_stats([5], [1], ["A"], ["A"])


def test_filters_user_does_not_type_implicit_constraints():
    from .conftest import phone

    items = [phone("brick", battery=9000, weight=400.0), phone("ok", battery=5000), phone("tiny", battery=1000)]
    p = prof(weights={"battery": 1.0})
    q = arms.filters_query(p)
    assert q.weight is None and q.screen == (None, None)
    sh = arms.filters_arm(catalogue(items), p, 2)
    assert sh.shown == ["brick", "ok"]
    o = Oracle(p, items, Scorer(items))
    assert o.choose(sh.shown) == "ok" and o.judge("brick").violations == ["brick"]
    only_brick = arms.filters_arm(catalogue(items), p, 1).shown
    assert o.judge(o.choose(only_brick)).violations == ["brick"]
