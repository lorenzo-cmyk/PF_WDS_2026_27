"""Saved brand pages: index, listing pages, smartwatch filters, cross-file checks
(src/parsers/listings.py). Everything is built in tmp_path."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json

import pytest

from src.parsers import listings
from src.parsers.listings import FLAGS
from src.parsers.text import prune
from tests.parsers.listing_fixtures import (
    DOWNLOADED_AT,
    FULL_BLURB,
    NO_SIDECAR,
    PLAIN_BLURB,
    SHA,
    brand_index,
    build_snapshot,
    item,
    listing_page,
    meta,
    point_listings_at,
    write_page,
)


@pytest.fixture(name="data")
def data_fixture(monkeypatch, tmp_path):
    """An empty data/ folder that the parser reads."""
    return point_listings_at(monkeypatch, tmp_path)


@pytest.fixture(name="listing_dir")
def listing_dir_fixture(data):
    """data/listings/"""
    return data / "listings"


ACME = {"id": 1, "slug": "acme", "name": "Acme"}
BETA = {"id": 2, "slug": "beta", "name": "Beta"}


class TestLoad:
    """A saved page and its provenance, which may be missing or broken."""

    def test_reads_page_and_sidecar(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "<p>héllo</p>", meta("https://u"))
        text, side, problems = listings.load(f)
        assert text == "<p>héllo</p>"
        assert side == meta("https://u")
        assert not problems

    def test_missing_sidecar_is_a_problem_not_a_crash(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "<p/>", NO_SIDECAR)
        text, side, problems = listings.load(f)
        assert (text, side) == ("<p/>", {})
        assert len(problems) == 1
        assert problems[0].startswith("x-p1.html: provenance file x-p1.json missing or unreadable")

    def test_broken_json_sidecar(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "<p/>", "{not json")
        _, side, problems = listings.load(f)
        assert side == {} and len(problems) == 1

    def test_sidecar_that_is_not_an_object(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "<p/>", "[1, 2]")
        _, side, problems = listings.load(f)
        assert side == {}
        assert "not an object" in problems[0]

    def test_undecodable_bytes_are_replaced_not_fatal(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "")
        f.write_bytes(b"ok \xff\xfe end")
        text, _, problems = listings.load(f)
        assert text == "ok �� end"
        assert not problems

    def test_source_fields(self, listing_dir):
        f = write_page(listing_dir, "x-p1.html", "")
        assert listings.source(f, meta()) == {
            "file": "listings/x-p1.html",
            "sha256": SHA,
            "downloaded_at": DOWNLOADED_AT,
        }
        assert listings.source(f, {}) == {
            "file": "listings/x-p1.html",
            "sha256": None,
            "downloaded_at": None,
        }


class TestBrandIndex:
    """The brand index table, plus the site menu's own spelling of a brand."""

    def parse(self, listing_dir, html, sidecar=None):
        write_page(listing_dir, "makers.html", html, sidecar)
        return listings.parse_brand_index()

    def test_brands_in_table_order(self, listing_dir):
        html = brand_index([("beta", 2, "Beta", 7), ("acme", 1, "Acme", 3)])
        brands, problems = self.parse(listing_dir, html)
        assert not problems
        assert [(b["position"], b["id"], b["slug"], b["name"]) for b in brands] == [
            (1, 2, "beta", "Beta"),
            (2, 1, "acme", "Acme"),
        ]
        assert brands[0]["devices_declared"] == 7
        assert brands[0]["listing_url"] == "https://www.gsmarena.com/beta-phones-2.php"
        assert brands[0]["_schema"] == "gsmarena.brand/2"
        assert brands[0]["source"]["file"] == "listings/makers.html"
        assert brands[0]["source"]["sha256"] == SHA

    def test_names_and_slugs_are_unescaped_and_squashed(self, listing_dir):
        html = brand_index([("at&amp;t", 5, "AT&T  Mobile", 1)], menu=[])
        (brand,), _ = self.parse(listing_dir, html)
        assert (brand["slug"], brand["name"]) == ("at&t", "AT&T Mobile")

    def test_menu_spelling_is_attached(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", 3)], menu=[("acme-menu", 1, "ACME Menu")])
        (brand,), problems = self.parse(listing_dir, html)
        assert brand["menu"] == {"slug": "acme-menu", "name": "ACME Menu"}
        assert not problems

    def test_first_menu_link_wins(self, listing_dir):
        html = brand_index(
            [("acme", 1, "Acme", 3)], menu=[("first", 1, "First"), ("second", 1, "Second")]
        )
        (brand,), _ = self.parse(listing_dir, html)
        assert brand["menu"]["slug"] == "first"

    def test_brand_without_menu_link_has_no_menu(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", 3)], menu=[])
        (brand,), _ = self.parse(listing_dir, html)
        assert brand["menu"] is None

    def test_brand_without_device_count(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", None)])
        (brand,), _ = self.parse(listing_dir, html)
        assert brand["devices_declared"] is None

    def test_zero_devices_is_not_absent(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", 0)])
        (brand,), _ = self.parse(listing_dir, html)
        assert brand["devices_declared"] == 0

    def test_menu_brand_missing_from_the_table_is_a_problem(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", 3)], extra_menu=[("ghost", 9, "Ghost")])
        brands, problems = self.parse(listing_dir, html)
        assert [b["id"] for b in brands] == [1]
        assert problems == ["brand Ghost (9) is in the menu but not in the table"]

    def test_missing_sidecar_is_reported_and_fields_are_none(self, listing_dir):
        html = brand_index([("acme", 1, "Acme", 3)])
        brands, problems = self.parse(listing_dir, html, NO_SIDECAR)
        assert len(problems) == 1 and "makers.json" in problems[0]
        assert brands[0]["source"]["sha256"] is None

    def test_no_table_stops_the_run(self, listing_dir):
        write_page(listing_dir, "makers.html", "<html>no table</html>")
        with pytest.raises(SystemExit, match="brand table not found"):
            listings.parse_brand_index()

    def test_unterminated_table_stops_the_run(self, listing_dir):
        write_page(listing_dir, "makers.html", '<div class="st-text"><table><tr>')
        with pytest.raises(SystemExit, match="brand table not found"):
            listings.parse_brand_index()


class TestItems:
    """The device list of a listing page."""

    def test_parse_items(self):
        html = listing_page(
            [
                item("acme_one-101", FULL_BLURB, "One"),
                item("acme_two-102", None, "Two<br>Pro", image=None),
            ]
        )
        assert listings.parse_items(html) == [
            ("acme_one-101", FULL_BLURB, "https://fdn2.gsmarena.com/vv/bigpic/acme_one.jpg", "One"),
            ("acme_two-102", None, None, "Two<br>Pro"),
        ]

    def test_html_entities_in_the_blurb_are_unescaped(self):
        html = listing_page([item("a-1", "R&D phone. Announced 2024. Features 6.7″ display.", "x")])
        assert (
            listings.parse_items(html)[0][1] == "R&D phone. Announced 2024. Features 6.7″ display."
        )

    def test_prime_entity_is_the_inch_sign(self):
        html = (
            '<li><a href="a-1.php"><img src=http://x title="A phone. Features 6.7&Prime; display.">'
            "<strong><span>A</span></strong></a></li>"
        )
        assert listings.parse_items(html)[0][1] == "A phone. Features 6.7″ display."

    def test_quoted_image_source(self):
        html = (
            '<li><a href="a-1.php"><img src="https://fdn.gsmarena.com/x.jpg" title="t">'
            "<strong><span>A</span></strong></a></li>"
        )
        assert listings.parse_items(html)[0][2] == "https://fdn.gsmarena.com/x.jpg"

    def test_count_list_items_counts_every_li(self):
        html = listing_page([item("a-1", "x", "A"), item("b-2", "y", "B")])
        assert listings.count_list_items(html) == 2

    def test_count_without_a_device_list(self):
        assert listings.count_list_items("<html>nothing</html>") == 0


class TestDeviceDoc:
    """A device document, before pruning and validation."""

    def doc(
        self,
        slug="acme_one-101",
        blurb=FULL_BLURB,
        img="https://fdn2.gsmarena.com/a.jpg",
        name="One",
    ):
        return listings.device_doc(
            {"id": 1, "name": "Acme"}, slug, blurb, img, name
        )  # fmt: skip

    def test_identity_fields(self):
        d = self.doc()
        assert d["_schema"] == "gsmarena.listing-device/4"
        assert d["gsmarena_id"] == 101
        assert d["url"] == "https://www.gsmarena.com/acme_one-101.php"
        assert (d["brand_id"], d["brand"], d["name"], d["full_name"]) == (
            1,
            "Acme",
            "One",
            "Acme One",
        )
        assert d["derived"] == {
            "kind": "phone",
            "kind_reason": "blurb",
            "in_smartwatch_filter": None,
        }
        assert not d["occurrences"] and not d["warnings"]

    def test_name_html_is_stripped_unescaped_and_squashed(self):
        assert self.doc(name="Galaxy&nbsp;S<br>Ultra &amp; Co")["name"] == "Galaxy S Ultra & Co"

    def test_slug_without_a_trailing_id(self):
        assert self.doc(slug="weird")["gsmarena_id"] is None

    def test_placeholder_image_is_flagged(self):
        assert self.doc(img="https://fdn2.gsmarena.com/vv/bigpic/smartphone.jpg")[
            "image_is_placeholder"
        ]
        assert not self.doc()["image_is_placeholder"]
        assert not self.doc(img=None)["image_is_placeholder"]

    def test_kind_from_the_name(self):
        assert self.doc(name="Watch Fit")["derived"]["kind"] == "watch"

    def test_parser_warnings_are_carried(self):
        assert self.doc(blurb=None)["warnings"] == ["blurb: missing"]


class TestListingFiles:
    """Which saved files are listing pages of which brand."""

    def files(self, listing_dir, names, brands=(ACME, BETA)):
        for n in names:
            write_page(listing_dir, n, "")
        found, problems = listings.listing_files(list(brands))
        return [(f["brand"]["slug"], f["watches"], f["page"]) for f in found], problems

    def test_brand_and_watch_pages_in_order(self, listing_dir):
        found, problems = self.files(
            listing_dir,
            [
                "beta-p1.html",
                "acme-p10.html",
                "acme-p2.html",
                "acme-watches-p1.html",
                "makers.html",
            ],
        )
        assert not problems
        assert found == [
            ("acme", False, 2),
            ("acme", False, 10),
            ("acme", True, 1),
            ("beta", False, 1),
        ]

    def test_unexpected_files_are_problems(self, listing_dir):
        found, problems = self.files(
            listing_dir, ["acme-p1.html", "stray.html", "unknown-p1.html", "acme-pX.html"]
        )
        assert found == [("acme", False, 1)]
        assert sorted(problems) == [
            "unexpected file acme-pX.html",
            "unexpected file stray.html",
            "unexpected file unknown-p1.html",
        ]

    def test_watch_page_of_an_unknown_brand_is_unexpected(self, listing_dir):
        found, problems = self.files(listing_dir, ["ghost-watches-p1.html"])
        assert found == [] and problems == ["unexpected file ghost-watches-p1.html"]

    def test_brand_whose_own_slug_ends_in_watches(self, listing_dir):
        watchy = {"id": 3, "slug": "swiss-watches", "name": "Swiss Watches"}
        found, problems = self.files(listing_dir, ["swiss-watches-p1.html"], brands=(ACME, watchy))
        assert not problems
        assert found == [("swiss-watches", False, 1)]  # its own page, not a smartwatch filter

    def test_non_html_files_are_ignored(self, listing_dir):
        found, problems = self.files(listing_dir, ["acme-p1.html"])
        assert (listing_dir / "acme-p1.json").exists() and not problems and len(found) == 1


class TestPageDoc:
    """One document per saved listing page."""

    def entry(self, listing_dir, watches=False, page=1):
        path = write_page(listing_dir, f"acme-p{page}.html", "")
        return {"brand": ACME, "watches": watches, "page": page, "file": path}

    def test_with_page_bar(self, listing_dir):
        html = listing_page([item("a-1", "x", "A")], nav=[2, 3, 3])
        doc = listings.page_doc(self.entry(listing_dir), html, meta("https://u"), [1])
        assert doc == {
            "_schema": "gsmarena.listing-page/1",
            "url": "https://u",
            "brand_id": 1,
            "listing": "brand",
            "page": 1,
            "nav_max_page": 3,
            "device_count": 1,
            "file": "listings/acme-p1.html",
            "sha256": SHA,
            "downloaded_at": DOWNLOADED_AT,
        }

    def test_without_page_bar_and_watch_listing(self, listing_dir):
        doc = listings.page_doc(self.entry(listing_dir, True), "<html/>", meta("u"), [])
        assert doc["nav_max_page"] is None
        assert doc["listing"] == "watches"
        assert doc["device_count"] == 0

    def test_missing_provenance_gives_none(self, listing_dir):
        doc = listings.page_doc(self.entry(listing_dir), "<html/>", {}, [])
        assert doc["url"] is None and doc["sha256"] is None


class TestWatchFilter:
    """A brand's smartwatch filter marks watches, even those described as phones."""

    def devices(self):
        def dev(slug, brand_id, kind="phone"):
            return {
                "slug": slug,
                "brand_id": brand_id,
                "derived": {"kind": kind, "kind_reason": "blurb", "in_smartwatch_filter": None},
            }

        return {
            "a-1": dev("a-1", 1),
            "a-2": dev("a-2", 1, "tablet"),
            "a-3": dev("a-3", 1),
            "b-1": dev("b-1", 2),
        }

    def test_marks_filter_membership_and_reclassifies_phones(self):
        devs = self.devices()
        problems = listings.apply_watch_filter(devs, {1: {"a-1", "a-2"}})
        assert not problems
        assert devs["a-1"]["derived"] == {
            "kind": "watch",
            "kind_reason": "smartwatch_filter",
            "in_smartwatch_filter": True,
        }
        assert devs["a-2"]["derived"]["kind"] == "tablet"  # only plain phones become watches
        assert devs["a-2"]["derived"]["in_smartwatch_filter"] is True
        assert devs["a-3"]["derived"]["in_smartwatch_filter"] is False
        assert devs["a-3"]["derived"]["kind"] == "phone"

    def test_brand_without_a_filter_page_stays_unknown(self):
        devs = self.devices()
        listings.apply_watch_filter(devs, {1: {"a-1"}})
        assert devs["b-1"]["derived"]["in_smartwatch_filter"] is None

    def test_no_filter_pages_at_all(self):
        devs = self.devices()
        assert not listings.apply_watch_filter(devs, {})
        assert all(d["derived"]["in_smartwatch_filter"] is None for d in devs.values())

    def test_filter_device_on_no_brand_page_is_a_problem(self):
        problems = listings.apply_watch_filter(self.devices(), {1: {"ghost-9"}})
        assert problems == ["ghost-9 is on a smartwatch filter page but on no brand page"]

    def test_filter_device_on_another_brands_page_is_a_problem(self):
        devs = self.devices()
        problems = listings.apply_watch_filter(devs, {1: {"b-1"}})
        assert problems == [
            "b-1 is on the smartwatch filter of brand 1 but on another brand's page"
        ]


class TestParseListings:
    """Pages of every brand -> page and device documents."""

    def parse(self):
        brands, _ = listings.parse_brand_index()
        return listings.parse_listings(brands)

    def test_snapshot(self, data):
        build_snapshot(data)
        pages, devices, problems = self.parse()
        assert not problems
        assert [(p["file"], p["listing"], p["device_count"]) for p in pages] == [
            ("listings/acme-p1.html", "brand", 3),
            ("listings/acme-p2.html", "brand", 2),
            ("listings/acme-watches-p1.html", "watches", 1),
            ("listings/beta-p1.html", "brand", 1),
        ]
        by_slug = {d["slug"]: d for d in devices}
        assert list(by_slug) == [
            "acme_one-101",
            "acme_watch_fit-102",
            "acme_tab-103",
            "acme_old-104",
            "acme_plain-105",
            "beta_two-201",
        ]
        # position counts from 1 within the page; watch filter pages are not occurrences
        assert by_slug["acme_old-104"]["occurrences"] == [
            {"file": "listings/acme-p2.html", "page": 2, "position": 1}
        ]
        assert by_slug["acme_plain-105"]["occurrences"] == [
            {"file": "listings/acme-p2.html", "page": 2, "position": 2}
        ]
        derived = {s: d["derived"] for s, d in by_slug.items()}
        assert derived["acme_one-101"]["kind"] == "phone"
        assert derived["acme_watch_fit-102"]["kind_reason"] == "name"
        assert derived["acme_tab-103"]["kind"] == "tablet"
        assert derived["acme_plain-105"] == {
            "kind": "watch",
            "kind_reason": "smartwatch_filter",
            "in_smartwatch_filter": True,
        }
        assert derived["beta_two-201"]["in_smartwatch_filter"] is None  # Beta has no filter page

    def test_device_listed_on_two_pages_of_a_brand_has_two_occurrences(self, data):
        build_snapshot(data)
        write_page(
            data / "listings",
            "acme-p3.html",
            listing_page([item("acme_one-101", FULL_BLURB, "One")]),
        )
        _, devices, problems = self.parse()
        one = next(d for d in devices if d["slug"] == "acme_one-101")
        assert [o["page"] for o in one["occurrences"]] == [1, 3]
        assert not problems

    def test_device_on_the_pages_of_two_brands_is_kept_under_the_first(self, data):
        build_snapshot(data)
        write_page(
            data / "listings",
            "beta-p2.html",
            listing_page([item("acme_one-101", FULL_BLURB, "One")]),
        )
        _, devices, problems = self.parse()
        one = next(d for d in devices if d["slug"] == "acme_one-101")
        assert one["brand"] == "Acme"
        assert problems == [
            "acme_one-101 is on the pages of two brands: Acme and Beta (kept under the first)"
        ]

    def test_list_items_that_are_not_parsed_are_reported(self, data):
        build_snapshot(data)
        write_page(
            data / "listings",
            "beta-p1.html",
            '<div class="makers"><ul><li><a href="x-1.php">no image</a></li></ul></div>',
        )
        _, _, problems = self.parse()
        assert problems == ["beta-p1.html: 1 list items, 0 parsed"]

    def test_missing_provenance_of_a_page_is_reported(self, data):
        build_snapshot(data)
        (data / "listings" / "beta-p1.json").unlink()
        _, _, problems = self.parse()
        assert len(problems) == 1 and problems[0].startswith("beta-p1.html: provenance file")

    def test_unexpected_file_is_reported(self, data):
        build_snapshot(data)
        write_page(data / "listings", "gamma-p1.html", "")
        _, _, problems = self.parse()
        assert problems == ["unexpected file gamma-p1.html"]

    def test_filter_only_device_is_reported(self, data):
        build_snapshot(data)
        write_page(
            data / "listings",
            "beta-watches-p1.html",
            listing_page([item("lost-300", PLAIN_BLURB, "Lost")]),
        )
        _, _, problems = self.parse()
        assert problems == ["lost-300 is on a smartwatch filter page but on no brand page"]


def prepared(brand_id_names):
    """Pruned page documents for check_pages: (brand id, listing, page, nav_max_page)."""
    return [
        prune(
            {"brand_id": b, "listing": lst, "page": p, "nav_max_page": nav},
            FLAGS,
        )
        for b, lst, p, nav in brand_id_names
    ]


class TestCheckPages:
    """The saved pages of a listing must be 1..N without gaps, N at least what the bar links."""

    BRANDS = [{"id": 1, "name": "Acme"}, {"id": 2, "name": "Beta"}]

    def test_complete_sets_are_fine(self):
        pages = prepared([(1, "brand", 1, 2), (1, "brand", 2, None), (2, "brand", 1, None)])
        assert not listings.check_pages(pages, self.BRANDS)

    def test_gap_in_the_middle(self):
        pages = prepared([(1, "brand", 1, None), (1, "brand", 3, None)])
        assert listings.check_pages(pages, self.BRANDS) == ["Acme (brand): pages [2] are not saved"]

    def test_pages_the_bar_links_but_are_not_saved(self):
        pages = prepared([(1, "brand", 1, 3)])
        assert listings.check_pages(pages, self.BRANDS) == [
            "Acme (brand): pages [2, 3] are not saved"
        ]

    def test_first_page_missing(self):
        pages = prepared([(2, "watches", 2, None)])
        assert listings.check_pages(pages, self.BRANDS) == [
            "Beta (watches): pages [1] are not saved"
        ]

    def test_brand_and_watch_listings_are_checked_separately(self):
        pages = prepared([(1, "brand", 1, None), (1, "watches", 1, 2)])
        assert listings.check_pages(pages, self.BRANDS) == [
            "Acme (watches): pages [2] are not saved"
        ]

    def test_unknown_brand_is_named_by_its_id(self):
        pages = prepared([(9, "brand", 2, None)])
        assert listings.check_pages(pages, self.BRANDS) == ["9 (brand): pages [1] are not saved"]


class TestCheckAgainstTsv:
    """phones.tsv (the scraper's minimal parse) must agree with this parse."""

    def devices(self):
        def dev(slug, kind, year):
            return {"slug": slug, "derived": {"kind": kind}, "announcement": {"year": year}}

        return [dev("a-1", "phone", 2026), dev("b-2", "watch", 2024)]

    def write(self, data, text):
        data.mkdir(parents=True, exist_ok=True)
        (data / "phones.tsv").write_text(text, encoding="utf-8")

    @pytest.mark.usefixtures("data")
    def test_no_file_means_nothing_to_check(self):
        assert not listings.check_against_tsv(self.devices())

    def test_empty_file(self, data):
        self.write(data, "")
        assert not listings.check_against_tsv(self.devices())

    def test_header_only(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\n")
        assert not listings.check_against_tsv(self.devices())

    def test_agreeing_rows(self, data):
        self.write(
            data, "slug\tbrand\tkind\tannounced\na-1\tx\tphone\t2026 Jun\nb-2\ty\twatch\t2024\n"
        )
        assert not listings.check_against_tsv(self.devices())

    def test_unknown_phone(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\nzz-9\tx\tphone\t2026\n")
        assert listings.check_against_tsv(self.devices()) == [
            "phones.tsv: zz-9 is not on the parsed brand pages"
        ]

    def test_different_kind(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\na-1\tx\ttablet\t2026\n")
        assert listings.check_against_tsv(self.devices()) == [
            "phones.tsv: a-1 is a tablet, parsed as phone"
        ]

    def test_different_year(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\na-1\tx\tphone\t2025 Dec\n")
        assert listings.check_against_tsv(self.devices()) == [
            "phones.tsv: a-1 announced '2025 Dec', parsed otherwise"
        ]

    def test_incomplete_row(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\na-1\tx\n")
        (problem,) = listings.check_against_tsv(self.devices())
        assert problem.startswith("phones.tsv: a row is incomplete:")

    def test_blank_lines_are_ignored(self, data):
        self.write(data, "slug\tbrand\tkind\tannounced\n\na-1\tx\tphone\t2026\n\n")
        assert not listings.check_against_tsv(self.devices())


def valid_docs():
    """Brand, page and device documents as validate() receives them (pruned)."""
    brand = {
        "_schema": "gsmarena.brand/2",
        "id": 1,
        "slug": "acme",
        "name": "Acme",
        "listing_url": "https://www.gsmarena.com/acme-phones-1.php",
        "devices_declared": 1,
        "position": 1,
        "source": {"file": "listings/makers.html", "sha256": SHA, "downloaded_at": DOWNLOADED_AT},
    }
    page = {
        "_schema": "gsmarena.listing-page/1",
        "file": "listings/acme-p1.html",
        "url": "https://www.gsmarena.com/acme-p1.php",
        "brand_id": 1,
        "listing": "brand",
        "page": 1,
        "device_count": 1,
        "sha256": SHA,
        "downloaded_at": DOWNLOADED_AT,
    }
    device = listings.device_doc(
        brand, "acme_one-101", FULL_BLURB, "https://fdn2.gsmarena.com/a.jpg", "One"
    )
    device["occurrences"].append({"file": "listings/acme-p1.html", "page": 1, "position": 1})
    return {
        "brands": [brand],
        "pages": [page],
        "devices": [prune(device, FLAGS)],
    }


class TestValidate:
    """Every document must survive its Pydantic model unchanged."""

    def test_valid_documents_pass_and_are_dumped_by_the_models(self):
        out, errors = listings.validate(valid_docs())
        assert not errors
        assert out == valid_docs()
        assert list(out["devices"][0]) == [  # schema field order, _schema first
            "_schema", "slug", "gsmarena_id", "url", "brand_id", "brand", "name", "full_name",
            "image_url", "os", "blurb_type", "announcement", "specs", "derived", "occurrences",
        ]  # fmt: skip

    def test_invalid_document_is_reported_with_its_key_and_left_out(self):
        docs = valid_docs()
        docs["devices"][0]["blurb_type"] = "toaster"
        out, errors = listings.validate(docs)
        assert not out["devices"]
        assert len(errors) == 1 and errors[0].startswith("devices acme_one-101:")

    def test_explicit_null_is_invalid(self):
        docs = valid_docs()
        docs["brands"][0]["menu"] = None
        _, errors = listings.validate(docs)
        assert len(errors) == 1 and "null not allowed" in errors[0]

    def test_unknown_field_is_invalid(self):
        docs = valid_docs()
        docs["pages"][0]["extra"] = 1
        _, errors = listings.validate(docs)
        assert len(errors) == 1 and errors[0].startswith("pages listings/acme-p1.html:")

    def test_document_changed_by_the_model_is_an_error(self):
        # the models must not coerce: 1.0 would be accepted as the int 1 and change the JSON
        docs = valid_docs()
        docs["brands"][0]["position"] = 1.0
        _, errors = listings.validate(docs)
        assert errors == ["brands acme: changed by the model (types coerced?)"]

    def test_page_of_an_unknown_brand(self):
        docs = valid_docs()
        docs["pages"][0]["brand_id"] = 7
        _, errors = listings.validate(docs)
        assert errors == ["pages listings/acme-p1.html: brand_id not in brands"]

    def test_device_brand_name_must_match_the_index(self):
        docs = valid_docs()
        docs["devices"][0]["brand"] = "Other"
        _, errors = listings.validate(docs)
        assert errors == ["devices acme_one-101: brand does not match brands"]


class TestWrite:
    """Output is written as JSON Lines, atomically."""

    def test_writes_one_file_per_collection(self, data):
        listings.write({"brands": [{"a": "é"}, {"b": 1}], "pages": [], "devices": [{"c": [1]}]})
        parsed = data / "parsed"
        assert (parsed / "brands.jsonl").read_text(encoding="utf-8") == '{"a": "é"}\n{"b": 1}\n'
        assert (parsed / "pages.jsonl").read_text(encoding="utf-8") == ""
        assert (parsed / "devices.jsonl").read_text(encoding="utf-8") == '{"c": [1]}\n'
        assert sorted(p.name for p in parsed.iterdir()) == [
            "brands.jsonl",
            "devices.jsonl",
            "pages.jsonl",
        ]

    def test_replaces_old_files_and_leaves_no_part_files(self, data):
        (data / "parsed").mkdir(parents=True)
        (data / "parsed" / "brands.jsonl").write_text("old\n", encoding="utf-8")
        listings.write({"brands": [{"n": 1}]})
        assert (data / "parsed" / "brands.jsonl").read_text(encoding="utf-8") == '{"n": 1}\n'
        assert not list((data / "parsed").glob("*.part"))

    def test_failed_write_keeps_the_old_files_and_cleans_up(self, data):
        (data / "parsed").mkdir(parents=True)
        (data / "parsed" / "brands.jsonl").write_text("old\n", encoding="utf-8")
        with pytest.raises(TypeError):
            listings.write({"brands": [{"n": 1}], "pages": [{"bad": object()}]})
        assert (data / "parsed" / "brands.jsonl").read_text(encoding="utf-8") == "old\n"
        assert [p.name for p in (data / "parsed").iterdir()] == ["brands.jsonl"]


class TestReportHelpers:
    """get / coverage, and what the report prints."""

    def test_get_follows_a_dotted_path(self):
        doc = {"a": {"b": {"c": 1}}, "x": 5}
        assert listings.get(doc, "a.b.c") == 1
        assert listings.get(doc, "a.b") == {"c": 1}
        assert listings.get(doc, "a.z.c") is None
        assert listings.get(doc, "x.y") is None  # through a non-object
        assert listings.get(doc, "nope") is None

    def test_coverage_is_the_share_of_devices_with_the_field(self):
        devs = [{"full_name": "A", "specs": {"battery": {"mah": 1}}}, {"full_name": "B"}]
        cov = listings.coverage(devs)
        assert cov["full_name"] == 100
        assert cov["specs.battery"] == 50
        assert cov["os"] == 0
        assert set(cov) == set(listings.COVERAGE)

    def test_coverage_of_nothing_is_zero_not_a_crash(self):
        assert set(listings.coverage([]).values()) == {0}

    def test_report_counts_lists_short_brands_and_warnings(self, capsys):
        out = {
            "brands": [
                {"id": 1, "name": "Acme", "devices_declared": 3},
                {"id": 2, "name": "Beta", "devices_declared": 1},
            ],
            "devices": [
                {"brand_id": 1, "slug": "a-1", "warnings": ["features: unrecognized ['x']"]},
                {"brand_id": 1, "slug": "a-2"},
                {"brand_id": 2, "slug": "b-1", "warnings": ["blurb: missing", "features: y"]},
            ],
        }
        listings.report_counts(out)
        text = capsys.readouterr().out
        assert "warning: brands whose devices differ from the index count: Acme 2/3\n" in text
        assert "devices with warnings: 2 {'features': 2, 'blurb': 1}" in text
        assert "  a-1: features: unrecognized ['x']" in text
        assert "  b-1: blurb: missing" in text

    def test_report_counts_when_nothing_differs(self, capsys):
        out = {
            "brands": [{"id": 1, "name": "Acme", "devices_declared": 1}],
            "devices": [{"brand_id": 1, "slug": "a-1"}],
        }
        listings.report_counts(out)
        text = capsys.readouterr().out
        assert text.startswith("warning: brands whose devices differ from the index count: none")
        assert "devices with warnings: 0 {}" in text

    def test_report_coverage_marks_fields_at_90_percent(self, capsys):
        devs = [
            {
                "full_name": "A",
                "announcement": {"year": 2024},
                "derived": {"kind": "phone"},
            },
            {"announcement": {"year": 1999}, "derived": {"kind": "watch"}},
        ]
        listings.report_coverage(devs)
        text = capsys.readouterr().out
        assert "devices: all 2, 2023-2026 1, phones 1" in text
        full_name = next(ln for ln in text.splitlines() if ln.strip().startswith("full_name"))
        assert full_name.count("*") == 2  # 'all' is 50%, the range and its phones 100%
        assert "(* = 90% or more)" in text

    def test_report_free_text_lists_what_is_untyped(self, capsys):
        devs = [
            {
                "specs": {
                    "display": {"description": "weird screen"},
                    "chipset": {"name": "Mystery 1"},
                }
            },
            {
                "specs": {
                    "display": {"description": "TFT", "technology": "TFT"},
                    "chipset": {"name": "Dimensity 1", "vendor": "MediaTek"},
                }
            },
            {"specs": {}},
        ]
        listings.report_free_text(devs)
        text = capsys.readouterr().out
        assert "displays described in words: 2; typed: technology 1, colors 0" in text
        assert "[('weird screen', 1)]" in text
        assert "'MediaTek': 1" in text and "None: 1" in text
        assert "no vendor: [('Mystery 1', 1)]" in text


def test_prune_flags_are_the_documented_ones():
    # flags appear only when true, as the models and the README say
    assert FLAGS == {"image_is_placeholder", "placeholder", "certified", "touchscreen"}
    assert json.dumps(prune({"certified": False, "rating": "IP68"}, FLAGS)) == '{"rating": "IP68"}'
