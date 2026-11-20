"""The shared Pydantic base and field types (src/parsers/base_models.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src.parsers.base_models import (
    GsmarenaUrl,
    Model,
    PosInt,
    PosNumber,
    Sha256,
    Slug,
    Text,
    Timestamp,
)


class Sample(Model):
    """A model using every shared field type."""

    pos: PosInt | None = None
    text: Text | None = None
    sha: Sha256 | None = None
    when: Timestamp | None = None
    slug: Slug | None = None
    url: GsmarenaUrl | None = None
    number: PosNumber | None = None


def accepted(**kw):
    """The model built from `kw`."""
    return Sample.model_validate(kw)


def rejected(**kw):
    """Assert that `kw` is an invalid document."""
    with pytest.raises(ValidationError):
        Sample.model_validate(kw)


class TestModel:
    """Unknown fields and explicit nulls are errors; absent fields are fine."""

    def test_empty_document_is_valid_and_dumps_to_nothing(self):
        assert Sample().model_dump(exclude_none=True) == {}

    def test_unknown_field_is_an_error(self):
        rejected(unknown=1)

    def test_explicit_null_is_an_error_naming_the_field(self):
        with pytest.raises(ValidationError, match="null not allowed.*'pos'"):
            Sample.model_validate({"pos": None, "text": "x", "when": None})

    def test_all_null_fields_are_reported_together(self):
        with pytest.raises(ValidationError) as err:
            Sample.model_validate({"pos": None, "text": None})
        assert "'pos', 'text'" in str(err.value)

    def test_non_dict_input_skips_the_null_check(self):
        # an object validated from its attributes reaches the before-validator as a non-dict
        sample = Sample.model_validate(SimpleNamespace(pos=3, text=None), from_attributes=True)
        assert sample.pos == 3 and sample.text is None


class TestFieldTypes:
    """The shared formats of the documents."""

    def test_pos_int(self):
        assert accepted(pos=1).pos == 1
        rejected(pos=0)
        rejected(pos=-3)

    def test_text_is_not_empty(self):
        assert accepted(text="x").text == "x"
        rejected(text="")

    def test_sha256_is_64_lowercase_hex(self):
        assert accepted(sha="a" * 64).sha == "a" * 64
        rejected(sha="A" * 64)
        rejected(sha="a" * 63)
        rejected(sha="g" * 64)

    def test_timestamp_is_utc_seconds(self):
        assert accepted(when="2026-11-17T13:34:14Z").when == "2026-11-17T13:34:14Z"
        rejected(when="2026-11-17 13:34:14")
        rejected(when="2026-11-17T13:34:14+00:00")
        rejected(when="2026-11-17T13:34:14.5Z")

    @pytest.mark.parametrize("slug", ["acer_iconia_duo_s14-14707", "at&t_x-1", "a-b-2", "x-0"])
    def test_slug_accepted(self, slug):
        assert accepted(slug=slug).slug == slug

    @pytest.mark.parametrize(
        "slug",
        [
            "no_id",  # must end with -<digits>
            "x-12a",
            ".hidden-1",  # no leading dot
            "a/b-1",
            "a\\b-1",
            "a b-1",
            'a"b-1',
            "a'b-1",
            "a<b-1",
            "a?b-1",
            "a#b-1",
            "-1",
            "",
        ],
    )
    def test_slug_rejected(self, slug):
        rejected(slug=slug)

    def test_gsmarena_url(self):
        assert accepted(url="https://www.gsmarena.com/x-1.php").url
        assert accepted(url="https://www.gsmarena.com/x-phones-f-1-0-p2.php3").url
        rejected(url="http://www.gsmarena.com/x-1.php")
        rejected(url="https://example.com/x-1.php")
        rejected(url="https://www.gsmarena.com/x-1.html")

    def test_pos_number_keeps_the_written_type(self):
        # 256 must stay 256 (a plain float field would give 256.0), 6.7 stays 6.7
        big, small = accepted(number=256).number, accepted(number=6.7).number
        assert big == 256 and isinstance(big, int)
        assert small == 6.7 and isinstance(small, float)

    def test_pos_number_must_be_positive(self):
        rejected(number=0)
        rejected(number=-0.5)

    def test_pos_number_json_schema_is_a_plain_number(self):
        schema = Sample.model_json_schema()["properties"]["number"]
        assert {"type": "number", "exclusiveMinimum": 0} in schema.get("anyOf", [schema])
