import pytest

from src.decision.scenario import Oracle, Scenario, ScenarioError, Target, load, slug
from src.decision.scoring import Scoring


def oracle(items, **target):
    return Oracle(Target.from_dict(target), items)


def slugs(o):
    return [it.rec["slug"] for it in o.accepted]


def test_filter_uses_the_catalogues_definitions(small):
    o = oracle(small, filter={"features": ["dgpu"], "price": [None, 300]})
    assert slugs(o) == ["a", "b"]
    o = oracle(small, filter={"weight": 200, "battery": [4500, None]})
    assert slugs(o) == ["b"]  # e has no weight or battery: a missing value fails the filter
    assert slugs(oracle(small, filter={"not_brand": ["Other"], "price": [400, None]})) == ["d"]


def test_judge_names_the_clauses_a_choice_breaks(small):
    o = oracle(small, filter={"features": ["dgpu", "oled"], "price": [None, 250]})
    assert o.judge("b").correct and o.judge("b").top1 and not o.judge("b").violations
    out = o.judge("c")
    assert not out.correct and out.rank is None and out.violations == ["price", "dgpu"]
    assert o.judge("e").violations == ["price", "dgpu", "oled"]
    assert o.judge(None).violations == ["no_choice"] and o.judge("zzz").violations == ["unknown_laptop"]
    assert oracle(small, filter={"not_brand": ["Other"]}).judge("e").violations == ["not_brand"]


def test_best_by_ranks_the_matches(small):
    o = oracle(small, filter={"features": ["dgpu"]}, best_by="battery")
    assert o.best == ["d"] and o.judge("d").top1
    assert o.judge("b").rank == 2 and o.judge("b").correct and not o.judge("b").top1
    assert o.judge("a").rank == 3 and o.judge("c").rank is None
    cheap = oracle(small, filter={"features": ["dgpu"]}, best_by="price")  # price: lowest first
    assert cheap.best == ["a"]
    assert oracle(small, filter={"features": ["dgpu"]}, best_by="-price").best == ["d"]


def test_best_by_ties_share_a_rank_and_missing_values_rank_last(small):
    o = oracle(small, filter={"price": [200, 500]}, best_by="battery")
    assert o.best == ["c", "d"] and o.judge("c").top1 and o.judge("d").top1
    assert o.judge("b").rank == 3 and o.judge("e").rank == 4  # e has no battery


def test_a_particular_model(small):
    o = oracle(small, models=["b", "c"])
    assert o.judge("b").correct and o.judge("b").top1 and o.best == ["b", "c"]
    assert o.judge("a").violations == ["not_the_model"] and not o.judge("a").correct


def test_choose_takes_the_best_accepted_shown(small):
    o = oracle(small, filter={"features": ["dgpu"]}, best_by="battery")
    assert o.choose(["a", "b", "c"]) == "b"
    assert o.choose(["c", "e"]) == "c"  # nothing accepted: the fewest broken clauses
    assert o.choose(["nope"]) is None and o.choose([]) is None


def test_no_laptop_is_right(small):
    o = oracle(small, filter={"price": [None, 10]})
    assert o.accepted == [] and o.best == [] and o.judge("a").violations == ["price"]


@pytest.mark.parametrize(
    "target, message",
    [
        ({}, "needs `models`, `filter` or both"),
        ({"models": ["a"], "best_by": "price"}, "best_by ranks"),
        ({"filter": {"price": [None, 1]}, "best_by": "colour"}, "best_by"),
        ({"filter": {"cost": 1}}, "unknown keys"),
        ({"filter": {"price": 300}}, "a range"),
        ({"filter": {"features": ["telepathy"]}}, "not among"),
        ({"filter": {"price": [1, 2]}, "extra": 1}, "unknown keys"),
        ({"filter": {"price": ["a", 2]}}, "numbers"),
        ({"filter": {"weight": "light"}}, "a number"),
        ({"filter": {"weight": True}}, "a number"),
        ({"filter": {"brand": "Acme"}}, "non-empty list"),
        ({"filter": {"not_brand": []}}, "non-empty list"),
        ({"filter": 5}, "a mapping"),
        ({"models": "a"}, "list of slugs"),
        ({"filter": {"price": [1, 2]}, "best_by": 3}, "best_by"),
    ],
)
def test_bad_targets_are_refused(target, message):
    with pytest.raises(ScenarioError, match=message):
        Target.from_dict(target)


def test_unknown_model_is_refused(small):
    with pytest.raises(ScenarioError, match="not in the catalogue"):
        oracle(small, models=["nope"])


def test_load(tmp_path):
    path = tmp_path / "s.yaml"
    path.write_text(
        """
- id: s1
  persona: "  A student.  "
  opening: Hi
  target: {filter: {price: [null, 300], features: [dgpu]}, best_by: battery}
- id: s2
  persona: Someone.
  target: {models: [b]}
""",
        encoding="utf-8",
    )
    a, b = load(path)
    assert a.persona == "A student." and a.opening == "Hi" and a.target.best_by == "battery"
    assert a.target.filter["price"] == [None, 300] and b.opening is None and b.target.models == ("b",)
    assert Target.from_dict(a.target.to_dict()) == a.target


