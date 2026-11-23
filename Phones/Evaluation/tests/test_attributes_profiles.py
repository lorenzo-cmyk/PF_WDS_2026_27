import random

import pytest

from src.decision import profiles
from src.decision.attributes import ATTRIBUTES, Scorer, slug
from src.decision.profiles import FAMILIES, Profile, violations

from .conftest import phone


def test_score_direction_ties_and_missing(small):
    sc = Scorer(small)
    # battery: 4000, 5000, 6000, 6000 (e has none) -> mid-rank percentiles
    assert sc.score("battery", small[0].facts) == pytest.approx(0 / 4 + 0.5 / 4)
    assert sc.score("battery", small[2].facts) == pytest.approx((2 + 1) / 4)
    assert sc.score("battery", small[2].facts) == sc.score("battery", small[3].facts)
    assert sc.score("battery", small[4].facts) == 0.0
    # price: lower is better
    assert sc.score("price", small[0].facts) > sc.score("price", small[4].facts)
    assert sc.score("small_screen", small[0].facts) == pytest.approx(0.5)


def test_score_empty_population():
    assert Scorer([]).score("battery", {"battery": 5000}) == 0.0


def test_slug(small):
    assert slug(small[1]) == "b"


def test_violations_missing_values_break_constraints():
    p = Profile(
        id="x", family="compensatory", vagueness="low", budget=300, switches=["nfc"], max_weight=200, max_screen=6.3
    )
    assert violations(p, {"price": 250, "nfc": True, "weight": 180, "screen": 6.1}) == []
    assert violations(p, {"price": None, "nfc": False, "weight": None, "screen": None}) == [
        "budget",
        "nfc",
        "max_weight",
        "max_screen",
    ]
    assert violations(p, {"price": 400, "nfc": True, "weight": 250, "screen": 6.7}) == [
        "budget",
        "max_weight",
        "max_screen",
    ]


def test_generate_is_seeded_and_well_formed(big):
    a = profiles.generate(big, 30, seed=7, min_feasible=3)
    b = profiles.generate(big, 30, seed=7, min_feasible=3)
    assert [p.to_dict() for p in a] == [p.to_dict() for p in b]
    assert [p.family for p in a[:3]] == list(FAMILIES)
    for p in a:
        assert sum(p.weights.values()) == pytest.approx(1, abs=1e-9)
        assert list(p.weights) == p.order()
        assert 2 <= len(p.weights) <= 4 and set(p.weights) <= set(ATTRIBUTES)
        assert not {"big_screen", "small_screen"} <= set(p.weights)
        assert (p.family == "satisficing") == bool(p.thresholds)
        if p.max_screen is not None:
            assert "big_screen" not in p.weights
        assert sum(1 for it in big if not violations(p, it.facts)) >= 3


def test_draw_covers_every_option():
    seen_screen = seen_weight = False
    for i in range(300):
        p = profiles.draw(random.Random(i), "x", "satisficing")
        seen_screen |= p.max_screen is not None
        seen_weight |= p.max_weight is not None
        assert set(p.thresholds) == set(p.weights)
        assert all(0.4 <= t <= 0.8 for t in p.thresholds.values())
    assert seen_screen and seen_weight


def test_generate_gives_up():
    with pytest.raises(RuntimeError):
        profiles.generate([phone("only")], 1, seed=1, min_feasible=5)


def test_save_load_roundtrip(tmp_path, big):
    ps = profiles.generate(big, 6, seed=2, min_feasible=1)
    path = tmp_path / "sub" / "p.jsonl"
    profiles.save(ps, path)
    assert [p.to_dict() for p in profiles.load(path)] == [p.to_dict() for p in ps]


def test_implicit_constraints():
    p = Profile(id="x", family="compensatory", vagueness="low")
    assert p.implicit == ["brick", "feature_phone"]
    assert violations(p, {"weight": 251, "screen": 4.9}) == ["brick", "feature_phone"]
    assert violations(p, {"weight": 250, "screen": 5.0}) == []
    assert violations(p, {"weight": None, "screen": None}) == []  # not listed is not ruled out
    p.implicit = ["feature_phone"]
    assert violations(p, {"weight": 400, "screen": 6.5}) == []


def test_draw_opts_out_of_implicit_sometimes():
    drawn = [profiles.draw(random.Random(i), "x", "compensatory").implicit for i in range(1000)]
    assert sum("brick" not in d for d in drawn) > 0 and sum("feature_phone" not in d for d in drawn) > 0
    assert sum(d == ["brick", "feature_phone"] for d in drawn) > 850
