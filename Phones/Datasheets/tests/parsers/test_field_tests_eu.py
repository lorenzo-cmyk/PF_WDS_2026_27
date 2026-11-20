"""Field parsers of the 'Our Tests' and 'EU LABEL' rows (src/parsers/field_misc.py)."""

import pytest

from src.parsers import field_misc as M

from .datasheet_fixtures import make_row, run

REVIEW = "samsung_galaxy_s24_plus-review-2664p3.php"
POPUP_V2 = "31:14_10:45_17:50_6:56"  # calls, web, video, game: 1/(.2/1874+.3/645+.3/1070+.2/416)
SCORE_V2 = "12:30h"


def bench(name, score, unit=None, version=None):
    """The expected benchmark."""
    return {"name": name, "score": score, "unit": unit, "version": version}


class TestBenchmarks:
    """Our Tests > Performance."""

    def test_several_scores_per_benchmark(self):
        """A stray line break before '(v10)' belongs to the score before it."""
        out = run(
            M.p_benchmarks,
            (
                "AnTuTu: 1290977 (v9), 1774819",
                "(v10)",
                "GeekBench: 5987 (v5), 6926 (v6)",
                "3DMark: 4365 (Wild Life Extreme)",
            ),
        )
        assert out == {
            "performance": [
                bench("AnTuTu", 1290977, version="v9"),
                bench("AnTuTu", 1774819, version="v10"),
                bench("GeekBench", 5987, version="v5"),
                bench("GeekBench", 6926, version="v6"),
                bench("3DMark", 4365, version="Wild Life Extreme"),
            ],
            "performance_notes": [],
        }

    @pytest.mark.parametrize(
        "line, performance, notes",
        [
            (
                "GFXBench: 17fps (ES 3.1 onscreen)",
                [bench("GFXBench", 17, "fps", "ES 3.1 onscreen")],
                [],
            ),
            ("AnTuTu: 1401105 (v10)", [bench("AnTuTu", 1401105, version="v10")], []),
            ("AnTuTu: 100 fps", [bench("AnTuTu", 100, "fps")], []),
            ("foo", [], ["foo"]),  # no ':'
            ("AnTuTu:", [], ["AnTuTu:"]),  # nothing after it
            ("AnTuTu: ,", [], ["AnTuTu: ,"]),
            ("AnTuTu: abc", [], ["AnTuTu: abc"]),
            ("(v10)", [], ["(v10)"]),  # a version with nothing before it
            # the scores before the part that is not one are kept, the line is also reported
            ("AnTuTu: 100, abc", [bench("AnTuTu", 100)], ["AnTuTu: 100, abc"]),
        ],
    )
    def test_lines(self, line, performance, notes):
        """What is not 'name: score (version)' goes to the notes, which become warnings."""
        out = run(M.p_benchmarks, line)
        assert out == {"performance": performance, "performance_notes": notes}


