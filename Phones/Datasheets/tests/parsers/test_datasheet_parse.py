"""From a row / a saved page to a document, and its validation (src/parsers/datasheets.py)."""

import json
from collections import Counter, defaultdict

import pytest

from src.parsers import datasheets as D
from src.parsers.text import prune

from .datasheet_fixtures import (
    PICTURE_URL,
    SHA256,
    make_row,
    provenance,
    rich_tables,
    save_phone,
    spec_page,
    table,
    write_devices,
)

SLUG = "acme_one-1234"


def new_stats():
    """The statistics main() hands to the parsers."""
    return {
        "unrecognized": Counter(),
        "errors": Counter(),
        "unparsed": defaultdict(list),
        "lost": defaultdict(list),
    }


def new_doc():
    """The part of a document parse_row() works on."""
    return {"slug": SLUG, "unrecognized_rows": [], "warnings": []}


def parsed_page(tmp_path, html, meta=None, slug=SLUG, brands=None):
    """Save `html` as a phone page and parse it: (document, stats)."""
    page = save_phone(tmp_path, slug, html, meta)
    stats = new_stats()
    brands = {slug: "Acme"} if brands is None else brands
    return D.parse_page(page, brands, stats), stats


class TestParseRow:
    """parse_row(): a typed field, an unrecognized row, or a warning."""

    def test_typed_field(self):
        """A known row is parsed and put at its path."""
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("196 g or 197 g", section="Body", label="Weight"), stats)
        assert doc["body"] == {
            "weight": [{"grams": 196, "scope": None}, {"grams": 197, "scope": None}]
        }
        assert not doc["warnings"] and not stats["lost"]

    def test_row_with_nothing_in_it_is_ignored(self):
        """No lines and no links: nothing to parse, nothing to report (even an unknown label)."""
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row(section="Body", label="Weight"), stats)
        D.parse_row(doc, make_row(section="Odd", label="Thing"), stats)
        assert doc == new_doc() and not stats["unrecognized"]

    def test_row_with_only_a_link_is_parsed(self):
        """A row with a link but no text still reaches its parser."""
        doc, stats = new_doc(), new_stats()
        row = make_row(section="Our Tests", label="Camera", links=[("piccmp.php3?a=1", "Photo")])
        D.parse_row(doc, row, stats)
        assert doc["tests"] == {"camera_samples": [{"path": "piccmp.php3?a=1", "text": "Photo"}]}

    def test_unknown_label_is_an_unrecognized_row(self):
        """The row is kept line by line (an empty label is None) and counted."""
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("a", "b", section="Odd", label="Thing", spec="thing"), stats)
        D.parse_row(doc, make_row("c", section="Odd", label="", spec=None), stats)
        assert doc["unrecognized_rows"] == [
            {"section": "Odd", "label": "Thing", "spec": "thing", "lines": ["a", "b"]},
            {"section": "Odd", "label": None, "spec": None, "lines": ["c"]},
        ]
        assert stats["unrecognized"] == {("Odd", "Thing"): 1, ("Odd", ""): 1}

    def test_parser_that_raises_is_a_warning(self, monkeypatch):
        """An exception in a parser does not stop the page: it is a warning and is counted."""

        def boom(_row):
            raise ValueError("bad cell")

        monkeypatch.setitem(D.FIELDS, ("Odd", "Boom"), ("odd.boom", boom))
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("x", section="Odd", label="Boom"), stats)
        # one warning, not a second "not parsed" one; the text is still listed as unparsed
        assert doc["warnings"] == ["Odd / Boom: parser error ValueError('bad cell')"]
        assert stats["errors"] == {("Odd", "Boom"): 1}
        assert stats["unparsed"] == {("Odd", "Boom"): ["x"]}
        assert "odd" not in doc

    def test_parser_returning_none_is_not_parsed(self):
        """None means the cell was not understood: warned, with the text, and not put."""
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("Class Z", section="EU LABEL", label="Energy"), stats)
        assert doc["warnings"] == ["EU LABEL / Energy: not parsed: Class Z"]
        assert stats["unparsed"] == {("EU LABEL", "Energy"): ["Class Z"]}
        assert "eu_label" not in doc

    def test_lost_token_is_recorded_with_slug_and_text(self, monkeypatch):
        """A parser that drops a word leaves a trace: slug, lost tokens and the cell text."""
        monkeypatch.setitem(D.FIELDS, ("Odd", "Lossy"), ("odd.lossy", lambda row: {"a": "kept"}))
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("kept gone 42", section="Odd", label="Lossy"), stats)
        assert stats["lost"] == {("Odd", "Lossy"): [(SLUG, "gone 42", "kept gone 42")]}
        assert doc["odd"] == {"lossy": {"a": "kept"}}
        assert not doc["warnings"]

    def test_dropped_links_are_warnings(self):
        """A link to another site is not kept, and each one is warned about."""
        doc, stats = new_doc(), new_stats()
        row = make_row(
            "$ 5",
            section="Misc",
            label="Price",
            links=[("https://other.com/x-price-1.php", "Prices")],
        )
        D.parse_row(doc, row, stats)
        assert doc["warnings"] == [
            "Misc / Price: link not kept (not a gsmarena page): https://other.com/x-price-1.php"
        ]
        assert doc["misc"]["price"]["page"] is None

    def test_replaced_value_is_a_warning(self):
        """Two rows giving different values for the same field: the later wins, with a warning."""
        doc, stats = new_doc(), new_stats()
        D.parse_row(doc, make_row("Android 14", section="Platform", label="OS"), stats)
        D.parse_row(doc, make_row("Android 15", section="Platform", label="OS"), stats)
        assert doc["platform"]["os"]["version"] == "15"
        assert doc["warnings"] == ["Platform / OS: version replaced by a later row"]

    def test_same_value_twice_is_not_a_warning(self):
        """The same value again changes nothing."""
        doc, stats = new_doc(), new_stats()
        for _ in range(2):
            D.parse_row(doc, make_row("Android 14", section="Platform", label="OS"), stats)
        assert not doc["warnings"]


