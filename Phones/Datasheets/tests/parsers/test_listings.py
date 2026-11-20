"""Listing parser units: blurbs, features, announcements, kinds (src/parsers/listings.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers import listings
from src.parsers.listings import (
    announcement_text,
    chipset_vendor,
    derived_kind,
    display_text,
    match_feature,
    parse_announcement,
    parse_blurb,
    parse_display,
    parse_first_sentence,
    parse_specs,
    spec_texts,
    split_features,
)
from tests.parsers.listing_fixtures import FULL_BLURB, OLD_BLURB, TABLET_BLURB


class TestParseBlurb:
    """Every piece of a blurb lands in a typed field, and the whole is rebuilt to check it."""

    def test_modern_phone(self):
        out, warnings = parse_blurb(FULL_BLURB)
        assert not warnings
        assert out["full_name"] == "Acme One"
        assert out["os"] == "Android"
        assert out["blurb_type"] == "smartphone"
        assert out["announcement"] == {
            "status": "announced",
            "year": 2026,
            "precision": "month",
            "month": 6,
            "quarter": 2,
        }
        specs = out["specs"]
        assert specs["display"] == {"inches": 6.7, "description": None}
        assert specs["chipset"] == {"name": "Dimensity 8300", "vendor": "MediaTek"}
        assert specs["primary_camera"] == {"mp": 50, "description": None}
        assert specs["front_camera"] == {"mp": 16, "description": None}
        assert specs["battery"] == {"mah": 5000}
        assert specs["storage"] == {"amount": 256, "unit": "GB", "mb": 262144}
        assert specs["ram"] == {"amount": 8, "unit": "GB", "mb": 8192}
        assert specs["rugged"] == {"standard": "MIL-STD-810H"}
        assert specs["ingress"] == [{"rating": "IP68", "certified": True}]
        assert specs["protection"] == {
            "name": "Corning Gorilla Glass Victus 2",
            "placeholder": False,
        }
        assert not specs["other"]

    def test_old_phone_with_a_described_display(self):
        out, warnings = parse_blurb(OLD_BLURB)
        assert not warnings
        assert out["os"] is None
        assert out["blurb_type"] == "phone"
        assert out["announcement"] == {"status": "announced", "year": 2000, "precision": "year"}
        assert out["specs"]["display"] == {
            "inches": None,
            "description": "TFT resistive touchscreen, 65K colors",
            "technology": "TFT",
            "colors": 65536,
            "color_mode": "color",
            "shades": None,
            "touchscreen": True,
            "touchscreen_type": "resistive",
        }

    def test_tablet(self):
        out, warnings = parse_blurb(TABLET_BLURB)
        assert not warnings
        assert out["blurb_type"] == "tablet"
        assert out["announcement"]["quarter"] == 4
        assert out["announcement"]["precision"] == "quarter"

    def test_name_with_a_dot_and_space_is_not_the_end_of_the_sentence(self):
        out, warnings = parse_blurb("Tel.Me. T909 phone. Announced 2000. Features 1000 MB RAM.")
        assert not warnings
        assert out["full_name"] == "Tel.Me. T909"
        assert out["specs"]["ram"] == {"amount": 1000, "unit": "MB", "mb": 1000}

    def test_missing_blurb(self):
        out, warnings = parse_blurb(None)
        assert warnings == ["blurb: missing"]
        assert out["full_name"] is None
        assert out["announcement"] == {"status": "missing"}

    def test_unrecognized_structure_is_kept_as_other(self):
        out, warnings = parse_blurb("Nothing to see here")
        assert warnings == ["blurb: unrecognized structure"]
        assert out["specs"]["other"] == ["Nothing to see here"]
        assert out["full_name"] is None

    def test_first_sentence_without_a_device_word(self):
        out, warnings = parse_blurb("Foo Bar. Features 2 MP primary camera.")
        assert warnings == ["blurb_type: unrecognized first sentence 'Foo Bar'"]
        assert (out["full_name"], out["blurb_type"], out["os"]) == ("Foo Bar", None, None)
        assert out["specs"]["primary_camera"] == {"mp": 2, "description": None}

    def test_no_second_sentence(self):
        out, warnings = parse_blurb("Foo phone.")
        assert not warnings
        assert out["announcement"] == {"status": "missing"}

    def test_unusual_second_sentence_is_kept_and_reported(self):
        out, warnings = parse_blurb("Foo watch. Never.")
        assert warnings == ["announcement: unrecognized 'Never'"]
        assert out["announcement"] == {"status": "other", "text": "Never"}

    def test_second_item_of_a_kind_goes_to_other(self):
        _, warnings = parse_blurb(
            "Foo smartphone. Announced 2024. Features 5000 mAh battery, 4000 mAh battery."
        )
        assert warnings == [
            "features: second battery '4000 mAh battery'",
            "features: unrecognized ['4000 mAh battery']",
        ]

    def test_unknown_feature_is_kept_not_dropped(self):
        out, warnings = parse_blurb("Foo smartphone. Announced 2024. Features flux capacitor.")
        assert out["specs"]["other"] == ["flux capacitor"]
        assert warnings == ["features: unrecognized ['flux capacitor']"]

    def test_features_out_of_the_usual_order_are_reported_as_lossy(self):
        # the rebuild uses the blurb's usual order: a different one is not lossless
        _, warnings = parse_blurb(
            "Foo smartphone. Announced 2024. Features 5000 mAh battery, 6.1″ display."
        )
        assert len(warnings) == 1
        assert warnings[0].startswith("lossless: blurb not rebuilt exactly:")
        assert "6.1″ display, 5000 mAh battery" in warnings[0]

    def test_trailing_dot_and_whitespace_differences_are_not_losses(self):
        _, warnings = parse_blurb("Foo smartphone.  Announced 2024.  Features 5000 mAh battery")
        assert not warnings

    @pytest.mark.parametrize("blurb", ["", "  \n "])
    def test_empty_blurb_is_a_missing_blurb(self, blurb):
        out, warnings = parse_blurb(blurb)
        assert warnings == ["blurb: missing"]
        assert not out["specs"]["other"]


class TestFirstSentence:
    """'<name> [<OS>] <device word>'."""

    @pytest.mark.parametrize(
        "text, name, os_, word",
        [
            ("Acer Iconia Duo S14 Android tablet", "Acer Iconia Duo S14", "Android", "tablet"),
            ("Nokia 9210 Symbian phone", "Nokia 9210", "Symbian", "phone"),
            ("HTC Touch Windows Mobile smartphone", "HTC Touch", "Windows Mobile", "smartphone"),
            ("Samsung Wave Bada OS smartphone", "Samsung Wave", "Bada OS", "smartphone"),
            ("Apple iPhone 17 smartphone", "Apple iPhone 17", None, "smartphone"),
            ("Huawei Watch Fit 4 watch", "Huawei Watch Fit 4", None, "watch"),
            ("  Spaced   name  phone ", "Spaced name", None, "phone"),
        ],
    )
    def test_values(self, text, name, os_, word):
        warnings = []
        assert parse_first_sentence(text, warnings) == {
            "full_name": name,
            "os": os_,
            "blurb_type": word,
        }
        assert not warnings

    def test_device_word_must_be_a_whole_word(self):
        warnings = []
        out = parse_first_sentence("Foo Microphone", warnings)
        assert out["blurb_type"] is None
        assert warnings

    def test_feature_phone_wording_is_reported(self):
        warnings = []
        out = parse_first_sentence("Foo feature phone", warnings)
        assert out["blurb_type"] == "phone"
        assert warnings == ["blurb_type: unexpected 'feature phone'"]


class TestAnnouncement:
    """'Announced Jun 2026' / 'Q4 2001' / '4Q 2001' / '2000' and the other sentences."""

    def test_none_is_missing(self):
        assert parse_announcement(None) == {"status": "missing"}

    @pytest.mark.parametrize(
        "text, month, quarter",
        [("Jan", 1, 1), ("Mar", 3, 1), ("Apr", 4, 2), ("Jun", 6, 2), ("Dec", 12, 4)],
    )
    def test_month(self, text, month, quarter):
        assert parse_announcement(f"Announced {text} 2026") == {
            "status": "announced",
            "year": 2026,
            "precision": "month",
            "month": month,
            "quarter": quarter,
        }

    def test_quarter(self):
        assert parse_announcement("Announced Q3 2025") == {
            "status": "announced",
            "year": 2025,
            "precision": "quarter",
            "quarter": 3,
        }

    def test_rare_quarter_spelling_keeps_its_text(self):
        assert parse_announcement("Announced 4Q 2001") == {
            "status": "announced",
            "year": 2001,
            "precision": "quarter",
            "quarter": 4,
            "text": "Announced 4Q 2001",
        }

    def test_year_only(self):
        assert parse_announcement("Announced 2000") == {
            "status": "announced",
            "year": 2000,
            "precision": "year",
        }

    def test_whitespace_is_squashed(self):
        assert parse_announcement("Announced   Jun\n2026")["month"] == 6

    @pytest.mark.parametrize(
        "text, status",
        [
            ("Not announced yet", "not_announced"),
            ("Not officially announced yet", "not_officially_announced"),
        ],
    )
    def test_not_announced(self, text, status):
        assert parse_announcement(text) == {"status": status}

    @pytest.mark.parametrize("text", ["Never", "March 31", "Announced Smarch 2026", "Announced"])
    def test_anything_else_is_kept_verbatim(self, text):
        assert parse_announcement(text) == {"status": "other", "text": text}

    @pytest.mark.parametrize(
        "text",
        [
            "Announced Jun 2026",
            "Announced Q4 2001",
            "Announced 4Q 2001",
            "Announced 2000",
            "Not announced yet",
            "Not officially announced yet",
            "Never",
        ],
    )
    def test_text_round_trip(self, text):
        assert announcement_text(parse_announcement(text)) == text

    def test_missing_has_no_text(self):
        assert announcement_text({"status": "missing"}) is None


class TestFeatures:
    """One pattern per feature kind of the blurb."""

    @pytest.mark.parametrize(
        "item, kind",
        [
            ("6.7″ display", "display"),
            ('6.7" display', "display"),
            ("TFT, 65K colors display", "display"),
            ("Dimensity 8300 chipset", "chipset"),
            ("50 MP primary camera", "primary_camera"),
            ("VGA front camera", "front_camera"),
            ("5000 mAh battery", "battery"),
            ("256 GB storage", "storage"),
            ("8 GB RAM", "ram"),
            ("MIL-STD-810H compliant", "rugged"),
            ("MIL-SPEC 810 compliant", "rugged"),
            ("IP68 certified", "ingress"),
            ("IPX8", "ingress"),
            ("Corning Gorilla Glass 5", "protection"),
            ("Sapphire crystal glass", "protection"),
            ("Yes", "protection"),
            ("To be confirmed", "protection"),
            ("(To be disclosed)", "protection"),
            ("something else", None),
        ],
    )
    def test_kind(self, item, kind):
        hit = match_feature(item)
        assert (hit["kind"] if hit else None) == kind

    def test_display_size_only(self):
        hit = match_feature("6.7″ display")
        assert (hit["inches"], hit["description"]) == ("6.7", "")

    def test_ingress_certified_flag(self):
        assert match_feature("IP68 certified")["certified"] == " certified"
        assert match_feature("IP68")["certified"] is None

    def test_split_features_respects_parentheses(self):
        items = split_features("Dual: 13 MP (f/2.0, 26mm) primary camera, 5000 mAh battery")
        assert [(h["kind"], text) for h, text in items] == [
            ("primary_camera", "Dual: 13 MP (f/2.0, 26mm) primary camera"),
            ("battery", "5000 mAh battery"),
        ]

    def test_free_text_item_with_commas_is_joined(self):
        # "TFT, 65K colors display": the unrecognized start belongs to the next free-text item
        items = split_features("TFT, 65K colors display, 1000 mAh battery")
        assert [(h["kind"], text) for h, text in items] == [
            ("display", "TFT, 65K colors display"),
            ("battery", "1000 mAh battery"),
        ]

    def test_unrecognized_piece_before_a_non_free_text_item_stays_alone(self):
        items = split_features("mystery, 1000 mAh battery")
        assert [(h and h["kind"], text) for h, text in items] == [
            (None, "mystery"),
            ("battery", "1000 mAh battery"),
        ]

    def test_empty(self):
        assert not split_features("")

    def test_parse_specs_defaults(self):
        specs = parse_specs(None, [])
        assert specs["ingress"] == [] and specs["other"] == []
        assert all(specs[k] is None for k in ("display", "chipset", "battery", "protection"))

    def test_several_ingress_ratings_are_all_kept(self):
        specs = parse_specs("IP68 certified, IPX5", [])
        assert [i["rating"] for i in specs["ingress"]] == ["IP68", "IPX5"]
        assert [i["certified"] for i in specs["ingress"]] == [True, False]

    def test_spec_texts_rebuilds_in_blurb_order(self):
        specs = parse_specs("8 GB RAM, 5000 mAh battery, odd", [])
        assert spec_texts(specs) == ["5000 mAh battery", "8 GB RAM", "odd"]


class TestDisplay:
    """Old displays are described in words; the typed fields come from the description."""

    def parse(self, desc, inches=None):
        warnings = []
        hit = {"inches": inches, "description": desc}
        return parse_display(hit, warnings), warnings

    def test_inches_only(self):
        assert self.parse("", "6.7") == ({"inches": 6.7, "description": None}, [])

    def test_inches_are_an_int_when_written_so(self):
        assert self.parse("", "7")[0]["inches"] == 7

    def test_technology_colors_and_touchscreen(self):
        out, warnings = self.parse("TFT resistive touchscreen, 65K colors")
        assert (out["technology"], out["colors"], out["color_mode"]) == ("TFT", 65536, "color")
        assert (out["touchscreen"], out["touchscreen_type"]) == (True, "resistive")
        assert not warnings

    def test_touchscreen_type_only_when_stated(self):
        out, _ = self.parse("TFT touchscreen")
        assert out["touchscreen"] is True and out["touchscreen_type"] is None

    def test_gsmarena_typo_tochscreen(self):
        assert self.parse("TFT tochscreen")[0]["touchscreen"] is True

    @pytest.mark.parametrize(
        "desc, mode",
        [
            ("monochrome graphic", "monochrome"),
            ("mono LCD", "monochrome"),
            ("STN grayscale, 4 shades", "grayscale"),
            ("STN greyscale", "grayscale"),
            ("STN color", "color"),
            ("STN colour", "color"),
        ],
    )
    def test_color_mode(self, desc, mode):
        assert self.parse(desc)[0]["color_mode"] == mode

    def test_no_color_mode_when_not_stated(self):
        assert "color_mode" not in self.parse("TFT")[0]

    @pytest.mark.parametrize(
        "colors, value",
        [
            ("256", 256),
            ("4096", 4096),
            ("4K", 4096),
            ("65K", 65536),
            ("65k", 65536),
            ("16M", 16777216),
        ],
    )
    def test_known_color_counts(self, colors, value):
        out, warnings = self.parse(f"TFT, {colors} colors")
        assert out["colors"] == value
        assert not warnings

    def test_unknown_color_count_is_reported_not_guessed(self):
        out, warnings = self.parse("TFT, 12K colors")
        assert out["colors"] is None
        assert warnings == ["display: unknown color count '12K'"]

    def test_shades(self):
        assert self.parse("STN grayscale, 4 shades")[0]["shades"] == 4
        assert self.parse("STN grayscale")[0]["shades"] is None

    def test_display_text_rebuilds_both_forms(self):
        assert display_text({"inches": 6.7, "description": None}) == "6.7″ display"
        assert display_text({"inches": None, "description": "TFT, 65K colors"}) == (
            "TFT, 65K colors display"
        )
        assert display_text({"inches": 3.2, "description": "TFT"}) == "3.2″ TFT display"


class TestChipsetVendor:
    """The vendor comes from the chipset name, first rule wins, None when unknown."""

    @pytest.mark.parametrize(
        "name, vendor",
        [
            ("Snapdragon 8 Elite", "Qualcomm"),
            ("SM8750", "Qualcomm"),
            ("Dimensity 9400", "MediaTek"),
            ("MT6735", "MediaTek"),
            ("Helio G99", "MediaTek"),
            ("Unisoc T606", "Unisoc"),
            ("Kirin 9000", "HiSilicon"),
            ("Exynos 2500", "Samsung"),
            ("Apple A19 Pro", "Apple"),
            ("Google Tensor G5", "Google"),
            ("XRing O1", "Xiaomi"),
            ("OMAP 3430", "Texas Instruments"),
            ("snapdragon 480", "Qualcomm"),  # case-insensitive
            ("Mystery 1", None),
            ("A Snapdragon", None),  # a prefix rule, not a search
        ],
    )
    def test_values(self, name, vendor):
        assert chipset_vendor(name) == vendor


class TestDerivedKind:
    """phone / tablet / watch with the reason; names beat a 'phone' blurb word."""

    @pytest.mark.parametrize(
        "blurb_type, name, expected",
        [
            ("tablet", "Tab", ("tablet", "blurb")),
            ("watch", "Whatever", ("watch", "blurb")),
            ("smartphone", "Watch Fit 4", ("watch", "name")),
            ("phone", "Mi Band 9", ("watch", "name")),
            ("phone", "WATCH GT", ("watch", "name")),
            ("smartphone", "Galaxy S26", ("phone", "blurb")),
            ("phone", "Nokia 3310", ("phone", "blurb")),
            (None, "Mystery", ("phone", "default")),
            ("tablet", "Watch Tab", ("tablet", "blurb")),
            ("smartphone", "Watchful", ("phone", "blurb")),  # whole words only
            ("smartphone", "Bandit", ("phone", "blurb")),
        ],
    )
    def test_values(self, blurb_type, name, expected):
        assert derived_kind(blurb_type, name) == expected


class TestModuleTables:
    """The tables stay consistent with each other."""

    def test_every_feature_kind_has_a_parser_and_a_text_rebuilder(self):
        assert set(listings.PARSERS) == set(listings.TEXTS) == set(listings.SPEC_ORDER)

    def test_feature_text_rebuilders_round_trip_every_kind(self):
        items = [
            "6.7″ display",
            "Dimensity 8300 chipset",
            "Dual: 13 MP (f/2.0) primary camera",
            "VGA front camera",
            "5000 mAh battery",
            "256 GB storage",
            "8 GB RAM",
            "MIL-STD-810H compliant",
            "IP68 certified",
            "IPX5",
            "Corning Gorilla Glass 5",
        ]
        specs = parse_specs(", ".join(items), [])
        assert spec_texts(specs) == items
