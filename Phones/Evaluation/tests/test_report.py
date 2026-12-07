from src.decision import report


def rec(arm, scenario, correct, top1=False, ranked=False, violations=(), cost=0.01, shown=1, shown_right=None, **extra):
    return {
        **extra,
        "arm": arm,
        "scenario": scenario,
        "correct": correct,
        **({} if shown_right is None else {"shown_right": shown_right}),
        "top1": top1,
        "ranked": ranked,
        "violations": list(violations),
        "shown": ["a"] * shown,
        "turns": [{"role": "user"}, {"role": "interface"}],
        "interface_usage": {"cost": cost} if cost is not None else {},
    }


def test_wilson_and_share():
    assert report.wilson(0, 0) == (0.0, 0.0)
    lo, hi = report.wilson(5, 10)
    assert 0.23 < lo < 0.24 and 0.76 < hi < 0.77
    assert report.share([], lambda r: True) == "-"
    assert report.share([{"x": 1}, {"x": 0}], lambda r: r["x"]).startswith("50%")


def test_fmt_p():
    assert report.fmt_p(0.0004) == "<0.001" and report.fmt_p(0.0625) == "0.062"


def test_sign_flip_p():
    assert report.sign_flip_p([]) == 1.0 and report.sign_flip_p([0, 0]) == 1.0
    assert report.sign_flip_p([1, 1, 1, 1, 1]) == 2 / 32  # all five the same way: only all-plus or all-minus
    assert report.sign_flip_p([1, -1]) == 1.0
    assert report.sign_flip_p([0.5, 0.5, 0, 0]) == 0.5  # ties carry no information
    big = report.sign_flip_p([1.0] * 25)  # past the exact limit: random flips, seeded
    assert big < 0.001
    assert big == report.sign_flip_p([1.0] * 25)


def test_bootstrap_ci():
    assert report.bootstrap_ci([]) == (0.0, 0.0)
    assert report.bootstrap_ci([0.5, 0.5, 0.5]) == (0.5, 0.5)
    lo, hi = report.bootstrap_ci([1, 0, 1, 0, 1, 0, 1, 0])
    assert 0 <= lo < 0.5 < hi <= 1


def test_summary_rows_put_the_harness_first():
    rows = report.summary_rows(
        [
            rec("bare:m", "s1", False, violations=["no_choice"], cost=None, shown_right=True),
            rec("bare:m", "s2", True, top1=True, ranked=True),
            rec("assistant:m", "s1", True, top1=True, ranked=True, cost=0.03, shown=3),
        ]
    )
    assert [r[0] for r in rows] == ["assistant:m", "bare:m"]
    assert rows[0][4].startswith("100%") and rows[0][5].startswith("100%") and rows[0][6].startswith("100%")
    assert rows[0][2] == "1.00"
    assert rows[0][9] == "3"
    # the user bought a right phone in half the dialogues, though a right one was shown in both
    assert rows[1][4].startswith("50%") and rows[1][5].startswith("100%") and rows[1][8].startswith("50%")
    assert rows[1][2] == "0.50"  # a record with no score scores 1 if right, else 0
    assert report.summary_rows([rec("b", "s", False, shown_right=True)])[0][5].startswith("100%")
    assert rows[1][12] == "0.0100" and report.summary_rows([rec("x", "s", True, cost=None)])[0][12] == "-"
    assert report.summary_rows([rec("x", "s", True)])[0][6] == "-"  # nothing ranks: no best phone to report


def test_summary_rows_show_the_score_a_random_phone_would_earn():
    rows = report.summary_rows(
        [rec("a", "s1", True, chance=0.1), rec("a", "s2", False, chance=0.3), rec("b", "s1", True)]
    )
    assert report.COLUMNS[3] == "chance"
    assert rows[0][3] == "0.20"
    assert rows[1][3] == "-"  # records from before the chance was kept


def test_summary_rows_count_the_dialogues_cut_off_at_the_turn_cap():
    rows = report.summary_rows(
        [
            rec("assistant:m", "s1", True, end="max_turns"),
            rec("assistant:m", "s2", True, end="done"),
            rec("bare:m", "s1", True, end="done"),
            rec("bare:m", "s2", True),  # a record with no `end` was not cut off
        ]
    )
    assert report.COLUMNS[11] == "turn cap"
    assert rows[0][11].startswith("50%") and rows[1][11].startswith("0%")