class TestParsePage:
    """parse_page(): a whole saved page -> a document (before pruning)."""

    def test_header(self, tmp_path):
        """Identity, provenance, picture and comment."""
        html = spec_page(
            comment="Versions: A1 (Intl)<br>Preliminary specifications", name=" Acme\n One "
        )
        doc, _ = parsed_page(tmp_path, html)
        assert doc["_schema"] == "gsmarena.datasheet/1"
        assert (doc["slug"], doc["gsmarena_id"]) == (SLUG, 1234)
        assert doc["url"] == f"https://www.gsmarena.com/{SLUG}.php"
        assert (doc["brand"], doc["name"]) == ("Acme", "Acme One")
        assert doc["source"] == {
            "file": f"phones/{SLUG}.html",
            "origin": "wayback",
            "snapshot": "2026-09-30T18:11:02Z",
            "snapshot_url": "https://web.archive.org/web/20260930181102/"
            + f"https://www.gsmarena.com/{SLUG}.php",
            "accepted_because": "capture taken >= 1 year after announcement (2025 Mar)",
            "downloaded_at": "2026-11-14T17:54:59Z",
            "sha256": SHA256,
        }
        assert doc["picture"] == {
            "url": PICTURE_URL,
            "file": "images/acme-one.jpg",
            "pictures_page": "acme_one-pictures-1234.php",
        }
        assert doc["comment"] == {
            "versions": [{"model": "A1", "scope": "Intl"}],
            "previously_rumored_as": [],
            "notes": ["Preliminary specifications"],
        }
        assert not doc["unrecognized_rows"] and not doc["warnings"]

    def test_live_page_without_snapshot_data(self, tmp_path):
        """A page downloaded live has no snapshot; an empty acceptance reason is None;
        a brand missing from the listings is None."""
        meta = {
            "source": "live",
            "downloaded_at": "2026-11-14T17:54:59Z",
            "sha256": SHA256,
            "accepted_because": "",
        }
        doc, _ = parsed_page(tmp_path, spec_page(picture_src=None), meta, brands={})
        assert doc["source"]["origin"] == "live"
        assert doc["source"]["snapshot"] is None and doc["source"]["snapshot_url"] is None
        assert doc["source"]["accepted_because"] is None
        assert doc["picture"] is None and doc["comment"] is None
        assert doc["brand"] is None

    def test_battery_the_headline_names_comes_first(self, tmp_path):
        """vivo X500 Pro (issue 28): '5300 mAh or 6510 mAh', headline 6510 -> 6510 first."""
        html = spec_page(
            table("Battery", ("Type", "Si/C Li-Ion 5300 mAh or 6510 mAh", "batdescription1")),
            battery_headline="6510",
        )
        doc, _ = parsed_page(tmp_path, html)
        assert [(t["mah"], t["chemistry"]) for t in doc["battery"]["type"]] == [
            (6510, "Si/C Li-Ion"),
            (5300, "Si/C Li-Ion"),
        ]

    def test_page_that_is_not_utf8_is_still_read(self, tmp_path):
        """Undecodable bytes are replaced, the rest of the page is parsed."""
        html = spec_page(table("Body", ("Weight", "199 g", "weight")), name="Acme One")
        page = save_phone(tmp_path, SLUG, html)
        page.write_bytes(page.read_bytes().replace(b"Acme One", b"Acme \xffOne"))
        doc = D.parse_page(page, {SLUG: "Acme"}, new_stats())
        assert doc["name"] == "Acme \ufffdOne"
        assert doc["body"]["weight"] == [{"grams": 199, "scope": None}]

    def test_the_rich_page_is_parsed_into_every_section(self, tmp_path):
        """Every family of rows is parsed and put in its section of the document."""
        doc, stats = parsed_page(tmp_path, spec_page(*rich_tables()))
        doc = prune(doc, D.FLAGS)
        assert doc["network"] == {
            "technologies": ["GSM", "HSPA", "LTE", "5G"],
            "bands_4g": [
                {"scope": "International", "bands": ["1", "3", "7"]},
                {"scope": "USA", "bands": ["1", "2"]},
            ],
            "speed": [{"name": "HSPA"}, {"name": "LTE", "detail": "CA"}, {"name": "5G"}],
        }
        assert doc["launch"] == {
            "announced": {"date": {"year": 2024, "month": 1, "day": 17}},
            "status": {"state": "available", "released": {"year": 2024, "month": 1, "day": 24}},
        }
        assert doc["body"]["weight"] == [{"grams": 196}, {"grams": 197}]
        assert doc["body"]["sim"][1] == {"slots": ["Nano-SIM", "Nano-SIM"], "scope": "CN"}
        assert doc["body"]["ingress"] == [
            {
                "ratings": ["IP68"],
                "description": "dust tight and water resistant (immersible up to 1.5m)",
            }
        ]
        assert doc["body"]["other"] == [{"name": "Armor Aluminum 2"}]
        assert doc["display"]["type"] == {
            "technology": "LTPO AMOLED",
            "refresh_hz": [120],
            "hdr": ["HDR10+"],
            "brightness": [{"nits": 2600, "mode": "peak"}],
        }
        assert doc["display"]["resolution"] == {
            "width_px": 1080,
            "height_px": 2400,
            "aspect_ratio": "20:9",
            "ppi": 395,
        }
        assert doc["platform"]["os"] == {
            "name": "Android",
            "version": "14",
            "major_upgrades": 7,
            "skin": "One UI 6.1",
        }
        assert doc["platform"]["cpu"][0]["cores"] == 10
        assert doc["memory"]["card_slot"] == [{"present": False}]
        assert doc["memory"]["storage_type"] == [{"name": "UFS 4.0"}]
        assert len(doc["memory"]["internal"]) == 2
        assert doc["main_camera"]["count"] == "Triple"
        assert [m["mp"] for m in doc["main_camera"]["modules"]] == [50, 10]
        assert doc["main_camera"]["video"][0] == {"resolution": "4K", "fps": [30, 60]}
        assert doc["selfie_camera"]["modules"][0]["mp"] == 12
        assert doc["sound"] == {
            "loudspeaker": {"present": True, "stereo": True},
            "jack_3_5mm": "no",
        }
        assert doc["comms"]["bluetooth"]["version"] == "5.3"
        assert doc["comms"]["radio"] == {"present": False}
        assert doc["features"]["sensors"][0]["name"] == "Fingerprint"
        assert doc["battery"]["charging"][1] == {"method": "wireless", "watts": 15}
        assert doc["misc"]["price"]["page"] == "acme_one-price-1234.php"
        assert doc["misc"]["sar_us"] == {"head_w_kg": 1.19, "body_w_kg": 1.2}
        assert doc["eu_label"] == {
            "energy_class": "A",
            "battery_endurance": "41:00",
            "battery_cycles": 2000,
        }
        assert [r["label"] for r in doc["unrecognized_rows"]] == ["Thing"]
        assert doc["unrecognized_rows"][0]["lines"] == ["a", "b"]
        assert "warnings" not in doc  # nothing to warn about: pruned away
        assert not stats["unparsed"] and not stats["lost"] and not stats["errors"]

    def test_tests_section_by_products_are_in_place(self, tmp_path):
        """The links of the test rows, the camera samples and the popup values after finish()."""
        doc, _ = parsed_page(tmp_path, spec_page(*rich_tables()))
        tests = prune(doc, D.FLAGS)["tests"]
        assert tests["display_nits"] == 1452 and tests["loudspeaker_lufs"] == -25.0
        assert tests["camera_samples"] == {"path": "piccmp.php3?a=1", "text": "Photo"}
        assert [link["text"] for link in tests["links"]] == [
            "1452 nits max brightness (measured)",
            "-25.0 LUFS (Very good)",
            "Video",
        ]
        assert tests["battery"]["web"] == "10:45" and tests["battery"]["review"]["path"].endswith(
            "#bt"
        )

    def test_rich_page_validates(self, tmp_path):
        """The pruned document passes the model, and the model changes nothing in it."""
        doc, _ = parsed_page(tmp_path, spec_page(*rich_tables()))
        valid, errors = D.validate([prune(doc, D.FLAGS)])
        assert not errors and len(valid) == 1

    def test_warnings_from_the_page(self, tmp_path):
        """Unparsed cells, a bad picture link and a dropped link all end in warnings."""
        html = spec_page(
            table(
                "Misc",
                ("Price", '<a href="https://other.com/x-price-1.php">$ 5</a>', "price"),
                ("SAR", "N/A", "sar-us"),
            ),
            table("EU LABEL", ("Energy", "Class Z")),
            table("Display", ("Size", "huge", "displaysize")),
            picture_href="https://other.com/pics.php",
            picture_src="//fdn2.gsmarena.com/a.jpg",
        )
        doc, stats = parsed_page(tmp_path, html)
        assert doc["picture"]["url"] == "https://fdn2.gsmarena.com/a.jpg"
        assert doc["warnings"] == [
            "picture: link to the pictures not kept: https://other.com/pics.php",
            "Misc / Price: link not kept (not a gsmarena page): https://other.com/x-price-1.php",
            "EU LABEL / Energy: not parsed: Class Z",
            "display.size not parsed: huge",
            "misc.sar_us: N/A",
        ]
        assert stats["unparsed"] == {("EU LABEL", "Energy"): ["Class Z"]}

    @pytest.mark.parametrize(
        "slug, exc",
        [("acme_one-1234", FileNotFoundError), ("noid", IndexError), ("acme-xyz", ValueError)],
    )
    def test_unreadable_page_raises(self, tmp_path, slug, exc):
        """A missing provenance file or a slug with no id cannot be parsed: main() reports it."""
        page = tmp_path / f"{slug}.html"
        page.write_text(spec_page(), encoding="utf-8")
        if slug != "acme_one-1234":
            page.with_suffix(".json").write_text(json.dumps(provenance(slug)), encoding="utf-8")
        with pytest.raises(exc):
            D.parse_page(page, {}, new_stats())

    def test_provenance_without_required_keys_raises(self, tmp_path):
        """The origin and the hash are required in the provenance file."""
        page = save_phone(tmp_path, SLUG, spec_page(), meta={"downloaded_at": "x"})
        with pytest.raises(KeyError):
            D.parse_page(page, {}, new_stats())


