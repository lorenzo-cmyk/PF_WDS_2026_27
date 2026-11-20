"""The rules around the field parsers in datasheets.py: the field table, put(), the token check,
the note above the table, the picture and the by-products that finish() moves into place."""

import pytest

from src.parsers import datasheets as D

from .datasheet_fixtures import make_row

PIC = "https://fdn2.gsmarena.com/vv/bigpic/acme-one.jpg"


class TestFieldTable:
    """FIELDS: (section, label) -> (path in the document, parser)."""

    def test_every_entry_is_a_dotted_path_and_a_callable(self):
        """Every row kind has a path and a parser."""
        for (section, label), (path, parser) in D.FIELDS.items():
            assert section and isinstance(label, str)
            assert all(path.split(".")), (section, label)
            assert callable(parser)

    @pytest.mark.parametrize(
        "section, key",
        [
            ("Main Camera", "main_camera"),
            ("Camera", "main_camera"),
            ("Selfie camera", "selfie_camera"),
        ],
    )
    def test_camera_rows_exist_for_every_count_label(self, section, key):
        """A camera row may be labelled by the number of modules, or be untitled."""
        for label in ("", "No", "Single", "Dual", "Triple", "Quad", "Penta"):
            assert D.FIELDS[(section, label)] == (key, D.C.p_camera_modules)
        assert D.FIELDS[(section, "Features")][0] == f"{key}.features"
        assert D.FIELDS[(section, "Video")] == (key, D.C.p_video)

    def test_untitled_rows_are_separate_fields_per_section(self):
        """The same untitled label means a different thing in every section."""
        assert D.FIELDS[("Body", "")][0] == "body"
        assert D.FIELDS[("Memory", "")][0] == "memory.storage_type"
        assert D.FIELDS[("Sound", "")][0] == "sound.other"
        assert D.FIELDS[("Features", "")][0] == "features.other"

    def test_flags_are_the_prunable_booleans(self):
        """A flag that is false is dropped by pruning; these are the ones the parsers emit."""
        assert {"approximate", "footnote", "ois", "bypass_charging", "pwm"} <= D.FLAGS


class TestPut:
    """put(): set a value at a path; merge sections; report the values it replaces."""

    def test_creates_the_path(self):
        """Missing sections are created on the way."""
        doc = {}
        assert not D.put(doc, "network.speed", [1])
        assert doc == {"network": {"speed": [1]}}

    def test_same_value_is_not_a_replacement(self):
        """Setting the same value twice is fine."""
        doc = {"a": {"b": 1}}
        assert not D.put(doc, "a.b", 1)

    def test_scalar_replacement_is_reported(self):
        """A different scalar replaces the old one, and its name is returned."""
        doc = {"a": {"b": 1}}
        assert D.put(doc, "a.b", 2) == ["b"]
        assert doc == {"a": {"b": 2}}

    def test_lists_are_concatenated(self):
        """Several untitled rows of the same kind add up."""
        doc = {"a": {"b": [1]}}
        assert not D.put(doc, "a.b", [2])
        assert doc == {"a": {"b": [1, 2]}}

    def test_dict_is_merged_into_the_section(self):
        """A dict at a section path adds its keys: None never replaces, lists add up."""
        doc = {"a": {"b": [1], "c": 1, "d": 5}}
        replaced = D.put(doc, "a", {"b": [2], "c": 2, "d": None, "e": 3})
        assert replaced == ["c"]
        assert doc == {"a": {"b": [1, 2], "c": 2, "d": 5, "e": 3}}

    def test_dict_into_an_empty_slot(self):
        """With nothing there yet the dict is simply set."""
        doc = {}
        assert not D.put(doc, "a", {"k": 1})
        assert doc == {"a": {"k": 1}}

    def test_dict_list_over_a_non_list_is_a_replacement(self):
        """A list value merged over a scalar replaces it (reported)."""
        doc = {"a": {"b": 1}}
        assert D.put(doc, "a", {"b": [2]}) == ["b"]
        assert doc == {"a": {"b": [2]}}