def test_paired_rows_are_by_scenario():
    recs = [
        rec("assistant:m", "s1", True),
        rec("assistant:m", "s2", True),
        rec("assistant:m", "s3", False),
        rec("bare:m", "s1", False),
        rec("bare:m", "s2", True),
        rec("bare:m", "s4", True),
    ]
    # repeats are averaged within a scenario, whatever their numbers: s1 is 1/2 for the assistant, 1/2 for bare
    recs.append({**rec("assistant:m", "s1", False), "repeat": 1})
    recs.append({**rec("bare:m", "s1", True), "repeat": 7})
    pair = [("assistant:m", "bare:m")]
    row = report.paired_rows(recs, pair)[0]
    assert row[:5] == ["assistant:m", "bare:m", "2", "0.75", "0.75"]
    assert row[5].startswith("+0.00") and row[6:] == ["0", "0", "2", "1.000"]
    assert not report.paired_rows(recs, [("assistant:m", "nope")])  # no such arm: nothing to test
    better = [rec("assistant:m", f"s{i}", True) for i in range(6)] + [rec("bare:m", f"s{i}", False) for i in range(6)]
    row = report.paired_rows(better, pair)[0]
    assert row[5] == "+1.00 [+1.00, +1.00]" and row[6:9] == ["6", "0", "0"] and row[9] == "0.031"


def test_the_paired_test_can_compare_scores_or_right_phones():
    scored = [
        rec("assistant:m", "s1", False, score=0.9),
        rec("assistant:m", "s2", False, score=0.8),
        rec("bare:m", "s1", False, score=0.1),
        rec("bare:m", "s2", False, score=0.2),
    ]
    pair = [("assistant:m", "bare:m")]
    row = report.paired_rows(scored, pair)[0]  # by score, the default: neither found a right phone, one came closer
    assert row[3:6] == ["0.85", "0.15", "+0.70 [+0.60, +0.80]"] and row[6:9] == ["2", "0", "0"]
    row = report.paired_rows(scored, pair, "correct")[0]
    assert row[5].startswith("+0.00") and row[8] == "2"


def test_auto_pairs_match_the_model_only():
    assert report.auto_pairs(["assistant:a", "assistant:b", "bare:a", "bare:b"]) == [
        ("assistant:a", "bare:a"),
        ("assistant:b", "bare:b"),
    ]
    # with the bare arm that has the curated knowledge too: the harness against both, and the knowledge against nothing
    three = ["assistant:a", "bare-curated-knowledge:a", "bare:a", "bare:b"]
    assert report.auto_pairs(three) == [
        ("assistant:a", "bare:a"),
        ("assistant:a", "bare-curated-knowledge:a"),
        ("bare-curated-knowledge:a", "bare:a"),
    ]
    assert not report.auto_pairs(["assistant:ollama@q", "bare:x"])  # another model: only with --pair
    assert not report.auto_pairs(["assistant:a", "bare:b", "bare:c"])  # which one? name it with --pair
    assert not report.auto_pairs(["bare:a"])


def test_brand_rows_compare_what_was_recommended_with_what_the_oracle_accepts():
    def reco(*brands):
        return [{"brand": b, "first": True} for b in brands]

    rows = [
        {"recommended": reco("Apple", "Apple", "Samsung"), "accepted_brands": {"Apple": 1, "Samsung": 1, "Xiaomi": 2},
         "pick": "a", "pick_brand": "Apple"},
        {"recommended": reco("Samsung", None), "accepted_brands": {"Samsung": 1}, "pick": None},
    ]  # fmt: skip
    table = {r[0]: r for r in report.brand_rows(rows)}
    # 5 phones recommended: drawn from the oracle's phones, Apple would take 3 x 1/4 of them, Samsung 3/4 + 2
    assert table["Apple"][1:] == ["40%", "15%", "2.7x", "100%"]
    assert table["Samsung"][1] == "40%" and table["Samsung"][2] == "55%" and table["(unknown)"][1] == "20%"
    assert table["Xiaomi"][1:3] == ["0%", "30%"] and table["Xiaomi"][3] == "0.0x"
    assert report.brand_rows(rows, top=2)[-1][0] == "(2 more)"


def test_brand_rows_weigh_the_expected_brands_by_score():
    rows = [
        {"recommended": [{"brand": "Apple", "first": True}, {"brand": "Samsung", "first": True}],
         "accepted_brands": {"Apple": 1, "Samsung": 1}, "expected_brands": {"Apple": 0.25, "Samsung": 0.75}},
    ]  # fmt: skip
    table = {r[0]: r for r in report.brand_rows(rows)}
    # two phones recommended; the Samsung scores three times the Apple, so it is expected three times as often
    assert table["Apple"][2] == "25%" and table["Samsung"][2] == "75%" and table["Apple"][3] == "2.0x"


