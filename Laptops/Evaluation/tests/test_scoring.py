import pytest

from src.decision.scenario import Oracle, Scenario, ScenarioError, Target
from src.decision.scoring import Scoring, ScoringError


def approx(x):
    return pytest.approx(x, abs=1e-3)


def oracle(items, score=None, **target):
    return Oracle(Target.from_dict(target), items, Scoring.from_list(score) if score else None)


def test_the_default_is_the_binary_right_or_wrong(small):
    o = oracle(small, filter={"features": ["dgpu"]})
    assert o.scoring.is_binary
    assert o.judge("a").score == 1.0 and o.judge("c").score == 0.0
    assert o.judge("a").terms == {"accepted": 1.0}
    assert o.judge(None).score == 0.0 and o.judge("nope").score == 0.0 and not o.judge(None).terms


def test_clauses_gives_credit_for_each_clause_met(small):
    o = oracle(small, ["clauses"], filter={"features": ["dgpu", "oled"], "price": [None, 250]})
    assert o.judge("b").score == 1.0  # all three
    assert o.judge("c").score == approx(1 / 3)  # too dear and no 5g: only its NFC counts
    assert o.judge("e").score == 0.0


def test_clauses_with_models_and_the_banned_brand(small):
    o = oracle(small, ["clauses"], models=["a"])
    assert o.judge("a").score == 1.0 and o.judge("b").score == 0.0
    o = oracle(small, ["clauses"], filter={"not_brand": ["Other"], "price": [None, 600]})
    assert o.judge("e").score == 0.5 and o.judge("a").score == 1.0


def test_near_softens_a_limit(small):
    o = oracle(small, [{"kind": "near", "key": "price", "tolerance": 1}], filter={"price": [None, 200]})
    assert o.judge("b").score == 1.0  # inside
    assert o.judge("c").score == 0.5  # 300 against 200: halfway to the tolerance of 200
    assert o.judge("d").score == 0.0
    strict = oracle(small, ["accepted", {"kind": "near", "key": "price"}], filter={"price": [None, 200]})
    assert strict.judge("c").score == 0.0 and strict.judge("a").score == 1.0


def test_near_reads_each_kind_of_clause(small):
    o = oracle(small, [{"kind": "near", "key": "battery", "tolerance": 0.5}], filter={"battery": [5000, None]})
    assert o.judge("a").score == approx(0.6)  # 4000 against at least 5000: 1000 of the 2500 allowed
    assert o.judge("e").score == 0.0  # no value
    w = oracle(small, [{"kind": "near", "key": "weight", "tolerance": 0.5}], filter={"weight": 160})
    assert w.judge("a").score == 1.0 and w.judge("b").score == approx(0.75)
    r = oracle(small, [{"kind": "near", "key": "refresh"}], filter={"refresh": 144})
    assert r.judge("a").score == approx(0.0)  # 120 against 144: more than 10% below


def test_fact_scales_between_the_least_and_the_most(small):
    o = oracle(small, [{"kind": "fact", "fact": "battery"}], filter={"price": [None, 600]})
    assert o.judge("c").score == 1.0 and o.judge("b").score == 0.5 and o.judge("a").score == 0.0
    assert o.judge("e").score == 0.0  # no value
    light = oracle(small, [{"kind": "fact", "fact": "weight"}], filter={"price": [None, 600]})
    assert light.judge("a").score == 1.0 and light.judge("d").score == 0.0  # lower is better for weight
    heavy = oracle(small, [{"kind": "fact", "fact": "-weight"}], filter={"price": [None, 600]})
    assert heavy.judge("d").score == 1.0
    fixed = oracle(small, [{"kind": "fact", "fact": "battery", "lo": 3000, "hi": 5000}], filter={"price": [None, 600]})
    assert fixed.judge("b").score == 1.0 and fixed.judge("a").score == 0.5  # clipped to 0..1


def test_rank_follows_best_by(small):
    o = oracle(small, ["rank"], filter={"features": ["dgpu"]}, best_by="battery")
    assert [o.judge(s).score for s in "dba"] == [1.0, 0.5, 0.0]
    assert o.judge("c").score == 0.0  # not accepted
    ties = oracle(small, ["rank"], filter={"price": [200, 500]}, best_by="battery")
    assert ties.judge("c").score == 1.0 and ties.judge("d").score == 1.0 and ties.judge("e").score == 0.0
    assert oracle(small, ["rank"], filter={"features": ["dgpu"]}, best_by="price").judge("a").score == 1.0
    single = oracle(small, ["rank"], filter={"price": [None, 100]}, best_by="price")
    assert single.judge("a").score == 1.0  # the only laptop is the best


