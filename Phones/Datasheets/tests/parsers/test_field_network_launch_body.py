"""Field parsers of the Network, Launch and Body rows (src/parsers/datasheet_fields.py).

Every parser takes a row and returns the value before pruning, so absent parts are None or
empty here. Each case table is: the lines of the cell -> the parsed value."""

import pytest

from src.parsers import datasheet_fields as F

from .datasheet_fixtures import run

DATE_2024 = {"year": 2024, "month": 1, "day": 24}


class TestNetwork:
    """Technology, bands, speed and the plain text rows."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("GSM / HSPA / LTE / 5G", ["GSM", "HSPA", "LTE", "5G"]),
            ("GSM /  / LTE", ["GSM", "LTE"]),
            ("No cellular connectivity", ["No cellular connectivity"]),
            ("", []),
        ],
    )
    def test_technologies(self, text, expected):
        """Split on '/', empty parts dropped."""
        assert run(F.p_technologies, text) == expected

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                "HSDPA 850 / 900 - India",
                {"scope": "India", "standard": "HSDPA", "bands": ["850", "900"]},
            ),
            (
                "1, 3, 78 SA/NSA - A3409",
                {"scope": "A3409", "modes": ["SA", "NSA"], "bands": ["1", "3", "78"]},
            ),
            (
                "GSM 850 / 900 / 1800(DCS)",
                {"scope": None, "standard": "GSM", "bands": ["850", "900", "1800(DCS)"]},
            ),
            (
                "1, 2, 3, 4, 5 - International",
                {"scope": "International", "bands": ["1", "2", "3", "4", "5"]},
            ),
            ("5, 8 mmWave", {"scope": None, "modes": ["mmWave"], "bands": ["5", "8"]}),
            ("SA/NSA", {"scope": None, "modes": ["SA", "NSA"]}),
            ("CDMA2000 1x", {"scope": None, "standard": "CDMA2000 1x"}),
            ("LTE", {"scope": None, "standard": "LTE"}),
            (  # not understood as band numbers: kept whole as the standard
                "CDMA 800 / 1900 & TD-SCDMA",
                {"scope": None, "standard": "CDMA 800 / 1900 & TD-SCDMA"},
            ),
        ],
    )
    def test_band_set(self, line, expected):
        """A band line: standard, band numbers, 5G modes and the market it applies to."""
        assert F.band_set(line) == expected

    def test_bands_one_set_per_line(self):
        """Continuation rows (market variants) are further lines, so further sets."""
        out = run(F.p_bands, ("1, 3 - International", "1, 2 - USA"))
        assert [(s["scope"], s["bands"]) for s in out] == [
            ("International", ["1", "3"]),
            ("USA", ["1", "2"]),
        ]

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "HSPA, LTE (CA), 5G",
                [{"name": "HSPA"}, {"name": "LTE", "detail": "CA"}, {"name": "5G"}],
            ),
            (("A, B", "C"), [{"name": "A"}, {"name": "B"}, {"name": "C"}]),
        ],
    )
    def test_items(self, lines, expected):
        """Comma items of every line, with their parenthesis as the detail."""
        assert run(F.p_items, lines) == expected

    def test_text_and_texts(self):
        """Plain text is the joined lines (None when empty); texts keep one string per line."""
        assert run(F.p_text, ("a", "b")) == "a b"
        assert run(F.p_text, ()) is None
        assert run(F.p_texts, ("a", "b")) == ["a", "b"]


class TestLaunch:
    """Announced and Status."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("2025, February 19", {"date": {"year": 2025, "month": 2, "day": 19}, "notes": None}),
            ("2025, Q1", {"date": {"year": 2025, "quarter": 1}, "notes": None}),
            ("2025", {"date": {"year": 2025}, "notes": None}),
            ("2025, Q1. Exp", {"date": {"year": 2025, "quarter": 1}, "notes": ["Exp"]}),
            ("Not announced yet", {"notes": ["Not announced yet"]}),
        ],
    )
    def test_announced(self, text, expected):
        """A leading date is typed; what is left, or a text with no date, goes to the notes."""
        assert run(F.p_announced, text) == expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "Available. Released 2024, January 24",
                {"state": "available", "released": DATE_2024, "notes": None},
            ),
            (
                "Coming soon. Exp. release 2026, Q1",
                {
                    "state": "coming_soon",
                    "expected_release": {"year": 2026, "quarter": 1},
                    "notes": None,
                },
            ),
            (
                "Rumored. Exp. release 2026",
                {"state": "rumored", "expected_release": {"year": 2026}, "notes": None},
            ),
            ("Cancelled", {"state": "cancelled", "notes": None}),
            ("Discontinued", {"state": "discontinued", "notes": None}),
            ("Available", {"state": "available", "notes": None}),
            (  # a release with no year cannot be typed: kept as written
                "Available. Released February 20",
                {"state": "available", "notes": ["Released February 20"]},
            ),
            ("Available. Something else", {"state": "available", "notes": ["Something else"]}),
            (
                "Available. Released 2024, January 24. Extra",
                {"state": "available", "released": DATE_2024, "notes": ["Extra"]},
            ),
            (  # an unknown first word: no state, the word is kept
                "Foo. Released 2025",
                {"state": None, "released": {"year": 2025}, "notes": ["Foo"]},
            ),
        ],
    )
    def test_status(self, text, expected):
        """The state word, the release dates, and everything else in the notes."""
        assert run(F.p_status, text) == expected


