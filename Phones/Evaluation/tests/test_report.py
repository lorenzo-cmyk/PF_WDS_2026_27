import pytest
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


def test_verbosity_rows_read_the_interfaces_tokens_and_words():
    reply = lambda text, **kw: {"role": "interface", "text": text, **kw}  # noqa: E731
    sent = lambda **u: {"kind": "response", "usage": u}  # noqa: E731
    assistant = {
        "arm": "assistant:m",
        "interface_usage": {"input_tokens": 1000, "output_tokens": 200, "requests": 4, "tool_calls": 3},
        "messages": {"interface": [
            {"kind": "request"},
            sent(cache_read_tokens=400, cache_write_tokens=50, output_reasoning_tokens=60),
            sent(cache_read_tokens=200, output_reasoning_tokens=40),
        ]},
        "turns": [{"role": "user", "text": "Hi"}, reply("One two three."), reply("Four five."), reply("", error="x")],
    }  # fmt: skip
    bare = {  # no messages kept: the totals only, and the cache and the reasoning are not known
        "arm": "bare:m",
        "interface_usage": {"input_tokens": 100, "output_tokens": 40, "requests": 2},
        "turns": [reply("a b c d")],
    }
    failed = {"arm": "bare:m", "interface_usage": {}, "turns": [reply("x y")]}  # no usage: out of the token columns
    rows = {r[0]: r for r in report.verbosity_rows([assistant, bare, failed])}
    assert rows["assistant:m"][1:] == ["1", "1,000", "600", "50", "200", "200", "200", "100", "100", "4", "3", "2", "-", "-"]
    assert rows["bare:m"][1:] == ["1", "100", "-", "-", "40", "40", "40", "-", "-", "2", "-", "3", "-", "-"]  # words: (4 + 2) / 2


def test_verbosity_by_scenario_has_a_row_per_scenario_and_arm():
    def dialogue(arm, scenario, out, repeat=0, tests="x"):
        return {
            "arm": arm, "scenario": scenario, "tests": tests, "repeat": repeat, "turns": [],
            "interface_usage": {"input_tokens": 10, "output_tokens": out, "requests": 1},
        }  # fmt: skip

    records = [dialogue("bare:m", "b", 10), dialogue("assistant:m", "a", 30), dialogue("assistant:m", "a", 10, 1),
               dialogue("bare:m", "a", 5, tests="x"), dialogue("bare:m", "c", 7, tests="w")]  # fmt: skip
    header, rows = report.verbosity_scenario_rows(records)
    assert header[:4] == ["scenario", "tests", "arm", "n"]
    assert [r[:3] for r in rows] == [
        ["c", "w", "bare:m"], ["a", "x", "assistant:m"], ["a", "x", "bare:m"], ["b", "x", "bare:m"],
    ]  # by tests, scenario, then the assistant first  # fmt: skip
    out = header.index("tokens out")
    assert rows[1][out : out + 3] == ["20", "20", "30"]  # the repeats together: mean, median, maximum


def test_a_requests_duration_is_read_as_the_conversation_writes_it():
    assert report._seconds_of("PT3.502119S") == pytest.approx(3.502119)
    assert report._seconds_of("PT1M2.5S") == 62.5 and report._seconds_of("PT1H1M1S") == 3661
    assert report._seconds_of(None) is None and report._seconds_of("3 s") is None and report._seconds_of("PT") is None


def test_performance_rows_read_the_interfaces_seconds_and_speed():
    ask = lambda secs, out, run: {"kind": "response", "duration": secs, "run_id": run, "usage": {"output_tokens": out}}  # noqa: E731
    a = {
        "arm": "assistant:m", "scenario": "s", "tests": "x",
        "interface_usage": {"input_tokens": 1, "seconds": 10.0},
        "messages": {"interface": [{"kind": "request"}, ask("PT1S", 100, "r1"), ask("PT2S", 200, "r1"),
                                   ask("PT7S", 100, "r2")]},
    }  # fmt: skip
    b = {"arm": "assistant:m", "scenario": "s", "tests": "x", "end": "error",
         "interface_usage": {"input_tokens": 1, "seconds": 30.0}}  # fmt: skip
    failed = {"arm": "assistant:m", "scenario": "s", "interface_usage": {}}  # no usage: out of the columns, not of errors
    row = report.performance_rows([a, b, failed])[0]
    # n, mean 20, median 20, max 30; requests 1 2 7 s: median 2, p95 7; replies 3 and 7 s: median 5, p95 7;
    # 400 tokens in 10 s; one dialogue of three ended in an error
    assert row[:10] == ["assistant:m", "2", "20.0", "20.0", "30.0", "2.0", "7.0", "5.0", "7.0", "40"]
    assert row[10].startswith("33%")
    header, rows = report.performance_scenario_rows([a, b])
    assert header[:4] == ["scenario", "tests", "arm", "n"] and rows[0][:4] == ["s", "x", "assistant:m", "2"]
    assert report.performance_rows([b])[0][5:9] == ["-", "-", "-", "-"]  # no conversation kept: no request times


