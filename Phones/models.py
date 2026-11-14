#!/usr/bin/env python3
"""
Pydantic models of the documents written by parse_listings.py (brands, pages, devices
in data/parsed/), and the writer of every JSON Schema in schema/, including the
datasheet one from datasheet_models.py.

Absent means "the page does not give it": optional fields are omitted, never null
(dump with exclude_none=True; an explicit null is rejected). Flags
(image_is_placeholder, placeholder, certified, touchscreen) appear only when true.

    .venv/bin/python models.py            # write schema/*.schema.json from the models
    .venv/bin/python models.py --check    # fail if schema/ is not what the models generate
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, model_validator
from pydantic.json_schema import GenerateJsonSchema

ROOT = Path(__file__).resolve().parent
SCHEMA_DIR = ROOT / "schema"
SCHEMA_ID = "urn:gsmarena-datasheets:{}"

PosInt = Annotated[int, Field(ge=1)]
Text = Annotated[str, Field(min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Timestamp = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
# gsmarena slugs: anything but path separators, quotes, spaces; no leading "." (and no
# "..", checked by ListingDevice); they end with the device id
Slug = Annotated[str, Field(pattern=r"^[^\s/\\\"'<>|?#.][^\s/\\\"'<>|?#]*-[0-9]+$")]
GsmarenaUrl = Annotated[str, Field(pattern=r"^https://www\.gsmarena\.com/.+\.php[0-9]?$")]
ListingFile = Annotated[str, Field(pattern=r"^listings/.+\.html$")]
# A JSON number kept as written: 256 stays 256, 6.7 stays 6.7 (a plain float field
# would turn 256 into 256.0)
PosNumber = Annotated[
    int | float, Field(gt=0), WithJsonSchema({"type": "number", "exclusiveMinimum": 0})
]


class Model(BaseModel):
    """Base: unknown fields and explicit nulls are errors."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _no_null(cls, data):
        """Absent fields are omitted: an explicit null is an error, as in the JSON Schema."""
        if isinstance(data, dict):
            nulls = [k for k, v in data.items() if v is None]
            if nulls:
                raise ValueError(f"null not allowed, omit the field instead: {nulls}")
        return data


# --------------------------------------------------------------------------
# Device
# --------------------------------------------------------------------------


class Announced(Model):
    """'Announced Jun 2026.' / 'Announced Q4 2001.' / 'Announced 2000.'"""

    model_config = ConfigDict(
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"precision": {"const": "month"}}},
                    "then": {"required": ["month", "quarter"]},
                },
                {
                    "if": {"properties": {"precision": {"const": "quarter"}}},
                    "then": {"required": ["quarter"], "not": {"required": ["month"]}},
                },
                {
                    "if": {"properties": {"precision": {"const": "year"}}},
                    "then": {
                        "not": {"anyOf": [{"required": ["month"]}, {"required": ["quarter"]}]}
                    },
                },
            ]
        }
    )
    status: Literal["announced"]
    year: Annotated[int, Field(ge=1990, le=2100)]
    precision: Literal["month", "quarter", "year"] = Field(
        description="how much of the date is known: month and quarter, quarter, or year only"
    )
    quarter: Annotated[int, Field(ge=1, le=4)] | None = Field(
        None, description="also set when the month is known"
    )
    month: Annotated[int, Field(ge=1, le=12)] | None = None
    text: Annotated[str, Field(pattern=r"^Announced [1-4]Q [0-9]{4}$")] | None = Field(
        None, description="original wording of the rare '4Q 2001' spelling"
    )

    @model_validator(mode="after")
    def _precision(self):
        want = {"month": (True, True), "quarter": (False, True), "year": (False, False)}
        if want[self.precision] != (self.month is not None, self.quarter is not None):
            raise ValueError(f"precision {self.precision!r} does not match month/quarter")
        if self.month is not None and self.quarter != (self.month - 1) // 3 + 1:
            raise ValueError("quarter does not match month")
        return self


class NotAnnounced(Model):
    """'Not announced yet.' / 'Not officially announced yet.' / no second sentence at all."""

    status: Literal["not_announced", "not_officially_announced", "missing"]


class OtherAnnouncement(Model):
    """Any other second sentence ('Never.', 'March 31.')."""

    status: Literal["other"]
    text: Text = Field(description="original wording")


Announcement = Annotated[
    Announced | NotAnnounced | OtherAnnouncement, Field(discriminator="status")
]