class TestDimensions:
    """Dimensions, in one or several states."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (  # the inch conversion is dropped
                "163.6 x 75.6 x 8.4 mm (6.44 x 2.98 x 0.33 in)",
                [
                    {
                        "state": None,
                        "height_mm": 163.6,
                        "width_mm": 75.6,
                        "thickness_mm": [8.4],
                        "notes": None,
                    }
                ],
            ),
            (
                ("Unfolded: 160 x 140 x 5.2 mm", "Folded: 160 x 70 x 10.1 mm"),
                [
                    {
                        "state": "unfolded",
                        "height_mm": 160,
                        "width_mm": 140,
                        "thickness_mm": [5.2],
                        "notes": None,
                    },
                    {
                        "state": "folded",
                        "height_mm": 160,
                        "width_mm": 70,
                        "thickness_mm": [10.1],
                        "notes": None,
                    },
                ],
            ),
            (
                "160 x 75 x 8.4 or 8.6 mm",
                [
                    {
                        "state": None,
                        "height_mm": 160,
                        "width_mm": 75,
                        "thickness_mm": [8.4, 8.6],
                        "notes": None,
                    }
                ],
            ),
            (
                "160 x 75 x 8.4/8.6/8.8 mm",
                [
                    {
                        "state": None,
                        "height_mm": 160,
                        "width_mm": 75,
                        "thickness_mm": [8.4, 8.6, 8.8],
                        "notes": None,
                    }
                ],
            ),
            ("8.5 mm thickness", [{"thickness_mm": [8.5]}]),
            ("-", []),
            (  # inches alone are a conversion, not a size: left in the notes
                "6.44 x 2.98 x 0.33 in",
                [{"notes": ["6.44 x 2.98 x 0.33 in"]}],
            ),
            (  # a zero is not a size
                "0 x 75 x 8",
                [{"notes": ["0 x 75 x 8"]}],
            ),
            (
                "160 x 75 x 8.4 mm, 44.8 cc (2.73 cu in)",
                [
                    {
                        "state": None,
                        "height_mm": 160,
                        "width_mm": 75,
                        "thickness_mm": [8.4],
                        "notes": ["44.8 cc"],
                    },
                    {"notes": ["(2.73 cu in)"]},
                ],
            ),
            (
                "about 1 x 2 x 3 mm",
                [
                    {
                        "state": None,
                        "height_mm": 1,
                        "width_mm": 2,
                        "thickness_mm": [3],
                        "notes": ["about"],
                    }
                ],
            ),
            ("x", [{"notes": ["x"]}]),
        ],
    )
    def test_dimensions(self, lines, expected):
        """Sizes are typed per state; conversions dropped; what is not a size is kept."""
        assert run(F.p_dimensions, lines) == expected


class TestWeight:
    """Weight, one value per variant."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            ("199 g (7.02 oz)", [{"grams": 199, "scope": None}]),
            (
                "218 g or 225 g (7.69 oz)",
                [{"grams": 218, "scope": None}, {"grams": 225, "scope": None}],
            ),
            ("190 / 195 g", [{"grams": 190, "scope": None}, {"grams": 195, "scope": None}]),
            ("190 g,", [{"grams": 190, "scope": None}]),  # an empty part is skipped
            ("190, 200 g", [{"grams": 190, "scope": None}, {"grams": 200, "scope": None}]),
            ("190 g (glass)", [{"grams": 190, "scope": "glass"}]),
            (
                "190 g (glass) or 200 g (ceramic)",
                [{"grams": 190, "scope": "glass"}, {"grams": 200, "scope": "ceramic"}],
            ),
            ("1,234 g", [{"grams": 1234, "scope": None}]),
            ("190", [{"grams": 190, "scope": None}]),
            ("about 190", [{"notes": ["about 190"]}]),
            ("-", []),
            ((), []),
        ],
    )
    def test_weight(self, lines, expected):
        """Grams per variant, the ounce conversion dropped, a thousands comma removed."""
        assert run(F.p_weight, lines) == expected