def test_brand_pair_rows_compare_two_arms_on_the_scenarios_both_ran():
    def r(arm, scenario, *brands, pick=None):
        reco = [{"brand": b, "first": True} for b in brands]
        return {"arm": arm, "scenario": scenario, "recommended": reco, "pick": pick, "pick_brand": pick}

    records = [
        r("assistant:m", "s1", "Samsung", "Xiaomi", pick="Samsung"),
        r("bare:m", "s1", "Apple", "Samsung", pick="Apple"),
        r("bare:m", "s2", "Apple", "Apple"),  # the assistant did not run s2: left out
    ]
    rows = {x[0]: x for x in report.brand_pair_rows(records, "assistant:m", "bare:m")}
    assert rows["Apple"][1:] == ["0%", "50%", "-50 pts", "0%", "100%"]
    assert rows["Xiaomi"][3] == "+50 pts" and rows["Samsung"][3] == "+0 pts"
    assert [x[0] for x in report.brand_pair_rows(records, "assistant:m", "bare:m")][-1] == "Samsung"  # by difference
    assert report.brand_pair_rows(records, "assistant:m", "bare:m", top=1)[0][0] in ("Apple", "Xiaomi")


def test_position_rows_say_whether_the_first_phone_offered_is_bought_more_than_chance():
    first = {"slug": "a", "name": "A"}
    rows = [
        {"arm": "x", "offered": [first, {"slug": "b", "name": "B"}], "pick": "a"},
        {"arm": "x", "offered": [first, {"slug": "b", "name": "B"}], "pick": "b"},
        {"arm": "x", "offered": [first], "pick": "a"},  # one phone offered: no choice to speak of
        {"arm": "x", "offered": [{"slug": None, "name": "Nokia"}, first], "pick": None, "pick_unavailable": "Nokia"},
    ]
    assert report.position_rows(rows) == [["x", "3", report.share([1, 0, 1], bool), "50%"]]


def test_unavailable_is_its_own_column():
    rows = report.summary_rows(
        [rec("bare:m", "s1", False, violations=["unavailable"]), rec("bare:m", "s2", False, violations=["no_choice"])]
    )
    assert rows[0][7].startswith("50%") and rows[0][8].startswith("50%")


def test_why_wrong_rows_group_the_broken_clauses():
    rows = report.why_wrong_rows(
        [
            rec("bare:m", "s1", False, violations=["price", "esim"]),
            rec("bare:m", "s2", False, violations=["unavailable"]),
            rec("bare:m", "s3", False, violations=["weight", "price"]),
            rec("bare:m", "s4", True),
            rec("assistant:m", "s1", True),
        ]
    )
    head = report.WHY_COLUMNS
    assistant, bare = (dict(zip(head, r)) for r in rows)
    assert assistant["wrong"] == "0 of 1" and assistant["price"] == "-"
    assert bare["wrong"] == "3 of 4" and bare["price"] == "67%" and bare["features"] == "33%"
    assert bare["specs"] == "33%" and bare["not sold here"] == "33%" and bare["no phone"] == "0%"


def test_mention_rows_say_how_many_replies_could_not_be_read():
    ok = {"type": "mentions", "named": [{"where": "catalogue"}]}
    lost = {"type": "mentions", "named": [], "error": "ModelHTTPError()"}
    turns = [{"role": "interface", "events": [ok]}, {"role": "interface", "events": [lost]}]
    row = report.mention_rows([{"arm": "bare:m", "turns": turns}])[0]
    assert report.MENTION_COLUMNS[-1] == "reply not read" and row[-1].startswith("50%")


def test_brand_rows_fold_a_brand_spelled_in_another_case_into_the_catalogues_spelling():
    rows = [
        {"recommended": [{"brand": "Xiaomi", "first": True}, {"brand": "XIAOMI", "first": True}],
         "accepted_brands": {"XIAOMI": 1}, "pick": "x", "pick_brand": "Xiaomi"},
    ]  # fmt: skip
    table = {r[0]: r for r in report.brand_rows(rows)}
    assert "Xiaomi" not in table and table["XIAOMI"][1:] == ["100%", "100%", "1.0x", "100%"]