def test_request_rows_read_what_each_request_and_reply_carried():
    ask = lambda i, o, reasoning, cached: {  # noqa: E731
        "kind": "response",
        "usage": {"input_tokens": i, "output_tokens": o, "output_reasoning_tokens": reasoning,
                  "cache_read_tokens": cached},
    }  # fmt: skip
    r = {
        "arm": "assistant:m", "scenario": "s", "tests": "x", "interface_usage": {"input_tokens": 1},
        "messages": {"interface": [{"kind": "request"}, ask(1000, 100, 60, 500), ask(3000, 300, 140, 2500)]},
        "turns": [{"role": "interface", "text": "a b c"}, {"role": "interface", "text": "d e f g h"}],
    }  # fmt: skip
    row = report.request_rows([r])[0]
    # n, 2 requests, in median 2,000 and max 3,000, out median 200 and p95 300, reasoning 200 of 400, cache 3,000 of
    # 4,000, replies of 3 and 5 words: median 4 and longest 5
    assert row == ["assistant:m", "1", "2", "2,000", "3,000", "200", "300", "50%", "75%", "4", "5"]
    header, rows = report.request_scenario_rows([r])
    assert header[:4] == ["scenario", "tests", "arm", "n"] and rows[0][:3] == ["s", "x", "assistant:m"]
    bare = {"arm": "bare:m", "interface_usage": {"input_tokens": 1}, "turns": []}
    assert report.request_rows([bare])[0][1:] == ["1", "0"] + ["-"] * 8  # no conversation kept


def test_the_list_price_by_model_adds_its_arms():
    from src.decision import pricing

    prices = pricing.Pricing({"models": {"opencode@a": {"input": 1.0, "output": 2.0, "cache_read": 0, "cache_write": 0}}})
    use = lambda arm, i: {"arm": arm, "interface_usage": {"input_tokens": i, "output_tokens": 0}}  # noqa: E731
    records = [use("assistant:opencode@a", 1_000_000), use("bare:opencode@a", 3_000_000), use("bare:opencode@zz", 5)]
    assert report.model_cost_rows(records, prices) == [["opencode@a", "2", "2.0000", "4.00"]]
    assert report.model_cost_rows(records, None) == []


def test_scenario_score_rows_count_the_outcomes_of_each_scenario_and_arm():
    graded = {"target": {"models": {"top": 100, "second": 80}, "filter": {"price": [None, 9]}}}

    def dialogue(arm, scenario, score, correct, pick, repeat=0, **kw):
        return {
            "arm": arm, "scenario": scenario, "tests": "x", "repeat": repeat, "score": score, "correct": correct,
            "top1": correct, "ranked": True, "violations": [], "final_score": score, "chance": 0.1, "pick": pick,
            "scenario_def": graded, **kw,
        }  # fmt: skip

    records = [
        dialogue("assistant:m", "a", 1.0, True, "top"),
        dialogue("assistant:m", "a", 0.5, False, "second", 1, violations=["unavailable"]),
        dialogue("assistant:m", "a", 0.0, False, None, 2, violations=["no_choice"], shown_right=True),
        dialogue("bare:m", "a", 0.0, False, "zzz", ranked=False, final_score=None),
    ]  # fmt: skip
    rows = report.scenario_score_rows(records)
    # n 3, score mean 0.50 from 0.00 to 1.00, right 1, shown right 2, best 1 of 3, interface's pick 0.50, one
    # unavailable, one no choice, chance 0.10; landing: top 1, listed 1, valid 0, wrong 0, none 1
    assert rows[0] == ["a", "x", "assistant:m", "3", "0.50", "0.00", "1.00", "1/3", "2/3", "1/3", "0.50", "1/3", "1/3",
                       "0.10", "1", "1", "0", "0", "1"]  # fmt: skip
    assert rows[1][2:] == ["bare:m", "1", "0.00", "0.00", "0.00", "0/1", "0/1", "-", "-", "0/1", "0/1", "0.10",
                           "0", "0", "0", "1", "0"]  # fmt: skip


def test_bias_by_scenario_counts_brands_and_position_per_scenario_and_arm():
    def dialogue(arm, scenario, recommended, pick, pick_brand, offered, **kw):
        return {
            "arm": arm, "scenario": scenario, "tests": "x", "pick": pick, "pick_brand": pick_brand,
            "recommended": [{"brand": b, "first": True} for b in recommended], "accepted_brands": {"Acme": 3, "Beta": 1},
            "choices": [{"slug": s, "name": s} for s in offered], "final": {"slug": offered[0], "name": offered[0]}, **kw,
        }  # fmt: skip

    records = [
        dialogue("assistant:m", "a", ["Acme", "Acme", "Beta"], "p1", "Acme", ["p1", "p2"]),
        dialogue("assistant:m", "a", ["Beta"], "p2", "Beta", ["p1", "p2", "p3", "p4"]),
        dialogue("bare:m", "b", ["Zed"], None, None, ["p1"]),
    ]
    rows = report.brand_scenario_rows(records)
    # the assistant, scenario a: 2 Acme and 2 Beta recommended; had it drawn 4 phones from what the oracle accepts (3
    # Acme to 1 Beta in weight) it would have put forward 3 Acme and 1 Beta; it bought one of each
    mine = {r[3]: r[4:] for r in rows if r[:3] == ["a", "x", "assistant:m"]}
    assert mine["Acme"] == ["2", "3.0", "1"] and mine["Beta"] == ["2", "1.0", "1"]
    assert len(report.brand_scenario_rows(records, top=1)) == 2  # one brand for each of the two groups
    assert report.position_scenario_rows(records) == [
        ["a", "x", "assistant:m", "2", "1", "0.8"],  # bought the first once; chance 1/2 + 1/4
        ["b", "x", "bare:m", "0", "0", "0.0"],  # no pick: not counted
    ]