class TestBuildAndSim:
    """Build and SIM rows."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "Glass front (Gorilla Glass 5), aluminum frame, glass back",
                [
                    {"part": "front", "material": "Glass", "detail": "Gorilla Glass 5"},
                    {"part": "frame", "material": "aluminum"},
                    {"part": "back", "material": "glass"},
                ],
            ),
            ("Plastic body", [{"part": "body", "material": "Plastic"}]),
            ("Front", [{"part": "front", "material": None}]),
            (
                "Foldable glass (Ceramic) back",
                [{"part": "back", "material": "Foldable glass (Ceramic)"}],
            ),
            (
                "Silicone case, Eco leather back (vegan)",
                [
                    {"part": "case", "material": "Silicone"},
                    {"part": "back", "material": "Eco leather", "detail": "vegan"},
                ],
            ),
            ("Titanium", [{"material": "Titanium"}]),  # no known part word: only the material
        ],
    )
    def test_build(self, text, expected):
        """The last word names the part when it is a known one."""
        assert run(F.p_build, text) == expected

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                "Nano-SIM + eSIM (max 2 at a time; International)",
                {
                    "slots": ["Nano-SIM", "eSIM"],
                    "max_active": 2,
                    "scope": "International",
                    "notes": None,
                },
            ),
            (
                "Nano-SIM + eSIM (max 2 at a time) - INT",
                {"slots": ["Nano-SIM", "eSIM"], "max_active": 2, "scope": "INT", "notes": None},
            ),
            (
                "Nano-SIM (dual stand-by) + eSIM (max 2 at a time)",
                {"slots": ["Nano-SIM", "eSIM"], "max_active": 2, "notes": ["dual stand-by"]},
            ),
            (
                "Dual SIM (Mini-SIM, dual stand-by)",
                {"slots": ["Mini-SIM", "Mini-SIM"], "notes": ["dual stand-by"]},
            ),
            ("Single SIM (Nano-SIM)", {"slots": ["Nano-SIM"], "notes": None}),
            ("Triple SIM (Nano-SIM)", {"slots": ["Nano-SIM"] * 3, "notes": None}),
            ("Nano-SIM - USA", {"slots": ["Nano-SIM"], "scope": "USA", "notes": None}),
            ("Nano-SIM (China only)", {"slots": ["Nano-SIM"], "notes": ["China only"]}),
            (
                "Nano-SIM (X; Y) - Z",  # several unknown remarks: none is a scope, all kept
                {"slots": ["Nano-SIM"], "notes": ["Z", "X", "Y"]},
            ),
            (
                "Dual SIM (GSM, dual stand-by)",
                {"slots": ["Dual SIM"], "scope": "GSM", "notes": ["dual stand-by"]},
            ),
        ],
    )
    def test_sim_option(self, line, expected):
        """Slots, how many are active, the market and the remarks of one SIM option."""
        assert F.sim_option(line) == expected

    def test_sim_options_split_on_or_and_lines(self):
        """' or ' outside parentheses and every line give separate options."""
        out = run(F.p_sim, ("Nano-SIM or eSIM", "Nano-SIM + Nano-SIM - CN"))
        assert [o["slots"] for o in out] == [["Nano-SIM"], ["eSIM"], ["Nano-SIM", "Nano-SIM"]]
        assert out[2]["scope"] == "CN"


class TestBodyOther:
    """The untitled Body row: ingress, drop resistance, MIL-STD, other."""

    @staticmethod
    def body(*lines):
        """p_body_other with the empty defaults filled in, for brevity."""
        return {"ingress": [], "military_standard": [], "other": [], **run(F.p_body_other, lines)}

    def test_ingress_rating(self):
        """An IP rating with its description and the market."""
        out = self.body("IP68 dust tight and water resistant (immersible up to 1.5m for 30 min)")
        assert out["ingress"] == [
            {
                "ratings": ["IP68"],
                "description": "dust tight and water resistant (immersible up to 1.5m for 30 min)",
                "scope": None,
            }
        ]
        out = self.body("IP68/IP69 - USA", "IPX8", "IP68K")
        assert [(i["ratings"], i["scope"]) for i in out["ingress"]] == [
            (["IP68", "IP69"], "USA"),
            (["IPX8"], None),
            (["IP68K"], None),
        ]

    @pytest.mark.parametrize(
        "line, metres",
        [("Drop resistant up to 1.8 m", 1.8), ("Drop resistant up to 2m", 2)],
    )
    def test_drop_resistance(self, line, metres):
        """The first drop resistance is a number of metres."""
        out = self.body(line)
        assert out["drop_resistance_m"] == metres
        assert not out["other"]

    def test_second_drop_resistance_is_kept_as_other(self):
        """Only one value fits the field; the second line stays as a remark."""
        out = self.body("Drop resistant up to 1.8 m", "Drop resistant up to 2 m")
        assert out["drop_resistance_m"] == 1.8
        assert out["other"] == [{"name": "Drop resistant up to 2 m"}]

    @pytest.mark.parametrize(
        "line, standards, other",
        [
            ("MIL-STD-810G compliant", ["MIL-STD-810G"], []),
            ("MIL-STD-810H certified*", ["MIL-STD-810H"], []),
            ("MIL-STD-810G, shock proof", ["MIL-STD-810G"], [{"name": "shock proof"}]),
        ],
    )
    def test_military_standard(self, line, standards, other):
        """The standard is typed; 'compliant' / 'certified' is boilerplate; the rest is kept."""
        out = self.body(line)
        assert out["military_standard"] == standards
        assert out["other"] == other

    def test_anything_else(self):
        """Unknown lines are items of `other`, with their parenthesis as the detail."""
        out = self.body("Armor Aluminum 2", "Gorilla Armor (front)")
        assert out["other"] == [
            {"name": "Armor Aluminum 2"},
            {"name": "Gorilla Armor", "detail": "front"},
        ]