class TestTestDisplayAndLoudspeaker:
    """Our Tests > Display and Loudspeaker."""

    @pytest.mark.parametrize(
        "text, nits, notes",
        [
            ("799 nits max brightness (measured)", 799, []),  # nothing else in the cell
            (
                "1822:1 contrast ratio, 534 nits max brightness (measured)",
                534,
                ["1822:1 contrast ratio, 534 nits max brightness (measured)"],
            ),
            (
                "Maximum brightness: 1228nits (measured)",
                1228,
                ["Maximum brightness: 1228nits (measured)"],
            ),
            ("foo", None, ["foo"]),
        ],
    )
    def test_display(self, text, nits, notes):
        """The measured brightness is typed; any other text is kept in the notes."""
        out = run(M.p_test_display, text)
        assert out == {"display_nits": nits, "links": [], "notes": notes}

    def test_display_links(self):
        """The cell's link is a PageLink; a link to another site is dropped and reported."""
        row = make_row(
            "1452 nits max brightness (measured)",
            links=[
                (f"{REVIEW}#dt", "1452 nits max brightness (measured)"),
                ("https://example.com/a", "b"),
            ],
        )
        out = M.p_test_display(row)
        assert out["links"] == [
            {"path": f"{REVIEW}#dt", "text": "1452 nits max brightness (measured)"}
        ]
        assert row.dropped == ["https://example.com/a"]

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "-25.7 LUFS (Very good)",
                {"loudspeaker_lufs": -25.7, "loudspeaker_rating": "Very good", "links": []},
            ),
            ("-25.7 LUFS", {"loudspeaker_lufs": -25.7, "loudspeaker_rating": None, "links": []}),
            (
                "-1 LUFS (a (b))",
                {"loudspeaker_lufs": -1, "loudspeaker_rating": "a (b)", "links": []},
            ),
            ("foo", {"links": [], "notes": ["foo"]}),
        ],
    )
    def test_loudspeaker(self, text, expected):
        """LUFS and the rating; anything else in the notes."""
        assert run(M.p_test_loudspeaker, text) == expected

    def test_loudspeaker_link(self):
        """The link of the cell is kept with the value."""
        row = make_row("-25.0 LUFS (Very good)", links=[(f"{REVIEW}#lt", "-25.0 LUFS (Very good)")])
        assert M.p_test_loudspeaker(row)["links"] == [
            {"path": f"{REVIEW}#lt", "text": "-25.0 LUFS (Very good)"}
        ]

    def test_links_helper(self):
        """Links keep their query; an empty text is None; other sites are reported."""
        row = make_row(
            links=[
                ("piccmp.php3?idType=4&idPhone1=12772&nSuggest=1", "Photo"),
                ("vidcmp.php3?a", ""),
                ("https://example.com/x.php", "x"),
            ]
        )
        assert M.links(row) == [
            {"path": "piccmp.php3?idType=4&idPhone1=12772&nSuggest=1", "text": "Photo"},
            {"path": "vidcmp.php3?a", "text": None},
        ]
        assert row.dropped == ["https://example.com/x.php"]