class TestHeadlineFirst:
    """headline_first(): the battery gsmarena headlines leads the unscoped alternatives."""

    @staticmethod
    def order(types, headline):
        """The capacities of `types` after headline_first()."""
        doc = {"battery": {"type": [dict(t) for t in types]}}
        D.headline_first(doc, headline)
        return [t.get("mah") for t in doc["battery"]["type"]]

    @pytest.mark.parametrize(
        "mahs, headline, expected",
        [
            ([5300, 6510], "6510", [6510, 5300]),
            ([5300, 6510], "5300", [5300, 6510]),  # already first
            ([6750, 7800, 8000], "8000", [8000, 6750, 7800]),  # the others keep their order
            ([5300, 6510], "7000", [5300, 6510]),  # a headline none of them has: nothing known
            ([5300, 6510], "", [5300, 6510]),  # no headline on the page
            ([5300, 6510], "n/a", [5300, 6510]),  # not a number
            ([5300], "6510", [5300]),  # one battery: nothing to order
        ],
    )
    def test_unscoped_alternatives(self, mahs, headline, expected):
        """Without a market on any of them, the headline decides which is first."""
        assert self.order([{"mah": m} for m in mahs], headline) == expected

    def test_a_market_keeps_the_pages_order(self):
        """'7150 mAh - EU | 8000 mAh - Global', headline 8000: Europe stays first."""
        types = [{"mah": 7150, "scope": "EU"}, {"mah": 8000, "scope": "Global"}]
        assert self.order(types, "8000") == [7150, 8000]

    def test_one_market_is_enough_to_keep_the_order(self):
        """'7000 mAh | 6500 mAh - Europe only': the page said who gets which."""
        types = [{"mah": 7000}, {"mah": 6500, "scope": "Europe only"}]
        assert self.order(types, "6500") == [7000, 6500]

    @pytest.mark.parametrize("doc", [{}, {"battery": {}}, {"battery": {"type": []}}])
    def test_no_battery_types(self, doc):
        """A page without a battery type is left as it is."""
        D.headline_first(doc, "6510")
        assert doc in ({}, {"battery": {}}, {"battery": {"type": []}})


