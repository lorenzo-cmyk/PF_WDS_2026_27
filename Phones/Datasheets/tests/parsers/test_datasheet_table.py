"""The HTML side of datasheets.py: the spec table into rows (TableParser, Row, clean)."""

import pytest

from src.parsers import datasheets as D

from .datasheet_fixtures import PICTURE_URL, spec_page, table


def parse(html):
    """Feed a page to a TableParser."""
    tp = D.TableParser()
    tp.feed(html)
    return tp


def rows_of(*tables, **kwargs):
    """The rows of a synthetic page, as (section, label, spec, lines)."""
    tp = parse(spec_page(*tables, **kwargs))
    return [(r.section, r.label, r.spec, r.lines) for r in tp.rows]


class TestClean:
    """Whitespace of the cells."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("a\xa0b", "a b"),
            ("a\u2009b", "a b"),
            ("a\u200bb", "ab"),
            ("  a \n b\t", "a b"),
            ("", ""),
        ],
    )
    def test_clean(self, text, expected):
        """Non-breaking and thin spaces are spaces, a zero-width space vanishes."""
        assert D.clean(text) == expected


class TestRow:
    """The row object."""

    def test_text_joins_the_lines(self):
        """The token check works on the lines joined by a space."""
        row = D.Row("Body", "Weight", "weight")
        row.lines = ["190 g", "(glass)"]
        assert row.text() == "190 g (glass)"
        assert (row.links, row.attrs, row.dropped) == ([], {}, [])


class TestPageHeader:
    """The name, the picture and the note, wherever the table is not."""

    def test_name_and_picture(self):
        """The h1 is the name; the main picture is the image URL and its pictures page."""
        tp = parse(spec_page(name="Acme  One\n"))
        assert tp.name.strip() == "Acme  One"
        assert tp.picture == {"page": "acme_one-pictures-1234.php", "url": PICTURE_URL}

    def test_battery_headline(self):
        """The mAh of the box above the table is kept; the table's rows are not disturbed."""
        tp = parse(spec_page(table("Battery", ("Type", "Li-Ion 100 mAh")), battery_headline="6510"))
        assert tp.battery_headline == "6510"
        assert [(r.label, r.lines) for r in tp.rows] == [("Type", ["Li-Ion 100 mAh"])]
        assert tp.name.strip() == "Acme One"

    def test_no_battery_headline(self):
        """A page without the box has no headline."""
        assert parse(spec_page()).battery_headline == ""

    def test_no_picture(self):
        """A page with no main picture leaves the picture empty."""
        assert parse(spec_page(picture_src=None)).picture == {}

    def test_only_the_first_image_after_the_marker_is_the_picture(self):
        """Later images (related devices) are not the main picture."""
        extra = '<img src="https://example.com/other.jpg">'
        tp = parse(spec_page(outside=extra))
        assert tp.picture["url"] == PICTURE_URL

    def test_an_image_after_an_empty_photo_block_is_not_the_picture(self):
        """The photo block has a link and no image: an image further down (an ad, a related
        phone) is not the phone's picture."""
        extra = '<img src="https://example.com/ad.jpg">'
        tp = parse(
            spec_page(picture_src=None, outside=extra).replace(
                '<div class="center-stage">',
                '<div class="center-stage"><div class="specs-photo-main">'
                '<a href="acme_one-pictures-1234.php">More pictures</a></div>',
            )
        )
        assert "url" not in tp.picture and tp.picture["page"] == "acme_one-pictures-1234.php"

    def test_comment_lines(self):
        """The note above the table: one entry per line break."""
        tp = parse(spec_page(comment="Versions: A1 (International)<br>Previously rumored as X"))
        assert tp.comment == ["Versions: A1 (International)", "Previously rumored as X"]

    def test_no_comment(self):
        """No note: no comment."""
        assert not parse(spec_page()).comment