@pytest.mark.parametrize(
    "text, message",
    [
        ("- {id: s1, target: {models: [a]}}", "persona"),
        ("- {id: s1, persona: x, target: {models: [a]}, mood: sad}", "unknown keys"),
        ("- {id: s1, persona: x, target: {}}", "target"),
        ("- {id: s1, persona: x, target: {models: [a]}}\n- {id: s1, persona: y, target: {models: [a]}}", "twice"),
        ("id: s1", "a list"),
        ("- {id: s1, persona: x, target: {filter: {cost: 1}}}", "scenario s1: filter"),
    ],
)
def test_bad_files_are_refused(tmp_path, text, message):
    path = tmp_path / "s.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ScenarioError, match=message):
        load(path)


def test_scenario_from_dict_needs_a_dict_target():
    with pytest.raises(ScenarioError, match="mapping"):
        Scenario.from_dict({"id": "s", "persona": "p", "target": ["a"]})


def test_a_brand_the_catalogue_lacks_is_a_typo(small):
    with pytest.raises(ScenarioError, match="did you mean Other"):
        oracle(small, filter={"not_brand": ["other"]})
    with pytest.raises(ScenarioError, match="not one of the catalogue's"):
        oracle(small, filter={"brand": ["Nokia"]})
    with pytest.raises(ScenarioError, match="vendor 'Qualcomm'"):
        oracle(small, filter={"vendor": ["Qualcomm"]})
    assert slugs(oracle(small, filter={"brand": ["Other"]})) == ["e"]


def test_empty_target(small):
    assert oracle(small, filter={"price": [None, 10]}).empty and not oracle(small, models=["a"]).empty


def test_scenario_fields_are_text_and_tests_is_kept():
    base = {"id": "s", "persona": "p", "target": {"models": ["a"]}}
    assert Scenario.from_dict({**base, "tests": "recent"}).tests == "recent"
    for key in ("persona", "opening", "tests", "style"):
        with pytest.raises(ScenarioError, match=f"`{key}` must be text"):
            Scenario.from_dict({**base, key: 5})


def test_style_defaults_to_corrects_and_is_checked():
    base = {"id": "s", "persona": "p", "target": {"models": ["a"]}}
    assert Scenario.from_dict(base).style == "corrects"
    assert Scenario.from_dict({**base, "style": "reticent"}).style == "reticent"
    assert Scenario.from_dict({**base, "style": "open"}).style == "open"
    with pytest.raises(ScenarioError, match="style 'shy'"):
        Scenario.from_dict({**base, "style": "shy"})
    with pytest.raises(ScenarioError, match="writes its own opening"):
        Scenario.from_dict({**base, "style": "open", "opening": "Hi."})


def test_the_template_and_the_scenarios_load():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "scenarios"
    template = load(root / "TEMPLATE.yaml")
    assert [s.id for s in template] == [
        "template-graded",
        "template-filter",
        "template-ranked",
        "template-scored",
        "template-both",
    ] and all(s.tests for s in template)
    assert load(root / "scenarios.yaml")


def test_with_a_memory_clause_the_price_is_that_of_a_version_with_that_memory():
    from .conftest import laptop

    def priced(slug, *versions, **facts):
        # versions: (price, (ram, storage) or None), cheapest first, as the catalogue keeps them
        p = laptop(slug, price=versions[0][0], **facts)
        p.rec["skus"] = [
            {"price": amount, "config": {"ram_gb": mem[0], "storage_gb": mem[1]} if mem else {}}
            for amount, mem in versions
        ]
        return p

    laptops = [
        priced("cheap128", (600.0, (8, 128)), (750.0, (8, 256)), storage=256),  # its 256 GB version is over 700
        priced("fits", (650.0, (8, 256)), storage=256),
        priced("unknown", (620.0, None), storage=256),  # no product states its memory: the datasheet's
        priced("noram", (680.0, (None, 256)), storage=256, ram=None),  # RAM not known: counts for its storage
    ]
    o = Oracle(Target.from_dict({"filter": {"price": [None, 700], "storage": 256}}), laptops)
    assert slugs(o) == ["fits", "noram", "unknown"]
    assert o.fails(laptops[0]) == ["price"] and o.facts_of(laptops[0])["price"] == 750.0
    ram = Oracle(Target.from_dict({"filter": {"price": [None, 700], "ram": 12}}), laptops)
    assert ram.facts_of(laptops[1])["price"] is None  # no version with 12 GB: no price meets the clause
    assert ram.facts_of(laptops[3])["price"] == 680.0
    plain = Oracle(Target.from_dict({"filter": {"price": [None, 700]}}), laptops)
    assert plain.facts_of(laptops[0])["price"] == 600.0  # no memory clause: the laptop's own lowest price


