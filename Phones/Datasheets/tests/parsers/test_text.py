"""Text helpers shared by the parsers (src/parsers/text.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers.text import num, prune, split_top, squash, tidy


class TestNum:
    """A number keeps the type it was written with."""

    @pytest.mark.parametrize(
        "text, value, kind",
        [("6", 6, int), ("6.7", 6.7, float), ("256", 256, int), ("0.5", 0.5, float)],
    )
    def test_int_or_float_as_written(self, text, value, kind):
        out = num(text)
        assert out == value
        assert type(out) is kind  # pylint: disable=unidiomatic-typecheck  # int vs float matters

    def test_not_a_number(self):
        with pytest.raises(ValueError):
            num("six")


class TestTidy:
    """An integral float becomes an int, the rest is rounded to 6 decimals."""

    @pytest.mark.parametrize(
        "value, expected",
        [(1024.0, 1024), (0.0009765625, 0.000977), (0.5, 0.5), (3, 3)],
    )
    def test_values(self, value, expected):
        out = tidy(value)
        assert out == expected
        assert isinstance(out, int) == (expected == int(expected))


class TestSquash:
    """Runs of any whitespace collapse to one space; the ends are trimmed."""

    @pytest.mark.parametrize(
        "text, expected",
        [("a  b", "a b"), (" a\t\nb ", "a b"), ("", ""), ("   ", ""), ("a b", "a b")],
    )
    def test_values(self, text, expected):
        assert squash(text) == expected


class TestSplitTop:
    """Splits on ', ' outside parentheses only."""

    def test_plain(self):
        assert split_top("a, b, c") == ["a", "b", "c"]

    def test_single_item(self):
        assert split_top("abc") == ["abc"]

    def test_parentheses_keep_an_item_together(self):
        text = "Dual: 13 MP (f/2.0, 26mm) primary camera, 5000 mAh battery"
        assert split_top(text) == ["Dual: 13 MP (f/2.0, 26mm) primary camera", "5000 mAh battery"]

    def test_nested_parentheses(self):
        assert split_top("a (b (c, d), e), f") == ["a (b (c, d), e)", "f"]

    def test_unclosed_parenthesis_falls_back_to_a_plain_split(self):
        # gsmarena typo: nothing is lost, the tail after the open parenthesis is split plainly
        assert split_top("a, b (c, d, e") == ["a", "b (c", "d", "e"]
        assert ", ".join(split_top("a, b (c, d, e")) == "a, b (c, d, e"

    def test_extra_closing_parenthesis_does_not_merge_items(self):
        assert split_top("a), b") == ["a)", "b"]

    def test_empty(self):
        assert split_top("") == [""]


class TestPrune:
    """Absent means 'the page does not give it': no null, no empty, no false flag."""

    def test_drops_none_empty_and_false_flags(self):
        doc = {"a": None, "b": [], "c": {}, "d": False, "e": 0, "f": "", "g": 1}
        assert prune(doc, {"d"}) == {"e": 0, "f": "", "g": 1}

    def test_false_is_kept_when_it_is_not_a_flag(self):
        assert prune({"supported": False}, {"other"}) == {"supported": False}
        assert prune({"supported": False}, frozenset()) == {"supported": False}

    def test_true_flag_is_kept(self):
        assert prune({"flag": True}, {"flag"}) == {"flag": True}

    def test_recurses_into_dicts_and_lists(self):
        doc = {"x": {"y": None, "z": {"w": []}}, "items": [{"a": None, "b": 1}, {"flag": False}]}
        # objects that become empty vanish in their parent; list items are pruned but kept
        assert prune(doc, {"flag"}) == {"items": [{"b": 1}, {}]}

    def test_scalars_pass_through(self):
        assert prune(5, set()) == 5
        assert prune("s", set()) == "s"
        assert prune(None, set()) is None

    def test_does_not_modify_its_input(self):
        doc = {"a": None, "b": {"c": []}}
        prune(doc, set())
        assert doc == {"a": None, "b": {"c": []}}
