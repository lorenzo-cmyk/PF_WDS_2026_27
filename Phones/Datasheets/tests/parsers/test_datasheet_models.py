"""The datasheet document model (src/parsers/datasheet_models.py): what it accepts and rejects.

Absent means "the page does not give it": nulls, unknown fields, empty lists and the values
that break a field's pattern are errors, so the parser cannot write a loose document."""

import copy

import pytest
from pydantic import ValidationError

from src.parsers.datasheet_models import Datasheet

SLUG = "acme_one-1234"
DELETE = object()  # the value that removes a key in changed()


def minimal() -> dict:
    """The smallest valid document: the header, the source and the launch section."""
    return {
        "_schema": "gsmarena.datasheet/1",
        "slug": SLUG,
        "gsmarena_id": 1234,
        "url": f"https://www.gsmarena.com/{SLUG}.php",
        "brand": "Acme",
        "name": "Acme One",
        "source": {
            "file": f"phones/{SLUG}.html",
            "origin": "live",
            "downloaded_at": "2026-11-14T17:54:59Z",
            "sha256": "ab" * 32,
        },
        "launch": {
            "announced": {"date": {"year": 2024, "month": 1, "day": 17}},
            "status": {"state": "available"},
        },
    }


def changed(path, value, base=None):
    """A copy of the document with `value` set at the dotted `path` (a list index is a number);
    the value `DELETE` removes the key instead."""
    doc = copy.deepcopy(base or minimal())
    keys = path.split(".")
    node = doc
    for key in keys[:-1]:
        node = node[int(key)] if isinstance(node, list) else node.setdefault(key, {})
    last = int(keys[-1]) if isinstance(node, list) else keys[-1]
    if value is DELETE:
        del node[last]
    else:
        node[last] = value
    return doc


def accepted(doc):
    """Validate; return the model."""
    return Datasheet.model_validate(doc)


class TestValidDocuments:
    """What is accepted, and comes out unchanged."""

    def test_minimal_document_round_trips(self):
        """Dumped with aliases and without absent fields, it equals the input."""
        doc = minimal()
        assert accepted(doc).model_dump(by_alias=True, exclude_none=True) == doc

    def test_numbers_keep_the_type_they_were_written_with(self):
        """256 stays an int and 6.7 a float: a plain float field would write 256.0."""
        doc = changed("memory", {"internal": [{"storage": {"amount": 256, "unit": "GB"}}]})
        doc = changed("display", {"type": {}, "size": {"inches": 6.7}}, doc)
        dumped = accepted(doc).model_dump(by_alias=True, exclude_none=True)
        amount = dumped["memory"]["internal"][0]["storage"]["amount"]
        assert amount == 256 and isinstance(amount, int)
        assert isinstance(dumped["display"]["size"]["inches"], float)

    def test_a_full_section_is_accepted(self):
        """A section with typed values of several kinds validates and is not rewritten."""
        doc = changed(
            "battery",
            {
                "type": [{"chemistry": "Li-Ion", "mah": 4900, "removable": True}],
                "charging": [
                    {"method": "reverse wireless", "watts": 4.5, "times": ["50% in 30 min"]}
                ],
                "bypass_charging": True,
            },
        )
        doc = changed(
            "tests",
            {"battery": {"score": "12:30h", "calls": "31:14"}, "loudspeaker_lufs": -25.7},
            doc,
        )
        doc = changed("eu_label", {"energy_class": "A", "battery_endurance": "41:00"}, doc)
        assert accepted(doc).model_dump(by_alias=True, exclude_none=True) == doc

    def test_json_schema_names_the_document(self):
        """The schema written to schema/ is titled and has the aliased `_schema` property."""
        schema = Datasheet.model_json_schema(by_alias=True)
        assert schema["title"] == "gsmarena.datasheet/1"
        assert "_schema" in schema["properties"]
        assert schema["additionalProperties"] is False