class TestValidate:
    """validate(): the model accepts the document and returns it unchanged."""

    @staticmethod
    def minimal(tmp_path):
        """A pruned minimal document."""
        doc, _ = parsed_page(tmp_path, spec_page())
        return prune(doc, D.FLAGS)

    def test_valid_document_is_returned(self, tmp_path):
        """What comes out is the model's dump, equal to the input."""
        doc = self.minimal(tmp_path)
        valid, errors = D.validate([doc])
        assert not errors and valid == [doc]

    def test_invalid_document_is_reported_by_slug(self, tmp_path):
        """A document the model rejects is left out with its slug in the message."""
        doc = self.minimal(tmp_path)
        del doc["launch"]
        valid, errors = D.validate([doc])
        assert not valid
        assert len(errors) == 1 and errors[0].startswith(f"{SLUG}: ") and "launch" in errors[0]

    def test_document_changed_by_the_model_is_reported(self, tmp_path):
        """A value the model would coerce (a string id) is an error: the parse must be exact."""
        doc = self.minimal(tmp_path)
        doc["gsmarena_id"] = "1234"
        valid, errors = D.validate([doc])
        assert not valid
        assert errors == [f"{SLUG}: changed by the model (types coerced?)"]

    def test_good_and_bad_documents_are_separated(self, tmp_path):
        """One bad document does not hold back the others."""
        good, bad = self.minimal(tmp_path), self.minimal(tmp_path)
        bad["slug"] = "bad-1"
        bad["brand"] = ""
        valid, errors = D.validate([bad, good])
        assert valid == [good] and len(errors) == 1


