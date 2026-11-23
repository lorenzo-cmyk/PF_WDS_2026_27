import pytest

from src.decision.attributes import Scorer
from src.decision.oracle import Oracle, band
from src.decision.profiles import Profile

from .conftest import phone


def oracle(items, **kw):
    p = Profile(id="t", vagueness="low", **{"family": "compensatory", **kw})
    return Oracle(p, items, Scorer(items))


def test_band():
    assert band(0.0) == 0 and band(0.15) == 1 and band(0.999) == 9 and band(1.0) == 9


def test_compensatory_ranking_and_feasible(small):
    o = oracle(small, weights={"battery": 0.5, "price": 0.5}, switches=["5g"])
    assert {it.rec["slug"] for it in o.feasible} == {"a", "b", "d"}
    assert o.best == "b"  # battery 0.375, price 0.7 -> 0.5375, the best trade-off
    assert o.rank("b") == 1 and o.rank("c") is None
    assert o.optimal == {"b", "d"}  # d: battery 0.75, price 0.3 -> 0.525, within EPSILON


def test_ties_share_a_rank():
    items = [phone("x", battery=5000), phone("y", battery=5000), phone("z", battery=4000)]
    o = oracle(items, weights={"battery": 1.0})
    assert o.rank("x") == o.rank("y") == 1 and o.rank("z") == 3
    assert [it.rec["slug"] for it in o.ranking] == ["x", "y", "z"]
    assert o.optimal == {"x", "y"}


def test_lexicographic_bands_then_next_attribute():
    items = [phone(f"q{i}", battery=4000 + i, weight=100.0 if i == 18 else 150.0 + i) for i in range(20)]
    o = oracle(items, family="lexicographic", weights={"battery": 0.6, "weight": 0.4})
    # q18 and q19 share the top battery band; q18 is the lightest phone, q19 the heaviest
    assert o.best == "q18"
    assert o.optimal == {"q18"}
    assert o.rank("q19") == 2


def test_satisficing_most_thresholds_then_cheapest(small):
    o = oracle(small, family="satisficing", weights={"battery": 1.0}, thresholds={"battery": 0.6})
    assert o.dims() == ["battery", "price"]
    # c and d pass the battery threshold; c is cheaper
    assert o.best == "c"
    assert o.met("c") == 1 and o.met("a") == 0
    assert o.optimal == {"c"}


def test_satisficing_price_slack():
    items = [phone("x", price=100.0, battery=6000), phone("y", price=104.0, battery=6000), phone("z", battery=1000)]
    o = oracle(items, family="satisficing", weights={"battery": 1.0}, thresholds={"battery": 0.5})
    assert o.optimal == {"x", "y"}


def test_satisficing_without_prices():
    items = [phone("x", price=None, battery=6000), phone("y", price=None, battery=6000)]
    o = oracle(items, family="satisficing", weights={"battery": 1.0}, thresholds={"battery": 0.5})
    assert o.optimal == {o.best}


def test_choose_prefers_the_best_valid_phone(small):
    o = oracle(small, weights={"battery": 0.5, "price": 0.5}, switches=["5g"])
    assert o.choose(["d", "a", "c"]) == "a" if o.rank("a") < o.rank("d") else "d"
    assert o.choose(["c", "e"]) == "c"  # nothing valid: as few broken constraints, then the higher score
    two = oracle(small, weights={"battery": 1.0}, switches=["5g", "nfc"])
    assert two.choose(["e", "a", "c"]) == "c"  # a breaks nfc, c breaks 5g, e both: c has more battery than a
    assert o.choose(["nope"]) is None
    assert o.choose([]) is None


def test_judge(small):
    o = oracle(small, weights={"battery": 0.5, "price": 0.5}, switches=["5g"])
    best = o.judge("b")
    assert best.top1 and best.optimal and best.rank == 1 and best.regret_rank == 0
    assert best.dominated is False and best.utility_regret == 0 and not best.violations
    worst = o.judge(o.ranking[-1].rec["slug"])
    assert worst.regret_rank == 1.0 and worst.utility_regret > 0
    bad = o.judge("c")
    assert bad.violations == ["5g"] and bad.rank is None and bad.dominated is None and bad.regret_rank == 1.0
    assert o.judge(None).violations == ["no_choice"]
    assert o.judge("zzz").violations == ["unknown_phone"]


def test_dominated():
    items = [phone("x", battery=6000, price=100.0), phone("y", battery=5000, price=200.0), phone("z", battery=7000)]
    o = oracle(items, weights={"battery": 0.5, "price": 0.5})
    assert o.dominated("y") and not o.dominated("x") and not o.dominated("z")


def test_single_feasible_phone_and_flat_utility():
    items = [phone("x"), phone("y", nfc=True)]
    o = oracle(items, weights={"battery": 1.0}, switches=["nfc"])
    out = o.judge("y")
    assert out.regret_rank == 0.0 and out.utility_regret == 0.0


def test_lexicographic_has_no_utility_regret(small):
    o = oracle(small, family="lexicographic", weights={"battery": 1.0})
    assert o.judge(o.best).utility_regret is None


def test_no_feasible_phone(small):
    o = oracle(small, weights={"battery": 1.0}, budget=10)
    assert o.best is None and o.optimal == set()
    assert o.judge("a").violations == ["budget"]
    assert pytest.approx(o.judge("a").regret_rank) == 1.0
