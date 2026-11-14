#!/usr/bin/env python3
"""
Pydantic models of the documents written by parse_listings.py (data/parsed/*.jsonl),
and the source of the formal JSON Schemas in schema/.

Absent means "the listing does not give it": optional fields are omitted, never null
(dump with exclude_none=True). Flags (image_is_placeholder, placeholder, certified)
appear only when true.

    .venv/bin/python models.py            # write schema/*.schema.json
    .venv/bin/python models.py --check    # ...and validate data/parsed/*.jsonl with the models
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import GenerateJsonSchema

ROOT = Path(__file__).resolve().parent
SCHEMA_DIR = ROOT / "schema"
PARSED_DIR = ROOT / "data" / "parsed"

PosInt = Annotated[int, Field(ge=1)]
Text = Annotated[str, Field(min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
# gsmarena slugs: anything but path separators, quotes, spaces; ends with the device id
Slug = Annotated[str, Field(pattern=r"^[^\s/\\\"'<>|?#.][^\s/\\\"'<>|?#]*-[0-9]+$")]   # + no ".."
SCHEMA_ID = "urn:gsmarena-datasheets:{}"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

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
    model_config = ConfigDict(json_schema_extra={"allOf": [
        {"if": {"properties": {"precision": {"const": "month"}}},
         "then": {"required": ["month", "quarter"]}},
        {"if": {"properties": {"precision": {"const": "quarter"}}},
         "then": {"required": ["quarter"], "not": {"required": ["month"]}}},
        {"if": {"properties": {"precision": {"const": "year"}}},
         "then": {"not": {"anyOf": [{"required": ["month"]}, {"required": ["quarter"]}]}}},
    ]})
    status: Literal["announced"]
    year: Annotated[int, Field(ge=1990, le=2100)]
    precision: Literal["month", "quarter", "year"] = Field(
        description="how much of the date is known: month and quarter, quarter, or year only")
    quarter: Annotated[int, Field(ge=1, le=4)] | None = Field(
        None, description="also set when the month is known")
    month: Annotated[int, Field(ge=1, le=12)] | None = None
    text: Annotated[str, Field(pattern=r"^Announced [1-4]Q [0-9]{4}$")] | None = Field(
        None, description="original wording of the rare '4Q 2001' spelling")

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


Announcement = Annotated[Announced | NotAnnounced | OtherAnnouncement,
                         Field(discriminator="status")]


class Display(Model):
    """Modern displays give only the size ('6.7″ display'); old ones a description
    ('TFT resistive touchscreen, 65K colors display') that the other fields come from."""
    inches: Annotated[float, Field(gt=0)] | None = None
    technology: Text | None = Field(None, description="TFT, CSTN, STN, OLED, ...")
    colors: Annotated[int, Field(ge=2)] | None = Field(None, description="'65K colors' -> 65536")
    color_mode: Literal["color", "grayscale", "monochrome"] | None = None
    shades: Annotated[int, Field(ge=2)] | None = None
    touchscreen: Literal[True] | None = Field(None, description="the description mentions a touchscreen")
    touchscreen_type: Literal["resistive"] | None = Field(None, description="only when stated")
    description: Text | None = None

    model_config = ConfigDict(json_schema_extra={
        "anyOf": [{"required": ["inches"]}, {"required": ["description"]}],
        "dependentRequired": {"touchscreen_type": ["touchscreen"]}})

    @model_validator(mode="after")
    def _something(self):
        if self.inches is None and self.description is None:
            raise ValueError("a display needs inches or a description")
        if self.touchscreen_type and not self.touchscreen:
            raise ValueError("touchscreen_type without touchscreen")
        return self


class Chipset(Model):
    name: Text
    vendor: Text | None = Field(None, description="derived from the name ('Snapdragon' -> Qualcomm)")


class Camera(Model):
    mp: Annotated[float, Field(gt=0)] = Field(description="first MP figure (main sensor)")
    description: Text | None = Field(None, description="full text when it says more than '<mp> MP'")


class Battery(Model):
    mah: Annotated[int, Field(ge=0)]


class Size(Model):
    amount: Annotated[float, Field(gt=0)]
    unit: Literal["KB", "MB", "GB", "TB"]
    mb: Annotated[float, Field(gt=0)] = Field(description="amount in MB (1 GB = 1024 MB)")


class Rugged(Model):
    standard: Text = Field(description="'MIL-STD-810H'")


class Ingress(Model):
    rating: Annotated[str, Field(pattern=r"^IP[\dX][\dX]$")]
    certified: Literal[True] | None = None


class Protection(Model):
    name: Text = Field(description="screen glass or coating, e.g. 'Corning Gorilla Glass Victus 2'")
    placeholder: Literal[True] | None = Field(
        None, description="gsmarena only says Yes / Unspecified / To be confirmed")


class Specs(Model):
    """The blurb's 'Features ...' list, one field per item."""
    display: Display | None = Field(
        None, description="absent for 4 old phones whose blurb says just 'display'")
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
        None, description="feature items that were not recognized")


class Derived(Model):
    """Interpretation, not text from the page."""
    kind: Literal["phone", "tablet", "watch"]
    kind_reason: Literal["blurb", "name", "smartwatch_filter"]
    in_smartwatch_filter: bool | None = Field(
        None, description="absent: the brand's smartwatch filter page was not read")


class Occurrence(Model):
    file: Annotated[str, Field(pattern=r"^listings/.+-p[0-9]+\.html$")]
    page: PosInt
    position: PosInt