class TestSavedPagesAndBrands:
    """The files the parser reads."""

    def test_saved_pages_need_their_provenance_file(self, tmp_path, monkeypatch):
        """A page being written (no .json yet) is not listed; the list is sorted."""
        monkeypatch.setattr(D, "PHONES_DIR", tmp_path)
        for slug in ("b-2", "a-1"):
            save_phone(tmp_path, slug, "<html></html>")
        (tmp_path / "c-3.html").write_text("<html></html>", encoding="utf-8")
        (tmp_path / "d-4.json").write_text("{}", encoding="utf-8")
        assert [p.name for p in D.saved_pages()] == ["a-1.html", "b-2.html"]

    def test_load_brands(self, tmp_path, monkeypatch):
        """slug -> brand name, from the listings output."""
        devices = tmp_path / "devices.jsonl"
        write_devices(devices, {"a-1": "Acme", "b-2": "Bolt"})
        monkeypatch.setattr(D, "DEVICES_JSONL", devices)
        assert D.load_brands() == {"a-1": "Acme", "b-2": "Bolt"}


class TestReport:
    """report(): what was not recognized, lost or warned about."""

    def test_report_lists_every_problem_kind(self, capsys):
        """Counts first, then the details of each kind."""
        stats = new_stats()
        stats["unrecognized"][("Odd", "Thing")] += 3
        stats["errors"][("Body", "Weight")] += 1
        stats["unparsed"][("EU LABEL", "Energy")].append("Class Z")
        stats["lost"][("Platform", "GPU")].append((SLUG, "foo bar foo", "Foo bar foo"))
        docs = [
            {
                "warnings": [
                    "Body / Weight: not parsed: x",
                    "Body / Weight: not parsed: y",
                    "picture: z",
                ]
            },
            {"warnings": []},
            {},
        ]
        D.report(docs, stats)
        out = capsys.readouterr().out
        assert "unrecognized rows: 3" in out
        assert "('Odd', 'Thing')" in out
        assert "parser errors: 1" in out
        assert "('EU LABEL', 'Energy')  e.g. 'Class Z'" in out
        assert "('Platform', 'GPU')  [('foo', 2), ('bar', 1)]" in out
        assert "documents with warnings: 1" in out
        assert "     2  Body / Weight" in out and "     1  picture" in out

    def test_report_with_nothing_to_report(self, capsys):
        """Zero counts, and no detail lines."""
        D.report([], new_stats())
        out = capsys.readouterr().out
        assert "unrecognized rows: 0" in out and "parser errors: 0" in out
        assert "documents with warnings: 0" in out
