"""Listing documents: the Pydantic models of listing_models.py."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import copy

import pytest
from pydantic import ValidationError

from src.parsers.listing_models import (
    DOCUMENTS,
    Announced,
    Brand,
    Display,
    ListingDevice,
    ListingPage,
    Specs,
)
from tests.parsers.listing_fixtures import DOWNLOADED_AT, SHA

SOURCE = {"file": "listings/makers.html", "sha256": SHA, "downloaded_at": DOWNLOADED_AT}

BRAND = {
    "_schema": "gsmarena.brand/2",
    "id": 59,
    "slug": "acer",
    "name": "Acer",
    "listing_url": "https://www.gsmarena.com/acer-phones-59.php",
    "position": 1,
    "source": SOURCE,
}
PAGE = {
    "_schema": "gsmarena.listing-page/1",
    "file": "listings/acer-p1.html",
    "url": "https://www.gsmarena.com/acer-phones-59.php",
    "brand_id": 59,
    "listing": "brand",
    "page": 1,
    "device_count": 50,
    "sha256": SHA,
    "downloaded_at": DOWNLOADED_AT,
}
DEVICE = {
    "_schema": "gsmarena.listing-device/4",
    "slug": "acer_iconia_duo_s14-14707",
    "gsmarena_id": 14707,
    "url": "https://www.gsmarena.com/acer_iconia_duo_s14-14707.php",
    "brand_id": 59,
    "brand": "Acer",
    "name": "Iconia Duo S14",
    "full_name": "Acer Iconia Duo S14",
    "image_url": "https://fdn2.gsmarena.com/vv/bigpic/acer-iconia-duo-s14.jpg",
    "blurb_type": "tablet",
    "announcement": {"status": "announced", "year": 2026, "precision": "year"},
    "specs": {},
    "derived": {"kind": "tablet", "kind_reason": "blurb"},
    "occurrences": [{"file": "listings/acer-p1.html", "page": 1, "position": 1}],
}


def device(**changes):
    """A valid device document with `changes` applied (dotted keys not supported)."""
    doc = copy.deepcopy(DEVICE)
    doc.update(changes)
    return doc


def invalid(model, doc, match=None):
    """Assert that `doc` is rejected by `model`."""
    with pytest.raises(ValidationError, match=match):
        model.model_validate(doc)


class TestDocuments:
    """The three document kinds and their schema file names."""

    def test_table(self):
        assert {k: (f, m) for k, (f, m) in DOCUMENTS.items()} == {
            "brands": ("brand", Brand),
            "pages": ("listing-page", ListingPage),
            "devices": ("listing-device", ListingDevice),
        }

    @pytest.mark.parametrize(
        "model, doc", [(Brand, BRAND), (ListingPage, PAGE), (ListingDevice, DEVICE)]
    )
    def test_minimal_valid_documents_round_trip_unchanged(self, model, doc):
        assert model.model_validate(doc).model_dump(by_alias=True, exclude_none=True) == doc

    @pytest.mark.parametrize(
        "model, doc", [(Brand, BRAND), (ListingPage, PAGE), (ListingDevice, DEVICE)]
    )
    def test_unknown_fields_and_nulls_are_errors(self, model, doc):
        invalid(model, {**doc, "surprise": 1}, "surprise")
        invalid(model, {**doc, "_schema": None}, "null not allowed")

    @pytest.mark.parametrize(
        "model, doc", [(Brand, BRAND), (ListingPage, PAGE), (ListingDevice, DEVICE)]
    )
    def test_schema_version_is_checked(self, model, doc):
        invalid(model, {**doc, "_schema": doc["_schema"][:-1] + "9"})


class TestAnnounced:
    """Date precision and the month/quarter fields must agree."""

    def test_month_needs_month_and_matching_quarter(self):
        ok = Announced.model_validate(
            {"status": "announced", "year": 2026, "precision": "month", "month": 6, "quarter": 2}
        )
        assert ok.quarter == 2

    @pytest.mark.parametrize(
        "extra",
        [
            {"precision": "month", "month": 6},  # no quarter
            {"precision": "month", "quarter": 2},  # no month
            {"precision": "month", "month": 6, "quarter": 3},  # wrong quarter
            {"precision": "quarter"},  # no quarter
            {"precision": "quarter", "quarter": 2, "month": 5},  # month on a quarter
            {"precision": "year", "quarter": 1},
            {"precision": "year", "month": 1, "quarter": 1},
            {"precision": "month", "month": 13, "quarter": 5},
            {"precision": "decade"},
        ],
    )
    def test_inconsistent_precision(self, extra):
        invalid(Announced, {"status": "announced", "year": 2026, **extra})

    def test_year_range(self):
        base = {"status": "announced", "precision": "year"}
        assert Announced.model_validate({**base, "year": 1900}).year == 1900
        invalid(Announced, {**base, "year": 1899})
        invalid(Announced, {**base, "year": 2101})

    def test_original_wording_only_for_the_rare_spelling(self):
        base = {"status": "announced", "year": 2001, "precision": "quarter", "quarter": 4}
        assert Announced.model_validate({**base, "text": "Announced 4Q 2001"})
        invalid(Announced, {**base, "text": "Announced Q4 2001"})


class TestAnnouncement:
    """The announcement is discriminated by its status."""

    @pytest.mark.parametrize(
        "announcement",
        [
            {"status": "not_announced"},
            {"status": "not_officially_announced"},
            {"status": "missing"},
            {"status": "other", "text": "Never"},
        ],
    )
    def test_valid(self, announcement):
        assert ListingDevice.model_validate(device(announcement=announcement))

    @pytest.mark.parametrize(
        "announcement",
        [
            {"status": "other"},  # text required
            {"status": "other", "text": ""},
            {"status": "missing", "year": 2020},
            {"status": "unknown"},
            {},
        ],
    )
    def test_invalid(self, announcement):
        invalid(ListingDevice, device(announcement=announcement))


class TestDisplay:
    """A display needs a size or a description."""

    def test_inches_alone(self):
        assert Display.model_validate({"inches": 6.7}).inches == 6.7

    def test_description_alone(self):
        assert Display.model_validate({"description": "TFT"}).description == "TFT"

    def test_neither_is_invalid(self):
        invalid(Display, {"technology": "TFT"}, "needs inches or a description")
        invalid(Display, {}, "needs inches or a description")

    def test_touchscreen_type_needs_touchscreen(self):
        invalid(
            Display,
            {"description": "x", "touchscreen_type": "resistive"},
            "touchscreen_type without touchscreen",
        )
        assert Display.model_validate(
            {"description": "x", "touchscreen": True, "touchscreen_type": "resistive"}
        )

    def test_flags_are_true_or_absent(self):
        invalid(Display, {"description": "x", "touchscreen": False})

    def test_bounds(self):
        invalid(Display, {"inches": 0})
        invalid(Display, {"description": "x", "colors": 1})
        invalid(Display, {"description": "x", "shades": 1})
        invalid(Display, {"description": "x", "color_mode": "rainbow"})


class TestSpecs:
    """Typed feature items."""

    def test_everything_is_optional(self):
        assert Specs.model_validate({}).model_dump(exclude_none=True) == {}

    @pytest.mark.parametrize(
        "specs",
        [
            {"battery": {"mah": 0}},
            {"ram": {"amount": 8, "unit": "PB", "mb": 8}},
            {"ram": {"amount": 8, "unit": "GB"}},  # mb required
            {"ingress": []},  # absent, not empty
            {"ingress": [{"rating": "IP6"}]},
            {"ingress": [{"rating": "IP68", "certified": False}]},
            {"other": []},
            {"other": [""]},
            {"protection": {"name": "x", "placeholder": False}},
            {"chipset": {"vendor": "Qualcomm"}},
            {"rugged": {"standard": ""}},
        ],
    )
    def test_invalid(self, specs):
        invalid(Specs, specs)

    def test_valid_full(self):
        specs = {
            "display": {"inches": 6.7},
            "chipset": {"name": "X", "vendor": "Y"},
            "primary_camera": {"mp": 50},
            "front_camera": {"description": "VGA"},
            "battery": {"mah": 5000},
            "storage": {"amount": 256, "unit": "GB", "mb": 262144},
            "ram": {"amount": 0.5, "unit": "GB", "mb": 512},
            "rugged": {"standard": "MIL-STD-810H"},
            "ingress": [{"rating": "IPX8"}, {"rating": "IP68", "certified": True}],
            "protection": {"name": "Yes", "placeholder": True},
            "other": ["odd"],
        }
        assert Specs.model_validate(specs).model_dump(exclude_none=True) == specs


class TestListingDevice:
    """Identity fields must agree with each other."""

    def test_id_must_end_the_slug(self):
        invalid(ListingDevice, device(gsmarena_id=1), "gsmarena_id does not match the slug")

    def test_url_must_be_the_slugs(self):
        invalid(
            ListingDevice,
            device(url="https://www.gsmarena.com/other-14707.php"),
            "url does not match the slug",
        )

    def test_slug_with_double_dots(self):
        slug = "a..b-5"
        invalid(
            ListingDevice,
            device(slug=slug, gsmarena_id=5, url=f"https://www.gsmarena.com/{slug}.php"),
            r"slug contains '\.\.'",
        )

    @pytest.mark.parametrize("slug", ["../x-1", ".x-1", "a/b-1", "a b-1", "x"])
    def test_unsafe_slugs(self, slug):
        invalid(
            ListingDevice,
            device(slug=slug, gsmarena_id=1, url=f"https://www.gsmarena.com/{slug}.php"),
        )

    def test_image_must_come_from_gsmarena(self):
        assert ListingDevice.model_validate(device(image_url="https://fdn.gsmarena.com/x.jpg"))
        invalid(ListingDevice, device(image_url="https://example.com/x.jpg"))
        invalid(ListingDevice, device(image_url="http://fdn.gsmarena.com/x.jpg"))

    def test_os_is_one_of_the_known_systems(self):
        assert ListingDevice.model_validate(device(os="Symbian"))
        invalid(ListingDevice, device(os="Palm OS"))

    def test_blurb_type_words(self):
        for word in ("smartphone", "phone", "tablet", "watch"):
            assert ListingDevice.model_validate(device(blurb_type=word))
        invalid(ListingDevice, device(blurb_type="feature phone"))

    def test_derived_reasons(self):
        for reason in ("blurb", "name", "smartwatch_filter", "default"):
            doc = device(derived={"kind": "watch", "kind_reason": reason})
            assert ListingDevice.model_validate(doc)
        invalid(ListingDevice, device(derived={"kind": "toaster", "kind_reason": "blurb"}))
        invalid(ListingDevice, device(derived={"kind": "watch", "kind_reason": "guess"}))

    def test_at_least_one_occurrence_and_listing_file_names(self):
        invalid(ListingDevice, device(occurrences=[]))
        invalid(
            ListingDevice,
            device(occurrences=[{"file": "elsewhere/x.html", "page": 1, "position": 1}]),
        )
        invalid(
            ListingDevice,
            device(occurrences=[{"file": "listings/x.html", "page": 0, "position": 1}]),
        )

    def test_warnings_are_not_empty_when_present(self):
        assert ListingDevice.model_validate(device(warnings=["blurb: missing"]))
        invalid(ListingDevice, device(warnings=[]))

    def test_placeholder_image_flag_is_true_or_absent(self):
        assert ListingDevice.model_validate(device(image_is_placeholder=True))
        invalid(ListingDevice, device(image_is_placeholder=False))


class TestBrandAndPage:
    """Brand and page documents."""

    def test_brand_with_menu_link_and_count(self):
        doc = {**BRAND, "devices_declared": 0, "menu": {"slug": "acer", "name": "Acer"}}
        out = Brand.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
        assert out == doc

    @pytest.mark.parametrize(
        "changes",
        [
            {"id": 0},
            {"position": 0},
            {"devices_declared": -1},
            {"listing_url": "http://www.gsmarena.com/acer-phones-59.php"},
            {"name": ""},
            {"source": {**SOURCE, "file": "makers.html"}},
            {"source": {**SOURCE, "sha256": "xyz"}},
            {"source": {**SOURCE, "downloaded_at": "yesterday"}},
            {"menu": {"slug": "", "name": "Acer"}},
        ],
    )
    def test_brand_invalid(self, changes):
        invalid(Brand, {**BRAND, **changes})

    def test_page_listing_kinds(self):
        assert ListingPage.model_validate({**PAGE, "listing": "watches", "nav_max_page": 3})
        invalid(ListingPage, {**PAGE, "listing": "tablets"})

    @pytest.mark.parametrize(
        "changes",
        [{"page": 0}, {"device_count": -1}, {"nav_max_page": 0}, {"file": "listings/x.json"}],
    )
    def test_page_invalid(self, changes):
        invalid(ListingPage, {**PAGE, **changes})

    def test_page_with_no_devices_is_valid(self):
        assert ListingPage.model_validate({**PAGE, "device_count": 0})