class ListingDevice(Model):
    """One device as described on GSMArena's brand listing pages."""
    model_config = ConfigDict(title="gsmarena.listing-device/4")
    schema_: Literal["gsmarena.listing-device/4"] = Field(alias="_schema")
    slug: Slug
    gsmarena_id: PosInt = Field(description="the number at the end of the slug")
    url: Annotated[str, Field(pattern=r"^https://www\.gsmarena\.com/.+\.php$")] = Field(
        description="https://www.gsmarena.com/<slug>.php")
    brand_id: PosInt
    brand: Text = Field(description="brand name as on the brand index (copy of brands.name)")
    name: Text = Field(description="name under the picture, without the brand; often shortened")
    full_name: Text = Field(description="model name from the blurb, with the brand")
    image_url: Annotated[str, Field(pattern=r"^https://[a-z0-9.-]+\.gsmarena\.com/")]
    image_is_placeholder: Literal[True] | None = None
    os: Literal["Android", "Windows Mobile", "Symbian", "Bada OS"] | None = Field(
        None, description="only when the blurb states it (absent for Apple, Huawei, feature phones)")
    blurb_type: Literal["smartphone", "phone", "tablet", "watch"] = Field(
        description="gsmarena's word for the device (last word of the blurb's first sentence; "
                    "feature phones are 'phone'); derived.kind is our classification")
    announcement: Announcement
    specs: Specs
    derived: Derived
    occurrences: Annotated[list[Occurrence], Field(min_length=1)]
    warnings: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="parser diagnostics (unrecognized items)")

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
    file: Text
    sha256: Sha256
    downloaded_at: Text


class Brand(Model):
    """A brand of GSMArena's brand index (makers.php3)."""
    model_config = ConfigDict(title="gsmarena.brand/1")
    schema_: Literal["gsmarena.brand/1"] = Field(alias="_schema")
    id: PosInt
    slug: Text = Field(description="URL prefix, e.g. 'acer' in acer-phones-59.php")
    name: Text
    listing_url: Text
    devices_declared: Annotated[int, Field(ge=0)] | None = Field(
        None, description="'N devices' on the index; absent if the brand is only in the menu")
    source: Source


class ListingPage(Model):
    """One saved listing page."""
    model_config = ConfigDict(title="gsmarena.listing-page/1")
    schema_: Literal["gsmarena.listing-page/1"] = Field(alias="_schema")
    file: Text
    url: Text
    brand_id: PosInt
    listing: Literal["brand", "watches"] = Field(
        description="the brand's full listing or its smartwatch filter")
    page: PosInt
    nav_max_page: PosInt | None = Field(
        None, description="highest page linked by the page bar (it rounds down)")
    device_count: Annotated[int, Field(ge=0)]
    sha256: Sha256
    downloaded_at: Text


# --------------------------------------------------------------------------
# JSON Schema export
# --------------------------------------------------------------------------

class NoNullSchema(GenerateJsonSchema):
    """Optional fields are omitted, never null: '<T> | None = None' becomes a plain,
    non-required <T> (no null branch, no "default": null)."""

    def field_title_should_be_set(self, schema) -> bool:
        return False                 # "Gsmarena Id", "Mah"...: noise

    def nullable_schema(self, schema):
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema):
        js = super().default_schema(schema)
        if schema.get("default", ...) is None:
            js.pop("default", None)
        return js


DOCUMENTS = {"brands": ("brand", Brand), "pages": ("listing-page", ListingPage),
             "devices": ("listing-device", ListingDevice)}


def json_schema(model: type[Model]) -> dict:
    s = model.model_json_schema(by_alias=True, schema_generator=NoNullSchema)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": SCHEMA_ID.format(model.model_config["title"].replace("gsmarena.", "")
                                    .replace("/", ":")), **s}


def main():
    SCHEMA_DIR.mkdir(exist_ok=True)
    for name, (file, model) in DOCUMENTS.items():
        path = SCHEMA_DIR / f"{file}.schema.json"
        path.write_text(json.dumps(json_schema(model), indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {path.relative_to(ROOT)}")
    if "--check" in sys.argv:
        bad = 0
        for name, (_, model) in DOCUMENTS.items():
            lines = (PARSED_DIR / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
            for i, line in enumerate(lines, 1):
                doc = json.loads(line)
                try:
                    obj = model.model_validate(doc)
                except Exception as e:           # pydantic.ValidationError
                    bad += 1
                    print(f"{name}.jsonl:{i}: {e}")
                    continue
                if obj.model_dump(by_alias=True, exclude_none=True) != doc:
                    bad += 1
                    print(f"{name}.jsonl:{i}: does not round-trip through the model")
            print(f"{name}: {len(lines)} documents checked")
        brands = {b["id"]: b["name"] for b in map(json.loads, (PARSED_DIR / "brands.jsonl").open())}
        for name in ("pages", "devices"):
            for i, line in enumerate((PARSED_DIR / f"{name}.jsonl").open(), 1):
                doc = json.loads(line)
                if doc["brand_id"] not in brands:
                    bad += 1
                    print(f"{name}.jsonl:{i}: brand_id not in brands.jsonl")
                elif "brand" in doc and doc["brand"] != brands[doc["brand_id"]]:
                    bad += 1
                    print(f"{name}.jsonl:{i}: brand does not match brands.jsonl")
        print(f"invalid: {bad}")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