def test_a_laptop_with_no_product_of_the_memory_asked_is_not_accepted():
    from .conftest import laptop

    # the datasheet's tested unit has 16 GB and 512 GB, but every product on sale has less (or an HDD)
    a = laptop("a", price=500.0, ram=16, storage=512)
    a.rec["skus"] = [{"price": 500.0, "config": {"ram_gb": 8, "storage_gb": 512, "storage_kind": "SSD"}}]
    b = laptop("b", price=500.0, ram=16, storage=1000)
    b.rec["skus"] = [{"price": 500.0, "config": {"ram_gb": 16, "storage_gb": 1000, "storage_kind": "HDD"}}]
    c = laptop("c", price=600.0, ram=16, storage=512)
    c.rec["skus"] = [{"price": 600.0, "config": {"ram_gb": 16, "storage_gb": 512, "storage_kind": "SSD"}}]
    ram = oracle([a, b, c], filter={"ram": 16})
    assert slugs(ram) == ["b", "c"] and ram.fails(a) == ["ram"] and ram.facts_of(a)["price"] is None
    sto = oracle([a, b, c], filter={"storage": 512})
    assert slugs(sto) == ["a", "c"] and sto.fails(b) == ["storage"]  # an HDD does not count for storage


def test_ranking_and_facts_read_the_most_memory_known():
    from .conftest import laptop

    a, b = laptop("a", ram=8), laptop("b", ram=8)
    b.facts["ram_any"] = 16  # a product of idealo has more than the datasheet says
    o = Oracle(Target.from_dict({"filter": {"price": [None, 400]}, "best_by": "ram"}), [a, b])
    assert o.best == ["b"] and o.facts_of(b)["ram"] == 16 and o.span("ram") == (8, 16)


def test_use_os_and_class_filters():
    from .conftest import laptop

    a = laptop("a", use={"gaming", "creator"}, os="Windows", cpu=4, gpu=3)
    b = laptop("b", use={"office"}, os="macOS", cpu=2, gpu=None)
    c = laptop("c", use={"office"}, os=None, cpu=None, gpu=None)
    items = [a, b, c]
    assert slugs(oracle(items, filter={"use": ["gaming"]})) == ["a"]
    assert slugs(oracle(items, filter={"os": ["macOS", "Windows"]})) == ["a", "b"]
    assert slugs(oracle(items, filter={"cpu": 3})) == ["a", "c"]  # a class that is unknown passes, as in the app
    for bad, message in [
        ({"use": ["sleeping"]}, "filter use"),
        ({"os": ["Plan9"]}, "filter os 'Plan9'"),
        ({"cpu": 5}, "filter cpu"),
    ]:
        with pytest.raises(ScenarioError, match=message):
            oracle(items, filter=bad)


def test_chance_is_what_a_laptop_drawn_at_random_scores(small):
    assert oracle(small, filter={"features": ["dgpu"], "price": [None, 300]}).chance == pytest.approx(2 / 5)
    # with a finer scoring it is the mean score of every laptop, the wrong ones included
    o = Oracle(
        Target.from_dict({"filter": {"price": [None, 300]}}),
        small,
        Scoring.from_list([{"kind": "near", "key": "price"}]),
    )
    assert 0.6 <= o.chance < 1.0


def test_weighted_models(small):
    """A target of slug -> weight: the top weight is right, any listed laptop scores its weight, the rest 0."""
    o = oracle(small, models={"a": 100, "b": 70, "c": 100})
    assert slugs(o) == ["a", "c"]
    assert o.judge("a").correct and not o.judge("b").correct
    assert o.judge("b").score == 0.7 and o.judge("a").score == 1.0 and o.judge("d").score == 0.0
    assert o.target.to_dict() == {"models": {"a": 100, "b": 70, "c": 100}}
    assert Target.from_dict(o.target.to_dict()) == o.target


@pytest.mark.parametrize(
    "target, message",
    [
        ({"models": {"a": 0}}, "weight above 0"),
        ({"models": {"a": 101}}, "weight above 0"),
        ({"models": {"a": "x"}}, "weight above 0"),
        ({"models": {"a": 100}, "filter": {"price": [None, 1]}, "floor": 101}, "from 0 to 100"),
        ({"models": {"a": 100, "b": 10}, "filter": {"price": [None, 1]}}, "below the lowest weight"),
        ({"models": {"a": 100}, "filter": {"price": [None, 1]}, "floor": 100}, "below the lowest weight"),
    ],
)
def test_weighted_models_rejected(target, message):
    with pytest.raises(ScenarioError, match=message):
        Target.from_dict(target)


def test_graded_term_needs_weights(small):
    with pytest.raises(ScenarioError, match="no weights"):
        Oracle(Target.from_dict({"models": ["a"]}), small, Scoring.from_list(["graded"]))


def test_weighted_models_with_filter_floor(small):
    t = Target.from_dict({"models": {"a": 100, "b": 60}, "filter": {"price": [None, 400]}})
    assert t.floor == 25 and t.to_dict()["floor"] == 25
    o = Oracle(t, small)
    for it in small:
        s = slug(it)
        want = {"a": 1.0, "b": 0.6}.get(s, 0.25 if not o.fails(it) else 0.0)
        assert o.score(s)[0] == pytest.approx(want)
        if s not in ("a", "b") and not o.fails(it):
            assert o.judge(s).correct
    with pytest.raises(ScenarioError, match="floor"):
        Target.from_dict({"models": {"a": 100}, "floor": 10})
