"""
Pydantic models of the documents written by listings.py (brands, pages, devices in
data/parsed/).

Same rules as base_models.py: optional fields are omitted, never null. Flags
(image_is_placeholder, placeholder, certified, touchscreen) appear only when true.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from .base_models import GsmarenaUrl, Model, PosInt, PosNumber, Sha256, Slug, Text, Timestamp

ListingFile = Annotated[str, Field(pattern=r"^listings/.+\.html$")]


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
    year: Annotated[int, Field(ge=1900, le=2100)]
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
    """'Not announced yet.' / 'Not officially announced yet.' / no second sentence at all
    (status 'missing': the page says nothing about the announcement)."""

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

    mp: PosNumber | None = Field(None, description="first MP figure; absent: 'VGA', 'CIF', ...")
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
    kind_reason: Literal["blurb", "name", "smartwatch_filter", "default"] = Field(
        description="'default': the blurb gave no device word, so 'phone' is an assumption"
    )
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
    devices_declared: Annotated[int, Field(ge=0)] | None = Field(
        None, description="'N devices' on the index; absent for a brand only in the site menu"
    )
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


# parsed file name -> (JSON Schema file name in schema/, model)
DOCUMENTS: dict[str, tuple[str, type[Model]]] = {
    "brands": ("brand", Brand),
    "pages": ("listing-page", ListingPage),
    "devices": ("listing-device", ListingDevice),
}