def test_brand_feature_and_model_terms(small):
    o = oracle(small, [{"kind": "brand", "not_in": ["Other"]}], filter={"price": [None, 600]})
    assert o.judge("e").score == 0.0 and o.judge("a").score == 1.0
    o = oracle(small, [{"kind": "brand", "in": ["Other"]}], filter={"price": [None, 600]})
    assert o.judge("e").score == 1.0 and o.judge("a").score == 0.0
    o = oracle(small, [{"kind": "feature", "features": ["oled", "dgpu"]}], filter={"price": [None, 600]})
    assert [o.judge(s).score for s in "abce"] == [0.5, 1.0, 0.5, 0.0]
    o = oracle(small, [{"kind": "model", "models": ["c"]}], filter={"price": [None, 600]})
    assert o.judge("c").score == 1.0 and o.judge("b").score == 0.0


def test_weights_and_gates(small):
    terms = [{"kind": "accepted", "weight": 3}, {"kind": "fact", "fact": "battery", "weight": 1}]
    o = oracle(small, terms, filter={"features": ["dgpu"]})
    assert o.judge("d").score == approx(1.0) and o.judge("a").score == approx(0.75)
    assert o.judge("c").score == approx(0.25)  # not accepted, but the best battery
    gated = [{"kind": "accepted", "gate": True}, {"kind": "fact", "fact": "battery"}]
    g = oracle(small, gated, filter={"features": ["dgpu"]})
    assert g.judge("c").score == 0.0 and g.judge("c").terms["accepted"] == 0.0  # the terms are kept to take it apart
    assert g.judge("d").score == approx(0.5 + 0.5 * 1)  # accepted 1, battery 1: (1 + 1) / 2
    zero = oracle(
        small, [{"kind": "accepted", "weight": 0}, {"kind": "fact", "fact": "battery"}], filter={"price": [None, 600]}
    )
    assert zero.judge("a").score == 0.0 and zero.judge("c").score == 1.0  # a weight 0 only shows in the record


def test_terms_of_one_kind_are_told_apart(small):
    o = oracle(
        small,
        [{"kind": "near", "key": "price"}, {"kind": "near", "key": "weight"}],
        filter={"price": [None, 600], "weight": 200},
    )
    assert set(o.judge("a").terms) == {"near", "near#2"}
    named = oracle(small, [{"kind": "near", "key": "price", "name": "price"}], filter={"price": [None, 600]})
    assert set(named.judge("a").terms) == {"price"}


def test_the_choice_is_the_best_scored_of_those_shown(small):
    o = oracle(small, [{"kind": "accepted"}, {"kind": "fact", "fact": "battery"}], filter={"features": ["dgpu"]})
    assert o.choose(["a", "c"]) == "a"  # c's battery does not make up for what it fails
    soft = oracle(small, [{"kind": "near", "key": "price", "tolerance": 3}], filter={"price": [None, 100]})
    assert soft.choose(["d", "b"]) == "b"  # nothing is accepted but b is closer


def test_scoring_round_trips(small):
    terms = [
        {"kind": "near", "key": "price", "tolerance": 0.2, "weight": 2, "gate": True},
        "rank",
        {"kind": "brand", "in": ["Acme"], "name": "acme"},
    ]
    scoring = Scoring.from_list(terms)
    assert [t["kind"] for t in scoring.to_list()] == ["near", "rank", "brand"]
    assert Scoring.from_list(scoring.to_list()) == scoring


@pytest.mark.parametrize(
    "terms, message",
    [
        ([], "non-empty list"),
        ("accepted", "non-empty list"),
        (["bogus"], "a kind"),
        ([{"weight": 1}], "a kind"),
        ([{"kind": "accepted", "colour": 1}], "unknown keys"),
        ([{"kind": "fact"}], "`fact` is missing"),
        ([{"kind": "fact", "fact": "battery", "lo": "x"}], "`lo` is a number"),
        ([{"kind": "fact", "fact": "battery", "lo": 1, "hi": 1}], "the same"),
        ([{"kind": "near", "key": "colour"}], "`key` is one of"),
        ([{"kind": "near", "key": "price", "tolerance": 0}], "positive"),
        ([{"kind": "feature", "features": ["telepathy"]}], "list of"),
        ([{"kind": "feature", "features": "oled"}], "list of"),
        ([{"kind": "brand"}], "needs `in` or `not_in`"),
        ([{"kind": "brand", "in": "Acme"}], "non-empty lists"),
        ([{"kind": "model", "models": []}], "non-empty list of slugs"),
        ([{"kind": "accepted", "weight": -1}], "weight"),
        ([{"kind": "accepted", "weight": 0}], "every weight is 0"),
        ([{"kind": "accepted", "gate": "yes"}], "gate"),
    ],
)
def test_bad_terms_are_refused(terms, message):
    with pytest.raises(ScoringError, match=message):
        Scoring.from_list(terms)


