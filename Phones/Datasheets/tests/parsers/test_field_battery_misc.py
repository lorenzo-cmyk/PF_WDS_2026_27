"""Field parsers of the Battery and Misc rows (src/parsers/field_misc.py)."""

import pytest

from src.parsers import field_misc as M

from .datasheet_fixtures import make_row, run


def battery(mah=None, chemistry=None, scope=None, notes=(), **extra):
    """The expected battery type."""
    out = {"notes": list(notes), "scope": scope, "chemistry": chemistry}
    if mah is not None:
        out["mah"] = mah
    return {**out, **extra}


class TestBatteryType:
    """Battery > Type."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            ("Si/C Li-Po 5000 mAh, removable", [battery(5000, "Si/C Li-Po", removable=True)]),
            ("Li-Ion 3000 mAh", [battery(3000, "Li-Ion")]),
            ("4000 mAh battery", [battery(4000)]),
            ("1500", [battery(1500)]),  # the unit may be missing
            ("Li-Po", [battery(chemistry="Li-Po")]),
            ("Li-Ion 3000 mAh, non-removable", [battery(3000, "Li-Ion", notes=["non-removable"])]),
            (
                "Li-Po 5000 mAh, user-replaceable",
                [battery(5000, "Li-Po", notes=["user-replaceable"], removable=True)],
            ),
            (
                "Li-Po 5000 mAh, 4000 mAh",
                [battery(5000, "Li-Po", notes=["4000 mAh"])],
            ),  # one capacity only
            ("5000 mAh - India", [battery(5000, scope="India")]),
            ("Li-Po 5000 mAh (typical)", [battery(5000, "Li-Po", scope="typical")]),
            ("Li-Po 5000 mAh (Europe) - China", [battery(5000, "Li-Po", scope="Europe; China")]),
            (
                "7500 mAh (Europe); 8300 mAh (LATAM)",
                [battery(7500, scope="Europe"), battery(8300, scope="LATAM")],
            ),
            (
                "Li-Po 4500 mAh or Li-Ion 4400 mAh",
                [battery(4500, "Li-Po"), battery(4400, "Li-Ion")],
            ),
            # the alternatives of one 'or' share the chemistry the first one names...
            (
                "Si/C Li-Ion 5300 mAh or 6510 mAh",
                [battery(5300, "Si/C Li-Ion"), battery(6510, "Si/C Li-Ion")],
            ),
            (
                "Si/C Li-Ion 6700 mAh (International) or 6000 mAh (Europe)",
                [
                    battery(6700, "Si/C Li-Ion", scope="International"),
                    battery(6000, "Si/C Li-Ion", scope="Europe"),
                ],
            ),
            # ...one that names its own keeps it, and nothing is read backwards or across ';'
            ("5200 mAh or Li-Po 7000 mAh", [battery(5200), battery(7000, "Li-Po")]),
            (
                "Si/C Li-Ion 7100 mAh (Global); 6270 mAh (Europe)",
                [battery(7100, "Si/C Li-Ion", scope="Global"), battery(6270, scope="Europe")],
            ),
            # two chemistries in one item: the one that is not kept stays in the notes
            ("Li-Ion, Li-Po 3000 mAh", [battery(3000, "Li-Po", notes=["Li-Ion"])]),
            ("Li-Ion, 3000 mAh", [battery(3000, "Li-Ion")]),
        ],
    )
    def test_battery_type(self, lines, expected):
        """Capacity, chemistry, removable flag, scope per variant; remarks in the notes."""
        assert run(M.p_battery_type, lines) == expected

    def test_market_dependent_header_is_not_a_variant(self):
        """'Market-dependent versions:' is a heading of the next lines, not a battery."""
        assert not run(M.p_battery_type, "Market-dependent versions:")
        out = run(M.p_battery_type, ("market dependent versions:", "Li-Po 5000 mAh"))
        assert out == [battery(5000, "Li-Po")]


class TestCharging:
    """Battery > Charging, one method per line."""

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                "80W wired, PD3.0, 50% in 26 min",
                {
                    "method": "wired",
                    "watts": 80,
                    "standards": ["PD3.0"],
                    "times": ["50% in 26 min"],
                },
            ),
            (
                "25W wireless MagSafe/Qi2",
                {"method": "wireless", "watts": 25, "standards": ["MagSafe/Qi2"]},
            ),
            ("30W wired - India", {"method": "wired", "watts": 30, "scope": "India"}),
            ("15W reverse wireless", {"method": "reverse wireless", "watts": 15}),
            ("reverse wired", {"method": "reverse wired", "watts": None}),
            ("5W reverse", {"method": "reverse unspecified", "watts": 5}),
            ("wired", {"method": "wired", "watts": None}),
            ("80W wired charging", {"method": "wired", "watts": 80}),
            ("10W or 15W wired", {"method": "wired", "watts": 10, "other": ["or 15W"]}),
            ("10/15W wireless", {"method": "wireless", "watts": 10, "other": ["/15W"]}),
            (
                "67W wired (PD 3.0), 100% in 44 min (advertised)",
                {
                    "method": "wired",
                    "watts": 67,
                    "standards": ["PD 3.0"],
                    "times": ["100% in 44 min (advertised)"],
                },
            ),
            (
                "50W wireless, 100% in 1 hr, Qi",
                {"method": "wireless", "watts": 50, "standards": ["Qi"], "times": ["100% in 1 hr"]},
            ),
            (  # a time that is not in minutes / hours is only an unrecognized item
                "65W wired, 50% in 15.5 minutes, PPS, SuperVOOC/PD",
                {
                    "method": "wired",
                    "watts": 65,
                    "standards": ["PPS", "SuperVOOC/PD"],
                    "other": ["50% in 15.5 minutes"],
                },
            ),
            ("100W wired, extra", {"method": "wired", "watts": 100, "other": ["extra"]}),
            ("Wired, 5V/2A", {"method": "wired", "watts": None, "other": ["5V/2A"]}),
        ],
    )
    def test_method_line(self, line, expected):
        """Method, power, standards, charge times, leftovers and market of one line."""
        empty = {"scope": None, "standards": [], "times": [], "other": []}
        assert M.charging_line(line) == {**empty, **expected}

    @pytest.mark.parametrize(
        "line, standards, times, other",
        [
            ("Quick Charge 4+", ["Quick Charge 4+"], [], []),
            ("MagCharge", ["MagCharge"], [], []),
            ("18W, PD", ["PD"], [], ["18W"]),
            ("50% in 30 hours", [], ["50% in 30 hours"], []),
            ("Compatible with a charging cradle", [], [], ["Compatible with a charging cradle"]),
        ],
    )
    def test_line_without_a_method(self, line, standards, times, other):
        """With no method word the method is 'other'; standards and times are still typed."""
        out = M.charging_line(line)
        assert out["method"] == "other"
        assert (out["standards"], out["times"], out["other"]) == (standards, times, other)

    def test_charging_rows(self):
        """A charging line is kept; one that says nothing about charging is a note."""
        out = run(
            M.p_charging,
            ("80W wired, PD3.0", "Quick Charge 4+", "Compatible with a charging cradle"),
        )
        assert [c["method"] for c in out["charging"]] == ["wired", "other"]
        assert out["notes"] == ["Compatible with a charging cradle"]
        assert out["bypass_charging"] is False

    def test_a_line_of_separators_is_a_note_not_a_crash(self):
        """A stray ',' line between the others: kept as a note, the other methods are read."""
        out = run(M.p_charging, ("80W wired", ",", "15W wireless"))
        assert [c["method"] for c in out["charging"]] == ["wired", "wireless"]
        assert out["notes"] == [","]

    def test_bypass_charging_is_a_flag(self):
        """'Bypass charging' is the flag; a longer line is also kept as a note."""
        out = run(M.p_charging, ("Bypass charging", "Bypass charging 2.0 (up to 20W)"))
        assert out == {
            "charging": [],
            "bypass_charging": True,
            "notes": ["Bypass charging 2.0 (up to 20W)"],
        }


class TestMiscRows:
    """Misc > Colors / Models / SAR / Price."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (("Black, Blue", "Green, "), ["Black", "Blue", "Green"]),
            ("A (x, y), B", ["A (x, y)", "B"]),
            ((), []),
        ],
    )
    def test_list(self, lines, expected):
        """Comma items of every line; a trailing comma is dropped."""
        assert run(M.p_list, lines) == expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("1.19 W/kg (head) 1.20 W/kg (body)", {"head_w_kg": 1.19, "body_w_kg": 1.2}),
            ("0.98 W/kg (head)", {"head_w_kg": 0.98}),
            ("N/A", {"notes": ["N/A"]}),
            ("1.19 W/kg (head) extra", {"head_w_kg": 1.19, "notes": ["extra"]}),
            # separators left between the values are not notes
            ("1.19 W/kg (body), 0.5 W/kg (head)", {"body_w_kg": 1.19, "head_w_kg": 0.5}),
        ],
    )
    def test_sar(self, text, expected):
        """Head and body values are numbers; the rest is a note."""
        assert run(M.p_sar, text) == expected

    @pytest.mark.parametrize(
        "text, amounts, notes",
        [
            ("About 150 EUR", [{"currency": "EUR", "amount": 150, "approximate": True}], []),
            (
                "About 1,150.50 EUR",
                [{"currency": "EUR", "amount": 1150.5, "approximate": True}],
                [],
            ),
            (
                "$ 374.58 / £ 383.00 / € 475.70",
                [
                    {"currency": "USD", "amount": 374.58},
                    {"currency": "GBP", "amount": 383.0},
                    {"currency": "EUR", "amount": 475.7},
                ],
                [],
            ),
            ("$374.58", [{"currency": "USD", "amount": 374.58}], []),
            (
                "C$ 600 / A$ 700 / ₹ 24,999",
                [
                    {"currency": "CAD", "amount": 600},
                    {"currency": "AUD", "amount": 700},
                    {"currency": "INR", "amount": 24999},
                ],
                [],
            ),
            ("$ 374 / foo", [{"currency": "USD", "amount": 374}], ["foo"]),
            ("¥ 3000", [], ["¥ 3000"]),  # yen and yuan share a sign: not guessed
            ("About 150 €", [], ["About 150 €"]),
        ],
    )
    def test_price_amounts(self, text, amounts, notes):
        """Amounts per currency; the yen sign and unknown shapes stay in the notes."""
        out = run(M.p_price, text)
        assert out["amounts"] == amounts
        assert out["notes"] == notes
        assert out["page"] is None

    def test_price_page_link(self):
        """The link to the price page is kept as a path."""
        row = make_row("$ 5", links=[("samsung-price-123.php", "Prices")])
        assert M.p_price(row)["page"] == "samsung-price-123.php"
        assert not row.dropped

    def test_price_page_of_another_site_is_dropped(self):
        """A '-price-' link to another site is not kept, and is reported to the caller."""
        row = make_row("$ 5", links=[("https://other.com/x-price-1.php", "Prices")])
        assert M.p_price(row)["page"] is None
        assert row.dropped == ["https://other.com/x-price-1.php"]

    def test_other_links_are_not_price_pages(self):
        """Only a link with '-price-' in it is the price page."""
        row = make_row("$ 5", links=[("x-review-1.php", "Review")])
        assert M.p_price(row)["page"] is None
        assert not row.dropped