class TestMinutes:
    """The h:mm popup values as minutes."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("11:53", 713),
            ("123:59", 7439),
            (" 2:05 ", 125),
            ("0:00", 0),
            ("1:60", 0),
            ("abc", 0),
            ("5", 0),
        ],
    )
    def test_minutes(self, text, expected):
        """h:mm is minutes; anything else (and zero) is 0, which the formula cannot use."""
        assert M.minutes(text) == expected


class TestBatteryTest:
    """Our Tests > Battery (the v2 test has popup values, the old one does not)."""

    def test_v2_with_matching_score(self):
        """The popup values are typed and the score matches the formula: no warning."""
        row = make_row(
            f"Active use score {SCORE_V2}",
            attrs={"data-battery2": POPUP_V2},
            links=[(f"{REVIEW}#bt", "x")],
        )
        assert M.p_test_battery(row) == {
            "score": SCORE_V2,
            "calls": "31:14",
            "web": "10:45",
            "video": "17:50",
            "game": "6:56",
            "review": {"path": f"{REVIEW}#bt"},
        }

    def test_v2_score_that_does_not_match(self):
        """A shown score that is more than a minute off the formula is warned about."""
        row = make_row("Active use score 11:00h", attrs={"data-battery2": POPUP_V2})
        out = M.p_test_battery(row)
        assert out["score"] == "11:00h"
        assert out["warning"] == "score 11:00h does not match the popup values (750 min)"

    def test_score_one_minute_off_is_accepted(self):
        """Rounding: the shown score may differ by a minute."""
        row = make_row("Active use score 12:31h", attrs={"data-battery2": POPUP_V2})
        assert "warning" not in M.p_test_battery(row)

    def test_tested_capacity(self):
        """A fifth value is the capacity of the tested version."""
        row = make_row(f"Active use score {SCORE_V2}", attrs={"data-battery2": POPUP_V2 + "_5000"})
        out = M.p_test_battery(row)
        assert out["tested_mah"] == 5000
        assert out["calls"] == "31:14" and "warning" not in out

    def test_old_test_has_no_popup(self):
        """'Endurance rating 117h' is just the score."""
        assert M.p_test_battery(make_row("Endurance rating 117h")) == {"score": "117h"}
        row = make_row("Endurance rating 117h", attrs={"data-battery": "abc"})
        assert M.p_test_battery(row) == {
            "score": "117h",
            "warning": "unexpected popup values 'abc'",
        }

    @pytest.mark.parametrize(
        "attr",
        [
            "0:00_10:45_17:50_6:56",  # a zero cannot be used in the formula
            "31:14_10:45_17:50_6:56_x",  # the fifth value is not a capacity
            "1_2_3_4",
            "31:14_10:45",
        ],
    )
    def test_unexpected_popup_values(self, attr):
        """Values that do not fit the v2 pattern are warned about, none are typed."""
        out = M.p_test_battery(
            make_row(f"Active use score {SCORE_V2}", attrs={"data-battery2": attr})
        )
        assert out["warning"] == f"unexpected popup values {attr!r}"
        assert "calls" not in out

    def test_capacity_alone(self):
        """A single number is only the tested capacity."""
        out = M.p_test_battery(
            make_row(f"Active use score {SCORE_V2}", attrs={"data-battery2": "5000"})
        )
        assert out == {"score": SCORE_V2, "tested_mah": 5000}

    def test_score_not_in_h_mm_form_is_not_checked(self):
        """A score that is not 'h:mm' cannot be compared with the formula."""
        row = make_row("Active use score 12h", attrs={"data-battery2": POPUP_V2})
        assert "warning" not in M.p_test_battery(row)

    def test_other_text_is_the_score(self):
        """A text that is neither wording is kept whole as the score."""
        assert M.p_test_battery(make_row("weird"))["score"] == "weird"

    def test_old_attribute_name(self):
        """data-battery (v1) is read when data-battery2 is absent."""
        row = make_row(f"Active use score {SCORE_V2}", attrs={"data-battery": POPUP_V2})
        assert M.p_test_battery(row)["web"] == "10:45"

    def test_review_link_of_another_site_is_dropped(self):
        """Only a gsmarena page is kept as the review; the other is reported."""
        row = make_row("Endurance rating 117h", links=[("https://x.com/y", "")])
        assert "review" not in M.p_test_battery(row)
        assert row.dropped == ["https://x.com/y"]


class TestEuLabel:
    """EU LABEL rows."""

    @pytest.mark.parametrize(
        "label, text, expected",
        [
            ("Energy", "Class A", {"energy_class": "A"}),
            ("Energy", "Class G (12 falls)", {"energy_class": "G", "free_fall_falls": 12}),
            ("Free fall", "Class B (45 falls)", {"free_fall_class": "B", "free_fall_falls": 45}),
            ("Repairability", "Class C", {"repairability_class": "C"}),
            (
                "Battery",
                "1:23h endurance, 1000 cycles",
                {"battery_endurance": "1:23", "battery_cycles": 1000},
            ),
            (
                "Battery",
                "123:45h endurance, 2000 cycles",
                {"battery_endurance": "123:45", "battery_cycles": 2000},
            ),
        ],
    )
    def test_labels(self, label, text, expected):
        """The class letter, the number of falls, the endurance and the cycles."""
        assert run(M.p_eu, text, label=label) == expected

    @pytest.mark.parametrize(
        "label, text",
        [
            ("Energy", "foo"),
            ("Energy", "Class H"),
            ("Battery", "foo"),
            ("Free fall", "Class B (x falls)"),
        ],
    )
    def test_not_understood_is_none(self, label, text):
        """None is what makes the page parser warn 'not parsed'."""
        assert run(M.p_eu, text, label=label) is None
