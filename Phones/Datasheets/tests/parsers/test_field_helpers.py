"""Shared helpers of the field parsers (src/parsers/field_helpers.py)."""

import pytest

from src.parsers import field_helpers as H


class TestNumber:
    """Numbers keep the type they were written with; thousands separators go."""

    @pytest.mark.parametrize(
        "text, value, kind",
        [("1,000", 1000, int), ("6.70", 6.7, float), ("6", 6, int), ("1,234.5", 1234.5, float)],
    )
    def test_n(self, text, value, kind):
        """'1,000' -> 1000, '6.70' -> 6.7."""
        out = H.n(text)
        assert out == value
        assert type(out) is kind  # pylint: disable=unidiomatic-typecheck  # int vs float matters


class TestSplitOutside:
    """Split on a regex, but never inside parentheses."""

    @pytest.mark.parametrize(
        "text, pattern, expected",
        [
            ("A (x/y) / B", r"\s*/\s*", ["A (x/y)", "B"]),
            ("A / B (c / d) / C", r"\s*/\s*", ["A", "B (c / d)", "C"]),
            ("A (x / B", r"\s*/\s*", ["A (x / B"]),  # unclosed: everything after it is inside
            ("a) / b", r"\s*/\s*", ["a)", "b"]),  # a stray ')' does not go below depth 0
            ("", r"/", [""]),
            ("a/b", r"x*", ["a/b"]),  # a pattern matching the empty string never splits
            ("a; b;c", r"\s*;\s*", ["a", "b", "c"]),
        ],
    )
    def test_split(self, text, pattern, expected):
        """Top-level matches split; parentheses protect their content."""
        assert H.split_outside(text, pattern) == expected


class TestItemsOf:
    """Top-level comma items, trimmed, no empty items."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("A, B", ["A", "B"]),
            ("A (x, y), B", ["A (x, y)", "B"]),
            ("PDAF, ", ["PDAF"]),
            ("Black, ", ["Black"]),
            ("", []),
            (", ,", []),
        ],
    )
    def test_comma(self, text, expected):
        """Plain comma lists."""
        assert H.items_of(text) == expected

    def test_custom_separator_is_a_comma_too(self):
        """A custom separator (regex) splits outside parentheses and keeps the rest."""
        assert H.items_of("A / B (c / d)", r"\s*/\s*") == ["A", "B (c / d)"]
        assert H.items_of("a; b (c; d), e", r"\s*;\s*") == ["a", "b (c; d)", "e"]


class TestItem:
    """'name (detail)' pairs."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "Fingerprint (under display, optical)",
                {"name": "Fingerprint", "detail": "under display, optical"},
            ),
            (
                "Glass front (Gorilla Glass 2) (folded)",
                {"name": "Glass front", "detail": "Gorilla Glass 2; folded"},
            ),
            ("plain", {"name": "plain"}),
            ("(x)", {"name": "(x)"}),  # nothing before the parenthesis: it is the name
            ("abc (x", {"name": "abc (x"}),  # unclosed
            ("abc )", {"name": "abc )"}),  # unopened
            ("a (b) c", {"name": "a (b) c"}),  # the parenthesis is not at the end
        ],
    )
    def test_item(self, text, expected):
        """Trailing parentheses become the detail; anything else stays the name."""
        assert H.item(text) == expected