class TestRejectedDocuments:
    """What is refused, with the field that is wrong."""

    @pytest.mark.parametrize(
        "path, value",
        [
            ("_schema", "gsmarena.datasheet/2"),
            ("slug", "no-id-here"),  # must end with -<id>
            ("slug", "a/b-1"),
            ("slug", ".hidden-1"),
            ("gsmarena_id", 0),
            ("url", "https://example.com/x-1.php"),
            ("url", "https://www.gsmarena.com/x-1.html"),
            ("brand", ""),
            ("name", ""),
            ("source.file", "pages/x.html"),
            ("source.origin", "cache"),
            ("source.snapshot", "2026-09-30"),
            ("source.snapshot_url", "https://example.com/x"),
            ("source.sha256", "ABC"),
            ("source.downloaded_at", "yesterday"),
        ],
    )
    def test_header_and_source(self, path, value):
        """Identity and provenance fields have strict shapes."""
        with pytest.raises(ValidationError) as err:
            accepted(changed(path, value))
        assert path.split(".")[-1] in str(err.value)

    @pytest.mark.parametrize(
        "path, value",
        [
            ("brand", None),  # an explicit null
            ("picture", None),
            ("launch.status.state", None),
        ],
    )
    def test_null_is_refused_omit_the_field_instead(self, path, value):
        """Absent fields are omitted from the document, never null."""
        with pytest.raises(ValidationError, match="null not allowed"):
            accepted(changed(path, value))

    def test_unknown_field_is_refused(self):
        """No extra fields anywhere: a new kind of cell must get a field first."""
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            accepted(changed("surprise", 1))
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            accepted(changed("launch.status.surprise", 1))

    @pytest.mark.parametrize("key", ["launch", "brand", "slug", "source"])
    def test_required_fields(self, key):
        """A document needs its identity, its source and the launch section."""
        with pytest.raises(ValidationError, match="Field required"):
            accepted(changed(key, DELETE))

    @pytest.mark.parametrize(
        "path, value",
        [
            ("network", {"technologies": []}),  # an empty list is not "absent"
            ("launch.announced", {"notes": []}),
            ("launch.status", {"state": "sold"}),
            ("launch.announced.date", {"year": 1980}),
            ("launch.announced.date", {"year": 2025, "quarter": 5}),
            ("launch.announced.date", {"year": 2025, "month": 13}),
            ("body", {"weight": [{"grams": 0}]}),  # numbers must be positive
            ("body", {"weight": [{"grams": 190, "scope": ""}]}),
            ("body", {"ingress": [{"ratings": ["IP6"]}]}),
            ("body", {"ingress": [{"ratings": []}]}),
            ("body", {"sim": [{"slots": []}]}),
            ("display", {"type": {"brightness": [{"nits": 100, "footnote": False}]}}),
            (
                "display",
                {
                    "type": {},
                    "resolution": {"width_px": 10, "height_px": 20, "aspect_ratio": "20-9"},
                },
            ),
            ("memory", {"internal": [{"storage": {"amount": 1, "unit": "PB"}}]}),
            ("main_camera", {"count": "Sextuple"}),
            ("main_camera", {"modules": [{"ois": False}]}),
            ("comms", {"wlan": {}}),  # `present` is required
            ("battery", {"charging": [{"method": "teleport"}]}),
            ("misc", {"price": {"amounts": []}}),
            ("misc", {"price": {"amounts": [{"currency": "usd", "amount": 5}]}}),
            (
                "misc",
                {"price": {"amounts": [{"currency": "USD", "amount": 5}], "page": "dir/x.php"}},
            ),
            ("tests", {"battery": {"score": "1h", "calls": "1:60"}}),
            ("tests", {"links": [{"path": "x.html"}]}),
            ("eu_label", {"energy_class": "H"}),
            ("eu_label", {"battery_endurance": "41h"}),
        ],
    )
    def test_section_values(self, path, value):
        """Lists are never empty, flags are only true, numbers positive, formats exact."""
        with pytest.raises(ValidationError):
            accepted(changed(path, value))

    @pytest.mark.parametrize(
        "path, value",
        [
            ("picture", {"url": "ftp://x/a.jpg"}),
            ("picture", {"url": "https://x/a.jpg", "file": "pictures/a.jpg"}),
            ("picture", {"url": "https://x/a.jpg", "pictures_page": "x.html"}),
            ("comment", {"versions": [{"model": ""}]}),
            ("unrecognized_rows", [{"section": "Odd", "lines": []}]),
            ("warnings", []),
        ],
    )
    def test_furniture(self, path, value):
        """The picture, the note, the unrecognized rows and the warnings are as strict."""
        with pytest.raises(ValidationError):
            accepted(changed(path, value))