class TestTokens:
    """The token check: words and numbers of a cell against those of the parsed value."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("1,000", "1000"),
            ("8.40", "8.4"),
            ("8.4", "8.4"),
            ("6", "6"),
            ("1,5", "1.5"),
            ("1.2.3", "1.2.3"),
            ("1,2,3", "1,2,3"),
            ("ABC", "abc"),
            ("1,234.5", "1234.5"),
        ],
    )
    def test_norm_token(self, text, expected):
        """Thousands separators and trailing zeros do not matter; words are lowercased."""
        assert D.norm_token(text) == expected

    def test_tokens_of_a_json_value(self):
        """Numbers, strings, lists and dicts count; a true flag counts by its key; false and
        None do not; the sign of a number does not."""
        value = {"a": True, "b": [1, 2.5, "Foo 3"], "c": False, "d": -4, "e": None}
        assert D.tokens(value) == {"a": 1, "1": 1, "2.5": 1, "foo": 1, "3": 1, "4": 1}

    def test_tokens_of_a_string(self):
        """Words split on punctuation; numbers keep their separators until normalised."""
        assert D.tokens("1,000 mAh 8.40 Wi-Fi") == {"1000": 1, "mah": 1, "8.4": 1, "wi": 1, "fi": 1}


class TestLostTokens:
    """lost_tokens(): what of a cell is missing from what was parsed."""

    @pytest.mark.parametrize(
        "lines, parsed, lost",
        [
            # the inch conversion and the ounces are dropped on purpose
            (
                ["163.6 x 75.6 x 8.4 mm (6.44 x 2.98 x 0.33 in)"],
                {"h": 163.6, "w": 75.6, "t": [8.4]},
                [],
            ),
            (["199 g (7.02 oz)"], {"grams": 199}, []),
            (
                ["Available. Released 2024, January 24"],
                {"state": "available", "released": {"year": 2024, "month": 1, "day": 24}},
                [],
            ),
            (["1,000 mAh"], {"mah": 1000}, []),
            (["Wi-Fi 802.11 ax"], {"standards": ["ax"]}, []),
            (["Upgradable to Android 16"], {"upgradable_to": "Android 16"}, []),
            (["up to 4 major Android upgrades"], {"major_upgrades": 4}, []),
            # nothing was parsed from the words and numbers of the cell: they are all lost
            (["foo 3 bar"], {"x": "foo"}, ["3", "bar"]),
            (["up to 4 major Android upgrades"], {}, ["4"]),
            (["Foo 7"], {}, ["foo", "7"]),
            # a token counts as present once, however often the cell repeats it
            (["x 2 2"], {"a": 2}, []),
        ],
    )
    def test_lost(self, lines, parsed, lost):
        """Unit words and conversions are ignored; any other missing word or number is lost."""
        assert sorted(D.lost_tokens(make_row(*lines), parsed)) == sorted(lost)

    def test_lost_tokens_keep_their_multiplicity(self):
        """A missing token is reported as often as it appears in the cell."""
        assert D.lost_tokens(make_row("zed zed"), {}) == ["zed", "zed"]


class TestParseComment:
    """The note above the table."""

    def test_versions_rumors_and_notes(self):
        """'Versions: ...' are models with their scope, 'Previously rumored as ...' names."""
        out = D.parse_comment(
            [
                "Versions: A3090 (International); A2846 (USA)",
                "Previously rumored as Foo and Bar.",
                "Preliminary specifications",
            ]
        )
        assert out == {
            "versions": [
                {"model": "A3090", "scope": "International"},
                {"model": "A2846", "scope": "USA"},
            ],
            "previously_rumored_as": ["Foo", "Bar"],
            "notes": ["Preliminary specifications"],
        }

    def test_empty_versions_and_blank_lines(self):
        """Empty entries between ';' and blank lines are skipped; a model with no scope has None."""
        out = D.parse_comment(["Versions: X;; Y (CN)", "  ", ""])
        assert out["versions"] == [{"model": "X", "scope": None}, {"model": "Y", "scope": "CN"}]
        assert not out["notes"]

    def test_a_single_rumored_name_stays_whole(self):
        """Only ' and ' separates names; a trailing dot is dropped."""
        out = D.parse_comment(["Previously rumored as Alpha Beta."])
        assert out["previously_rumored_as"] == ["Alpha Beta"]

    def test_nothing(self):
        """No lines: all empty (pruned later)."""
        assert D.parse_comment([]) == {"versions": [], "previously_rumored_as": [], "notes": []}


class TestPictureOf:
    """picture_of(): the picture of the document, and what is warned about."""

    @staticmethod
    def picture(url=PIC, page="x-pictures-1.php", meta=None):
        """picture_of() on a parser that found `url` and `page`: (value, warnings)."""
        tp = D.TableParser()
        tp.picture = {k: v for k, v in (("url", url), ("page", page)) if v is not None}
        warnings = []
        return (
            D.picture_of(
                tp, {"picture": {"file": "images/a.jpg"}} if meta is None else meta, warnings
            ),
            warnings,
        )

    def test_full_picture(self):
        """URL, the saved file from the provenance and the pictures page as a path."""
        assert self.picture() == (
            {"url": PIC, "file": "images/a.jpg", "pictures_page": "x-pictures-1.php"},
            [],
        )

    def test_protocol_relative_url_is_made_absolute(self):
        """'//host/x.jpg' becomes https."""
        out, warnings = self.picture(url="//fdn2.gsmarena.com/a.jpg")
        assert out["url"] == "https://fdn2.gsmarena.com/a.jpg" and not warnings

    def test_no_url_no_picture(self):
        """A page with no image has no picture, and no warning."""
        assert self.picture(url=None) == (None, [])
        assert self.picture(url="") == (None, [])

    def test_relative_url_is_not_kept(self):
        """A URL that is not absolute is warned about and left out."""
        out, warnings = self.picture(url="images/a.jpg")
        assert out is None
        assert warnings == ["picture: not an absolute URL, not kept: images/a.jpg"]

    def test_file_is_absent_when_not_saved(self):
        """No `picture` in the provenance: the file is None."""
        out, _ = self.picture(meta={})
        assert out["file"] is None
        out, _ = self.picture(meta={"picture": None})
        assert out["file"] is None

    def test_pictures_page_of_another_site(self):
        """A link to the pictures that is not a gsmarena page is warned about, not kept."""
        out, warnings = self.picture(page="https://other.com/p.php")
        assert out["pictures_page"] is None
        assert warnings == ["picture: link to the pictures not kept: https://other.com/p.php"]

    def test_no_pictures_page(self):
        """No link around the picture: no page, no warning."""
        out, warnings = self.picture(page=None)
        assert out["pictures_page"] is None and not warnings


class TestFinish:
    """finish(): parser by-products into their place in the document."""

    @staticmethod
    def finished(**sections):
        """A document with the given sections and no warnings, after finish()."""
        doc = {"warnings": [], **sections}
        D.finish(doc)
        return doc

    def test_nothing_to_do(self):
        """A document with no tests and no sections is left as it is."""
        assert self.finished() == {"warnings": []}

    def test_performance_notes_become_warnings(self):
        """Lines of the benchmark row that were not scores are warnings."""
        doc = self.finished(tests={"performance": [], "performance_notes": ["odd line"]})
        assert doc["warnings"] == ["Our Tests / Performance: odd line"]
        assert "performance_notes" not in doc["tests"]

    @pytest.mark.parametrize("key", ["battery", "battery_old"])
    def test_battery_test_warning_moves_to_the_document(self, key):
        """The warning of a battery test is a document warning, named after the key."""
        doc = self.finished(tests={key: {"score": "1h", "warning": "bad popup"}})
        assert doc["warnings"] == [f"tests.{key}: bad popup"]
        assert doc["tests"][key] == {"score": "1h"}

    def test_unparsed_test_notes_are_warned_unless_a_link_has_that_text(self):
        """A note is the cell text; when a link kept that text nothing was lost."""
        doc = self.finished(
            tests={
                "notes": ["1452 nits (measured)", "Something else"],
                "links": [{"path": "x.php", "text": "1452 nits (measured)"}],
            }
        )
        assert doc["warnings"] == ["Our Tests: not parsed: Something else"]
        assert "notes" not in doc["tests"]

    def test_camera_samples_first_link_is_the_field_the_rest_are_links(self):
        """The camera samples (Photo / Video comparisons): first one is the field."""
        photo, video = {"path": "piccmp.php3?a", "text": "Photo"}, {
            "path": "vidcmp.php3?a",
            "text": "Video",
        }
        doc = self.finished(tests={"camera_samples": [photo, video], "links": [{"path": "r.php"}]})
        assert doc["tests"]["camera_samples"] == photo
        assert doc["tests"]["links"] == [{"path": "r.php"}, video]

    def test_camera_samples_without_links(self):
        """An empty list leaves None (pruned later) and no links are invented."""
        doc = self.finished(tests={"camera_samples": []})
        assert doc["tests"]["camera_samples"] is None
        assert not doc["tests"]["links"]

    @pytest.mark.parametrize("key", ["size", "resolution"])
    def test_display_value_that_was_not_understood_is_dropped_with_a_warning(self, key):
        """A size or resolution that is only notes is warned about and removed."""
        doc = self.finished(display={key: {"notes": ["odd", "text"]}})
        assert doc["warnings"] == [f"display.{key} not parsed: odd / text"]
        assert key not in doc["display"]

    def test_display_value_that_was_understood_is_kept(self):
        """A parsed size stays."""
        doc = self.finished(display={"size": {"inches": 6.7}})
        assert doc["display"]["size"] == {"inches": 6.7} and not doc["warnings"]

    @pytest.mark.parametrize("key", ["sar_us", "sar_eu"])
    def test_sar_notes_are_warnings(self, key):
        """What was not a SAR value is a warning, the values stay."""
        doc = self.finished(misc={key: {"head_w_kg": 1.0, "notes": ["N/A"]}})
        assert doc["warnings"] == [f"misc.{key}: N/A"]
        assert doc["misc"][key] == {"head_w_kg": 1.0}

    def test_price_notes_are_warnings(self):
        """What was not a price is a warning, the amounts stay."""
        doc = self.finished(
            misc={"price": {"amounts": [{"currency": "USD", "amount": 5}], "notes": ["a", "b"]}}
        )
        assert doc["warnings"] == ["misc.price: a / b"]
        assert "notes" not in doc["misc"]["price"]

    def test_empty_price_notes_are_removed(self):
        """An empty notes list is dropped so that the model accepts the price."""
        doc = self.finished(
            misc={"price": {"amounts": [{"currency": "USD", "amount": 5}], "notes": []}}
        )
        assert doc["misc"]["price"] == {"amounts": [{"currency": "USD", "amount": 5}]}
        assert not doc["warnings"]