class TestScoped:
    """' - scope' at the end, outside parentheses."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("x - International", ("x", "International")),
            ("PDAF (10cm - ∞)", ("PDAF (10cm - ∞)", None)),
            ("- x", ("- x", None)),
            ("x - ", ("x - ", None)),
            ("a - b - c", ("a - b", "c")),  # the last one
            ("a (b - c) - d", ("a (b - c)", "d")),
            ("no scope", ("no scope", None)),
            ("f/1.6 - 2.4", ("f/1.6 - 2.4", None)),  # a numeric range is not a scope
            ("f/1.6 - f/2.4", ("f/1.6 - f/2.4", None)),
            ("50 MP, f/1.6 - 2.4, 24mm", ("50 MP, f/1.6 - 2.4, 24mm", None)),
            ("50 MP, f/1.6 - 5G version", ("50 MP, f/1.6", "5G version")),
            ("12 MP, f/1.8 - 2.4 - Global", ("12 MP, f/1.8 - 2.4", "Global")),
            ("2.4 - 3", ("2.4", "3")),  # no f-number before it: still a scope
        ],
    )
    def test_scoped(self, text, expected):
        """The last ' - ' outside parentheses cuts the scope off."""
        assert H.scoped(text) == expected


class TestDate:
    """Leading partial dates."""

    @pytest.mark.parametrize(
        "text, date, rest",
        [
            ("2025, February 19", {"year": 2025, "month": 2, "day": 19}, ""),
            ("2025, Q1", {"year": 2025, "quarter": 1}, ""),
            ("2025", {"year": 2025}, ""),
            ("2025, February", {"year": 2025, "month": 2}, ""),
            ("2024, February 29", {"year": 2024, "month": 2, "day": 29}, ""),
            ("2025, March 3. More", {"year": 2025, "month": 3, "day": 3}, "More"),
        ],
    )
    def test_dates(self, text, date, rest):
        """Year, then quarter or month and day; what follows is returned."""
        assert H.date(text) == (date, rest)

    @pytest.mark.parametrize(
        "text",
        [
            "2025, Foo 3",
            "2025, February 30",
            "2025, February 0",
            "2025, February 29",
            "20255",
            "abc",
            "",
        ],
    )
    def test_not_a_date(self, text):
        """Unknown month, impossible day, a longer number, no year: not a date, text untouched."""
        assert H.date(text) == (None, text)


class TestSmallHelpers:
    """presence, split_or, size."""

    @pytest.mark.parametrize(
        "word, expected",
        [("Yes", True), (" no ", False), ("YES", True), ("maybe", None), ("", None)],
    )
    def test_presence(self, word, expected):
        """Yes / No, case and spaces ignored; anything else is None."""
        assert H.presence(word) is expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("A (x or y) or B", ["A (x or y)", "B"]),
            ("A", ["A"]),
            ("A or B or C", ["A", "B", "C"]),
            ("Nano-SIM or eSIM (a or b)", ["Nano-SIM", "eSIM (a or b)"]),
        ],
    )
    def test_split_or(self, text, expected):
        """' or ' outside parentheses separates alternatives."""
        assert H.split_or(text) == expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("256GB", {"amount": 256, "unit": "GB"}),
            ("1.5 TB", {"amount": 1.5, "unit": "TB"}),
            ("64 MB", {"amount": 64, "unit": "MB"}),
            ("8 gb", None),
            ("256", None),
            ("10 PB", None),
        ],
    )
    def test_size(self, text, expected):
        """A number and a KB/MB/GB/TB unit."""
        assert H.size(text) == expected


class TestPagePath:
    """Links to gsmarena pages become the path the models want."""

    @pytest.mark.parametrize(
        "href, expected",
        [
            ("x.php", "x.php"),
            ("https://www.gsmarena.com/x.php", "x.php"),
            ("http://www.gsmarena.com/x.php3", "x.php3"),
            ("//www.gsmarena.com/x.php", "x.php"),
            ("/x.php", "x.php"),
            ("x.php3?a=b#c", "x.php3?a=b#c"),
            ("  x.php ", "x.php"),
            ("samsung-review-2664p3.php#dt", "samsung-review-2664p3.php#dt"),
        ],
    )
    def test_gsmarena_pages(self, href, expected):
        """Absolute, http, protocol-relative, root-relative and bare links are accepted."""
        assert H.page_path(href) == expected

    @pytest.mark.parametrize(
        "href",
        [
            "https://other.com/x.php",
            "sub/x.php",
            "x.html",
            "https://www.gsmarena.com/",
            "https://www.gsmarena.com/dir/x.php",
            "",
            "#",
        ],
    )
    def test_not_kept(self, href):
        """Another site, a subdirectory or a non-.php page gives None."""
        assert H.page_path(href) is None
