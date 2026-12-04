"""
Pydantic models of the documents written by products.py (slices, pages, products in
data/parsed/<snapshot>/). The JSON Schemas in schema/ are generated from them.

Same rules as common/base_models.py: optional fields are omitted, never null. Flags (from_price)
appear only when true.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from ..common.base_models import (
    Model,
    PosInt,
    PosNumber,
    Sha256,
    SnapshotDate,
    Text,
    Timestamp,
)

PRODUCT_URL = r"^https://www\.idealo\.it/confronta-prezzi/[0-9]+/[^/\s]+\.html$"
IMAGE_URL = r"^https://cdn\.idealo\.com/.+"


# --------------------------------------------------------------------------
# Product
# --------------------------------------------------------------------------


class Display(Model):
    """'16 Pollici', 'WUXGA', 'Formato immagine 16:10', 'Frequenza d'aggiornamento 144 Hz': the
    display items of the description."""

    inches: PosNumber | None = None
    resolution: Text | None = Field(
        None, description="as written, with no label: 'Full HD', 'WUXGA', 'QHD+', 'Retina', '4K'"
    )
    aspect_ratio: Annotated[str, Field(pattern=r"^[0-9]+:[0-9]+$")] | None = Field(
        None, description="'Formato immagine 16:10' -> '16:10'"
    )
    hz: PosInt | None = Field(None, description="refresh rate")


class Size(Model):
    """'RAM 8 GB' / 'Dimensione SSD 1.000 GB' / 'Memoria video 512 MB'."""

    amount: PosNumber
    unit: Literal["MB", "GB", "TB"]


class Specs(Model):
    """The description under the title, one field per comma-separated item. The text itself is
    kept in the product's `description`; products.py rebuilds it from these fields and reports
    any difference as a warning. Every field is optional: idealo gives what it knows."""

    category: Text | None = Field(
        None, description="first item as written: 'Notebook AI', 'Notebook gaming', 'Chromebook'"
    )
    display: Display | None = None
    processor: Text | None = Field(None, description="'Processore Intel Core Ultra 5 225H'")
    ram: Size | None = None
    ssd: Size | None = Field(None, description="'Dimensione SSD 512 GB'")
    hdd: Size | None = Field(None, description="'Capacità hard-disk 1.000 GB'")
    graphics: Text | None = Field(None, description="'Scheda video NVIDIA GeForce RTX 5070'")
    video_memory: Size | None = Field(None, description="'Memoria video 8 GB'")
    video_memory_kind: Text | None = Field(
        None, description="'Memoria video Memoria condivisa' / 'Unified Memory': no size given"
    )
    os: Text | None = Field(
        None,
        description="the item with no label that names a system, as written: 'Windows 11 Home', "
        "'macOS Tahoe', 'Free DOS'; 'senza' when the notebook is sold without one",
    )
    ai: Text | None = Field(
        None, description="'Intelligenza artificiale integrata Microsoft Copilot'"
    )
    battery_hours: PosNumber | None = Field(None, description="'Autonomia della batteria 15 h'")
    weight_kg: PosNumber | None = Field(None, description="'1,23 kg'")
    other: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="items that were not recognized"
    )


class Price(Model):
    """'€ 835,90', shown with 'a partire da' when there is more than one offer."""

    amount: PosNumber = Field(description="the lowest offer, euro")
    currency: Literal["EUR"]
    from_price: Literal[True] | None = Field(None, description="the tile says 'a partire da'")


class Rating(Model):
    """Stars out of 5 with the number of reviews, and sometimes the 'Voto medio' out of 10."""

    stars: Annotated[int | float, Field(ge=0, le=5)]
    count: PosInt | None = Field(None, description="number of reviews, when the tile shows it")
    score_10: Annotated[int | float, Field(ge=0, le=10)] | None = Field(
        None, description="'Voto medio 9/10'"
    )


class Badge(Model):
    """A label on the tile: 'Più venduto', the Black Friday logo, or the '-14 %' discount."""

    type: Literal["bestseller", "black_friday", "discount"]
    discount_percent: Annotated[int, Field(ge=1, le=99)] | None = Field(
        None, description="'Discount -14' -> 14; only on a discount"
    )

    @model_validator(mode="after")
    def _percent_only_on_discounts(self):
        if (self.type == "discount") != (self.discount_percent is not None):
            raise ValueError("discount_percent goes with the discount badge, and only with it")
        return self


class Image(Model):
    """The picture is not in the page, only its address on idealo's CDN."""

    url: Annotated[str, Field(pattern=IMAGE_URL)]
    url_2x: Annotated[str, Field(pattern=IMAGE_URL)] | None = Field(
        None, description="the larger picture of the srcset, for high-density screens"
    )


