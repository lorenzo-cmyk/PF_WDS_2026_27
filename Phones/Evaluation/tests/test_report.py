from src.decision import report


def rec(arm, scenario, correct, top1=False, ranked=False, violations=(), cost=0.01, shown=1, shown_right=None):
    return {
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


def test_mcnemar():
    assert report.mcnemar(0, 0) == 1.0
    assert report.mcnemar(5, 0) == 0.0625 and report.mcnemar(0, 5) == 0.0625
    assert report.mcnemar(3, 3) == 1.0
    assert report.fmt_p(0.0004) == "<0.001" and report.fmt_p(0.0625) == "0.062"


def test_summary_rows_put_the_harness_first():
    rows = report.summary_rows(
        [
            rec("bare:m", "s1", False, violations=["no_choice"], cost=None, shown_right=True),
            rec("bare:m", "s2", True, top1=True, ranked=True),
            rec("assistant:m", "s1", True, top1=True, ranked=True, cost=0.03, shown=3),
        ]
    )
    assert [r[0] for r in rows] == ["assistant:m", "bare:m"]
    assert rows[0][2].startswith("100%") and rows[0][3].startswith("100%") and rows[0][4].startswith("100%")
    assert rows[0][7] == "3"
    # the user bought a right phone in half the dialogues, though a right one was shown in both
    assert rows[1][2].startswith("50%") and rows[1][3].startswith("100%") and rows[1][6].startswith("50%")
    assert report.summary_rows([rec("b", "s", False, shown_right=True)])[0][3].startswith("100%")
    assert rows[1][9] == "0.0100" and report.summary_rows([rec("x", "s", True, cost=None)])[0][9] == "-"
    assert report.summary_rows([rec("x", "s", True)])[0][4] == "-"  # nothing ranks: no best phone to report


def test_paired_rows():
    recs = [
        rec("assistant:m", "s1", True),
        rec("assistant:m", "s2", True),
        rec("assistant:m", "s3", False),
        rec("bare:m", "s1", False),
        rec("bare:m", "s2", True),
        rec("bare:m", "s4", True),
    ]
    recs.append({**rec("assistant:m", "s1", False), "repeat": 1})  # a repeat is its own pair
    recs.append({**rec("bare:m", "s1", True), "repeat": 1})
    (row,) = report.paired_rows(recs, "bare:m")
    assert row[:3] == ["assistant:m", "bare:m", "3"] and row[5:7] == ["1", "1"] and row[7] == "1.000"
    assert not report.paired_rows(recs, "nope")


def test_unavailable_is_its_own_column():
    rows = report.summary_rows(
        [rec("bare:m", "s1", False, violations=["unavailable"]), rec("bare:m", "s2", False, violations=["no_choice"])]
    )
    assert rows[0][5].startswith("50%") and rows[0][6].startswith("50%")