@pytest.mark.parametrize(
    "terms, target, message",
    [
        ([{"kind": "near", "key": "price"}], {"filter": {"weight": 200}}, "has no `price`"),
        (["rank"], {"filter": {"weight": 200}}, "no `best_by`"),
        ([{"kind": "brand", "in": ["other"]}], {"filter": {"weight": 200}}, "did you mean Other"),
        ([{"kind": "brand", "not_in": ["Nokia"]}], {"filter": {"weight": 200}}, "not one of the catalogue's"),
        ([{"kind": "model", "models": ["nope"]}], {"filter": {"weight": 200}}, "not in the catalogue"),
        ([{"kind": "fact", "fact": "colour"}], {"filter": {"weight": 200}}, "no numeric"),
    ],
)
def test_a_scoring_the_catalogue_cannot_serve_is_refused(small, terms, target, message):
    with pytest.raises(ScenarioError, match=message):
        oracle(small, terms, **target)


def test_a_target_can_name_models_and_a_filter(small):
    o = oracle(small, models=["e"], filter={"features": ["dgpu"], "price": [None, 200]})
    assert [it.rec["slug"] for it in o.accepted] == ["a", "b", "e"]
    assert o.judge("e").correct and not o.judge("e").violations and o.judge("a").correct
    out = o.judge("c")
    assert not out.correct and out.violations == ["price", "dgpu"]  # the filter's reasons
    ranked = oracle(small, models=["e"], filter={"features": ["dgpu"], "price": [None, 200]}, best_by="battery")
    assert ranked.best == ["b"] and ranked.rank["e"] == 3  # a laptop without the fact ranks after those that have it


def test_the_scenario_carries_its_scoring_and_gives_its_definition(small):
    base = {
        "id": "s",
        "persona": "p",
        "target": {"filter": {"price": [None, 300]}},
        "score": ["accepted", {"kind": "near", "key": "price"}],
    }
    sc = Scenario.from_dict(base)
    assert not sc.scoring.is_binary and Scenario.from_dict({"id": "s", **sc.definition()}) == sc
    assert Scenario.from_dict({k: v for k, v in base.items() if k != "score"}).scoring.is_binary
    with pytest.raises(ScenarioError, match="scenario s: score term"):
        Scenario.from_dict({**base, "score": ["bogus"]})


def test_soft_softens_only_the_clauses_it_names(small):
    soft = [{"kind": "soft", "tolerance": {"price": 1}}]
    o = oracle(small, soft, filter={"price": [None, 200], "features": ["dgpu", "oled"]})
    assert o.judge("b").score == 1.0  # accepted
    assert o.judge("a").score == 0.0  # no NFC: a clause that is not softened
    far = oracle(
        small, [{"kind": "soft", "tolerance": {"price": 0.1}}], filter={"price": [None, 250], "features": ["dgpu"]}
    )
    assert far.judge("d").score == 0.0  # 400 against 250: far beyond the 10%
    o = oracle(small, soft, filter={"price": [None, 250], "features": ["oled"]})
    assert o.judge("c").score == approx(0.8)  # 300 against 250 with 250 of room
    both = [{"kind": "soft", "tolerance": {"price": 1, "weight": 1}}]
    o = oracle(small, both, filter={"price": [None, 250], "weight": 200, "features": ["oled"]})
    assert o.judge("c").score == approx(min(0.8, 0.95))  # the worst of the softened clauses counts
    assert o.judge("e").score == 0.0  # no NFC


def test_soft_of_models_is_accepted_or_not(small):
    o = oracle(small, [{"kind": "soft", "tolerance": {"price": 1}}], models=["a"], filter={"price": [None, 10]})
    assert o.judge("a").score == 1.0 and o.judge("b").score == 0.0


@pytest.mark.parametrize(
    "terms, target, message",
    [
        ([{"kind": "soft"}], {"filter": {"price": [None, 1]}}, "`tolerance` is missing"),
        ([{"kind": "soft", "tolerance": 0.1}], {"filter": {"price": [None, 1]}}, "maps clauses"),
        ([{"kind": "soft", "tolerance": {"colour": 0.1}}], {"filter": {"price": [None, 1]}}, "maps clauses"),
        ([{"kind": "soft", "tolerance": {"price": 0}}], {"filter": {"price": [None, 1]}}, "maps clauses"),
        ([{"kind": "soft", "tolerance": {"weight": 0.1}}], {"filter": {"price": [None, 1]}}, "has no `weight`"),
    ],
)
def test_a_bad_soft_term_is_refused(small, terms, target, message):
    with pytest.raises((ScoringError, ScenarioError), match=message):
        oracle(small, terms, **target)