class Display(Model):
    """Modern displays give only the size ('6.7″ display'); old ones a description
    ('TFT resistive touchscreen, 65K colors display') that the other fields come from."""

    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [{"required": ["inches"]}, {"required": ["description"]}],
            "dependentRequired": {"touchscreen_type": ["touchscreen"]},
        }
    )
    inches: PosNumber | None = None
    technology: Text | None = Field(None, description="TFT, CSTN, STN, OLED, ...")
    colors: Annotated[int, Field(ge=2)] | None = Field(None, description="'65K colors' -> 65536")
    color_mode: Literal["color", "grayscale", "monochrome"] | None = None
    shades: Annotated[int, Field(ge=2)] | None = None
    touchscreen: Literal[True] | None = Field(
        None, description="the description mentions a touchscreen"
    )
    touchscreen_type: Literal["resistive"] | None = Field(None, description="only when stated")
    description: Text | None = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.inches is None and self.description is None:
            raise ValueError("a display needs inches or a description")
        if self.touchscreen_type and not self.touchscreen:
            raise ValueError("touchscreen_type without touchscreen")
        return self


class Chipset(Model):
    """'Snapdragon 8 Elite chipset'."""

    name: Text
    vendor: Text | None = Field(
        None, description="derived from the name ('Snapdragon' -> Qualcomm)"
    )


class Camera(Model):
    """'50 MP primary camera' / 'Dual: 13 MP (f/2.0, ...) + 2 MP primary camera'."""

    mp: PosNumber = Field(description="first MP figure (main sensor)")
    description: Text | None = Field(None, description="full text when it says more than '<mp> MP'")


class Battery(Model):
    """'5000 mAh battery'."""

    mah: Annotated[int, Field(gt=0)]


class Size(Model):
    """'256 GB storage' / '1000 MB RAM'."""

    amount: PosNumber
    unit: Literal["KB", "MB", "GB", "TB"]
    mb: PosNumber = Field(description="amount in MB (1 GB = 1024 MB)")


class Rugged(Model):
    """'MIL-STD-810H compliant'."""

    standard: Text = Field(description="'MIL-STD-810H'")


class Ingress(Model):
    """'IP68 certified' / 'IPX5'."""

    rating: Annotated[str, Field(pattern=r"^IP[\dX][\dX]$")]
    certified: Literal[True] | None = None


class Protection(Model):
    """Screen glass or coating, or a placeholder when none is named."""

    name: Text = Field(description="screen glass or coating, e.g. 'Corning Gorilla Glass Victus 2'")
    placeholder: Literal[True] | None = Field(
        None, description="gsmarena only says Yes / Unspecified / To be confirmed"
    )


class Specs(Model):
    """The blurb's 'Features ...' list, one field per item."""

    display: Display | None = Field(
        None, description="absent when the blurb says just 'display' (a few old phones)"
    )
    chipset: Chipset | None = None
    primary_camera: Camera | None = None
    front_camera: Camera | None = None
    battery: Battery | None = None
    storage: Size | None = None
    ram: Size | None = None
    rugged: Rugged | None = None
    ingress: Annotated[list[Ingress], Field(min_length=1)] | None = None
    protection: Protection | None = None
    other: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="feature items that were not recognized"
    )


class Derived(Model):
    """Interpretation, not text from the page."""

    kind: Literal["phone", "tablet", "watch"]
    kind_reason: Literal["blurb", "name", "smartwatch_filter"]
    in_smartwatch_filter: bool | None = Field(
        None, description="absent: the brand's smartwatch filter page was not read"
    )


class Occurrence(Model):
    """Where the device appears in the brand listing."""

    file: ListingFile
    page: PosInt
    position: PosInt