class Occurrence(Model):
    """Where the product appears in the saved pages."""

    slice: Text
    file: Annotated[str, Field(pattern=r"^[^/\s]+/page-[0-9]{4}\.html$")]
    page: PosInt
    position: PosInt
    fetched_at: Timestamp
    year: Annotated[int, Field(ge=2000, le=2100)] | None = Field(
        None, description="'Introduzione sul mercato' of a slice split by year (Lenovo, HP)"
    )


class Product(Model):
    """One product tile of the idealo.it notebook catalogue."""

    model_config = ConfigDict(extra="forbid", title="idealo.product/1")

    schema_: Literal["idealo.product/1"] = Field(alias="_schema")
    snapshot: SnapshotDate
    id: PosInt = Field(description="idealo's product id")
    url: Annotated[str, Field(pattern=PRODUCT_URL)] | None = Field(
        None,
        description="the product page; absent when the tile links through a POST form "
        "(a session token, not an address)",
    )
    brand_id: PosInt
    brand: Text
    name: Text
    description: Text = Field(
        description="the specs text under the title, as written (non-breaking spaces as spaces)"
    )
    specs: Specs
    price: Price
    offers: PosInt = Field(description="'341 offerte' / '1 offerta'")
    rating: Rating | None = None
    energy_class: Literal["A", "B", "C", "D", "E", "F", "G"] | None = None
    badges: Annotated[list[Badge], Field(min_length=1)] | None = None
    image: Image
    occurrences: Annotated[list[Occurrence], Field(min_length=1)]
    warnings: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="parser diagnostics (unrecognized or inconsistent items)"
    )

    @model_validator(mode="after")
    def _consistent(self):
        if self.url and f"/confronta-prezzi/{self.id}/" not in self.url:
            raise ValueError("url does not match the id")
        if self.price.from_price and self.offers < 2:
            raise ValueError("'a partire da' with a single offer")
        return self


# --------------------------------------------------------------------------
# Slice, page
# --------------------------------------------------------------------------


class Slice(Model):
    """One part of the catalogue as fetched (a brand, or a brand and a year)."""

    model_config = ConfigDict(extra="forbid", title="idealo.slice/1")

    schema_: Literal["idealo.slice/1"] = Field(alias="_schema")
    snapshot: SnapshotDate
    key: Text
    label: Text
    brand_id: PosInt
    brand: Text
    year: Annotated[int, Field(ge=2000, le=2100)] | None = None
    announced: Annotated[int, Field(ge=0)] | None = Field(
        None, description="products the site announced for the slice"
    )
    pages: PosInt
    products: Annotated[int, Field(ge=0)] = Field(description="tiles found in the saved pages")


class Page(Model):
    """One saved listing page."""

    model_config = ConfigDict(extra="forbid", title="idealo.page/1")

    schema_: Literal["idealo.page/1"] = Field(alias="_schema")
    snapshot: SnapshotDate
    file: Annotated[str, Field(pattern=r"^[^/\s]+/page-[0-9]{4}\.html$")]
    slice: Text
    page: PosInt
    url: Text
    fetched_at: Timestamp
    bytes: PosInt
    sha256: Sha256
    items: Annotated[int, Field(ge=1)] = Field(description="products on the page")
    sponsored: PosInt | None = Field(
        None,
        description="sponsored tiles (adverts, not products) the page holds besides its products",
    )
    announced: Annotated[int, Field(ge=0)] | None = Field(
        None, description="products the site announced for the slice"
    )
    product_ids: Annotated[list[PosInt], Field(min_length=1)] = Field(
        description="the tiles' ids, in page order"
    )


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {
    "slices": ("slice", Slice),
    "pages": ("page", Page),
    "products": ("product", Product),
}