class TestTable:
    """Which rows are read, and how."""

    def test_rows_of_a_section(self):
        """A table gives one row per label: section, label (nbsp is a space), spec, lines."""
        rows = rows_of(
            table(
                "Body",
                ("Weight", "199 g (7.02 oz)", "weight"),
                ("Build", "Glass front, glass back", "build"),
            )
        )
        assert rows == [
            ("Body", "Weight", "weight", ["199 g (7.02 oz)"]),
            ("Body", "Build", "build", ["Glass front, glass back"]),
        ]

    def test_only_inside_specs_list(self):
        """Tables before and after div#specs-list (summary boxes, related devices) are ignored."""
        rows = rows_of(table("Body", ("Weight", "199 g", "weight")))
        assert [r[0] for r in rows] == ["Body"]

    def test_nested_div_does_not_end_the_table(self):
        """The table ends at the div that closes specs-list, not at an inner div."""
        html = spec_page(
            table("Body", ("Weight", "1 g", "weight")),
            '<div class="x"><b>y</b></div>',
            table("Battery", ("Type", "Li-Po 100 mAh", "batdescription1")),
        )
        assert [r.section for r in parse(html).rows] == ["Body", "Battery"]

    def test_br_and_bullets_make_lines(self):
        """A <br> and the '·' bullets split the cell into lines; nbsp and thin spaces are spaces."""
        rows = rows_of(
            table(
                "Body",
                ("SIM", "· Nano-SIM + eSIM - INT<br>· Nano-SIM&nbsp;- CN", "sim"),
                ("Weight", "190&thinsp;g<br />195 g", "weight"),
            )
        )
        assert rows[0][3] == ["Nano-SIM + eSIM - INT", "Nano-SIM - CN"]
        assert rows[1][3] == ["190 g", "195 g"]

    def test_parenthesis_line_continues_the_line_above(self):
        """'<br>(vertical water sprays)' is not a line of its own."""
        rows = rows_of(table("Body", ("", "IP68 dust tight<br>(1.5m for 30 min)", "bodyother")))
        assert rows[0][3] == ["IP68 dust tight (1.5m for 30 min)"]

    def test_link_text_stays_in_the_line_and_links_are_collected(self):
        """The text of a link is part of the cell; real links are kept, '#' ones are not."""
        tp = parse(
            spec_page(
                table(
                    "Body",
                    (
                        "SIM",
                        'Nano-SIM + <a href="glossary.php3?term=esim"> eSIM </a>'
                        ' + <a href="#">x</a>',
                        "sim",
                    ),
                )
            )
        )
        row = tp.rows[0]
        assert row.lines == ["Nano-SIM + eSIM + x"]
        assert row.links == [("glossary.php3?term=esim", "eSIM")]

    def test_link_left_open_at_the_end_of_the_cell(self):
        """Sloppy markup: a link closed after its cell is not attached to any row."""
        html = spec_page(
            '<table><tr><th scope="row">Body</th><td class="ttl">Weight</td>'
            '<td class="nfo" data-spec="weight"><a href="x.php">199 g</td></a></tr></table>'
        )
        row = parse(html).rows[0]
        assert row.lines == ["199 g"] and not row.links

    def test_spec_attribute_on_an_inner_element(self):
        """The network technology puts data-spec on the link inside the cell."""
        html = spec_page(
            '<table><tr><th scope="row">Network</th><td class="ttl">Technology</td>'
            '<td class="nfo"><a href="#" data-spec="nettech">GSM / LTE</a></td></tr></table>'
        )
        row = parse(html).rows[0]
        assert (row.spec, row.lines) == ("nettech", ["GSM / LTE"])
        assert not row.links

    def test_battery_attributes(self):
        """data-battery* attributes of the cell's elements are kept."""
        html = spec_page(
            table(
                "Our Tests",
                (
                    "Battery",
                    '<a href="x-review-1p3.php#bt" data-battery2="1:00_2:00_3:00_4:00">'
                    "Active use score 2:00h</a>",
                    "batlife2",
                ),
            )
        )
        row = parse(html).rows[0]
        assert row.attrs == {"data-battery2": "1:00_2:00_3:00_4:00"}
        assert row.links == [("x-review-1p3.php#bt", "Active use score 2:00h")]

    def test_untitled_row_continues_the_row_above(self):
        """A row with no label in the same section adds its lines to the row above."""
        rows = rows_of(
            table(
                "Network",
                ("2G bands", "GSM 850 / 900", "net2g"),
                ("", "CDMA 800 / 1900"),
                ("3G bands", "HSDPA 850", "net3g"),
            )
        )
        assert rows[0] == ("Network", "2G bands", "net2g", ["GSM 850 / 900", "CDMA 800 / 1900"])
        assert rows[1][1] == "3G bands"

    def test_untitled_rows_of_another_section_start_a_row(self):
        """The row above must be in the same section to be continued."""
        rows = rows_of(
            table("Network", ("Speed", "5G", "speed")),
            table("Body", ("", "IP68", "bodyother")),
        )
        assert [(r[0], r[1]) for r in rows] == [("Network", "Speed"), ("Body", "")]

    @pytest.mark.parametrize(
        "spec", ["bodyother", "memoryother", "displayother", "featuresother", "optionalother"]
    )
    def test_untitled_fields_of_their_own_are_new_rows(self, spec):
        """These untitled rows are fields, not continuations (even right below a row)."""
        rows = rows_of(table("S", ("Label", "a", "x"), ("", "b", spec)))
        assert [(r[1], r[3]) for r in rows] == [("Label", ["a"]), ("", ["b"])]

    def test_untitled_camera_rows_are_new_rows(self):
        """data-spec 'cam...' untitled rows (the camera modules) are rows of their own."""
        rows = rows_of(
            table("Main Camera", ("Triple", "50 MP", "cam1modules"), ("", "12 MP", "cam1modules"))
        )
        assert len(rows) == 2

    def test_untitled_first_row_has_nothing_to_continue(self):
        """An untitled row with no row above it is a row of its own."""
        rows = rows_of(table("Body", ("", "text")))
        assert rows == [("Body", "", None, ["text"])]

    def test_empty_cells_have_no_lines(self):
        """Empty cells and a lone bullet give a row with no lines."""
        rows = rows_of(table("Body", ("Weight", "", "weight"), ("Build", "·", "build")))
        assert [r[3] for r in rows] == [[], []]