class ListingDevice(Model):
    """One device as described on GSMArena's brand listing pages."""

    model_config = ConfigDict(title="gsmarena.listing-device/4")
    schema_: Literal["gsmarena.listing-device/4"] = Field(alias="_schema")
    slug: Slug
    gsmarena_id: PosInt = Field(description="the number at the end of the slug")
    url: GsmarenaUrl = Field(description="https://www.gsmarena.com/<slug>.php")
    brand_id: PosInt
    brand: Text = Field(description="brand name as on the brand index (copy of brands.name)")
    name: Text = Field(description="name under the picture, without the brand; often shortened")
    full_name: Text = Field(description="model name from the blurb, with the brand")
    image_url: Annotated[str, Field(pattern=r"^https://[a-z0-9.-]+\.gsmarena\.com/")]
    image_is_placeholder: Literal[True] | None = None
    os: Literal["Android", "Windows Mobile", "Symbian", "Bada OS"] | None = Field(
        None,
        description="only when the blurb states it (absent for Apple, Huawei, feature phones)",
    )
    blurb_type: Literal["smartphone", "phone", "tablet", "watch"] = Field(
        description="gsmarena's word for the device (last word of the blurb's first sentence; "
        "feature phones are 'phone'); derived.kind is our classification"
    )
    announcement: Announcement
    specs: Specs
    derived: Derived
    occurrences: Annotated[list[Occurrence], Field(min_length=1)]
    warnings: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="parser diagnostics (unrecognized items)"
    )

    @model_validator(mode="after")
    def _consistent(self):
        if ".." in self.slug:
            raise ValueError("slug contains '..'")
        if not self.slug.endswith(f"-{self.gsmarena_id}"):
            raise ValueError("gsmarena_id does not match the slug")
        if self.url != f"https://www.gsmarena.com/{self.slug}.php":
            raise ValueError("url does not match the slug")
        return self


# --------------------------------------------------------------------------
# Brand, listing page
# --------------------------------------------------------------------------


class Source(Model):
    """The saved page a document comes from."""

    file: ListingFile
    sha256: Sha256
    downloaded_at: Timestamp


class MenuLink(Model):
    """The brand's link in the site menu, sometimes spelled differently from the index."""

    slug: Text
    name: Text


class Brand(Model):
    """A brand of GSMArena's brand index (makers.php3)."""

    model_config = ConfigDict(title="gsmarena.brand/2")
    schema_: Literal["gsmarena.brand/2"] = Field(alias="_schema")
    id: PosInt
    slug: Text = Field(description="URL prefix, e.g. 'acer' in acer-phones-59.php")
    name: Text
    listing_url: GsmarenaUrl
    devices_declared: Annotated[int, Field(ge=0)] = Field(description="'N devices' on the index")
    position: PosInt = Field(description="order on the brand index")
    menu: MenuLink | None = Field(None, description="present when the brand is in the site menu")
    source: Source


class ListingPage(Model):
    """One saved listing page."""

    model_config = ConfigDict(title="gsmarena.listing-page/1")
    schema_: Literal["gsmarena.listing-page/1"] = Field(alias="_schema")
    file: ListingFile
    url: GsmarenaUrl
    brand_id: PosInt
    listing: Literal["brand", "watches"] = Field(
        description="the brand's full listing or its smartwatch filter"
    )
    page: PosInt
    nav_max_page: PosInt | None = Field(
        None, description="highest page linked by the page bar (it rounds down)"
    )
    device_count: Annotated[int, Field(ge=0)]
    sha256: Sha256
    downloaded_at: Timestamp


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {
    "brands": ("brand", Brand),
    "pages": ("listing-page", ListingPage),
    "devices": ("listing-device", ListingDevice),
}


# --------------------------------------------------------------------------
# JSON Schema export
# --------------------------------------------------------------------------


class NoNullSchema(GenerateJsonSchema):
    """Optional fields are omitted, never null: '<T> | None = None' becomes a plain,
    non-required <T> (no null branch, no "default": null)."""

    def field_title_should_be_set(self, schema) -> bool:
        return False  # "Gsmarena Id", "Mah"...: noise

    def nullable_schema(self, schema):
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema):
        js = super().default_schema(schema)
        if schema.get("default", ...) is None:
            js.pop("default", None)
        return js


def json_schema(model: type[Model]) -> dict:
    """The model's JSON Schema (draft 2020-12), as written to schema/."""
    s = model.model_json_schema(by_alias=True, schema_generator=NoNullSchema)
    name = model.model_config["title"].removeprefix("gsmarena.").replace("/", ":")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID.format(name),
        **s,
    }


def schema_files() -> dict[Path, str]:
    """schema/ file -> content generated from the models (these and datasheet_models.py)."""
    from datasheet_models import Datasheet  # pylint: disable=import-outside-toplevel,cyclic-import

    models = [*DOCUMENTS.values(), ("datasheet", Datasheet)]
    return {
        SCHEMA_DIR
        / f"{file}.schema.json": json.dumps(json_schema(model), indent=2, ensure_ascii=False)
        + "\n"
        for file, model in models
    }


def main() -> int:
    """Write schema/ from the models, or with --check verify it is up to date."""
    stale = 0
    for path, content in schema_files().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if "--check" in sys.argv:
            if current != content:
                stale += 1
                print(f"{path.relative_to(ROOT)} is out of date: run models.py")
        elif current != content:
            path.parent.mkdir(exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
