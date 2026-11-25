"""The shapes of the API's JSON responses.

They are the contract: FastAPI checks every response against them and writes them into the OpenAPI
schema (src/shared/openapi.json), from which the frontend's types are generated. Fields the dataset does
not have are left out of the JSON, not sent as null (the routes use `response_model_exclude_none`), so an
optional field here is `?` in TypeScript, never `| null`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Spec(BaseModel):
    """A value plus a short detail, shown after a middle dot."""

    value: str
    detail: str | None = None


class Specs(BaseModel):
    """The spec lines of a card; a line the dataset lacks is left out. Each is a string or a Spec."""

    soc: str | Spec | None = None
    memory: str | Spec | None = None
    rearCamera: str | Spec | None = None
    frontCamera: str | Spec | None = None
    battery: str | Spec | None = None
    screen: str | Spec | None = None


class Card(BaseModel):
    """A phone as the PhoneCard shows it."""

    slug: str
    href: str
    brand: str
    name: str = Field(description="Model name without the brand")
    released: str | None = Field(None, description='e.g. "9 April 2025"')
    announced: str | None = Field(None, description="Only when there is no release date")
    status: str | None = Field(None, description='Only when not available: "Coming soon", "Discontinued", ...')
    image: str | None = None
    price: str | None = Field(
        None, description='Lowest price on idealo.it in EUR, e.g. "€279"; absent when idealo has no offer'
    )
    new: bool | None = Field(None, description="True when released in the last 90 days; absent otherwise")
    specs: Specs


class CatalogueItem(Card):
    """A card plus the cells of the table view, by column key."""

    cells: dict[str, str]


class Histogram(BaseModel):
    stops: list[float] = Field(description="Slider stops: values at equal distances along the track")
    bins: list[int] = Field(description="Phones per bin along the track, on the other filters in force")


class PriceHistogram(Histogram):
    unpriced: int = Field(description="Phones matching every other filter that have no EUR price")


class FacetOption(BaseModel):
    value: str
    label: str
    count: int


class Facets(BaseModel):
    """Each control's counts apply every other filter in force, but not its own."""

    price: PriceHistogram
    battery: Histogram
    screen: Histogram
    weight: Histogram
    brand: list[FacetOption]
    vendor: list[FacetOption] = Field(description="Chipset vendors")
    ram: dict[str, int] = Field(description='Phones with at least this much, by threshold ("8": 1200)')
    storage: dict[str, int]
    refresh: dict[str, int]
    charging: dict[str, int]
    features: dict[str, int] = Field(description="Phones with the feature, by switch key")
    missing: dict[str, int] = Field(description="Phones matching every other filter but lacking this spec's value")


class DidYouMean(BaseModel):
    q: str
    count: int


class CatalogueResponse(BaseModel):
    total: int
    page: int
    pageCount: int
    perPage: int
    catalogueSize: int
    facets: Facets
    relax: dict[str, int] = Field(description="Phones each filter would bring back if removed alone")
    hiddenBySort: int = Field(description="Phones a price sort leaves out for lack of a EUR price")
    didYouMean: DidYouMean | None = Field(None, description="A search that found nothing, with misspelt words fixed")
    items: list[CatalogueItem] | None = Field(None, description="The page's phones; absent with items=0")


class Row(BaseModel):
    label: str
    value: str


class EndcCombo(BaseModel):
    nr: list[int]
    lte_cc: int | None = None


class Capabilities(BaseModel):
    """The capabilities block of combos.jsonl: supported features only, numbers are lower bounds."""

    lte_ca_max: int | None = None
    nr_nsa: Literal["yes", "partial"] | None = None
    nr_bands: list[int] | None = None
    nr_ca_intra: bool | None = None
    nr_ca_inter: bool | None = None
    endc_combos: list[EndcCombo] | None = None


class Group(BaseModel):
    """A datasheet group: rows, or (Network combos) the capabilities."""

    title: str
    rows: list[Row] | None = None
    combos: Capabilities | None = None


class Meter(BaseModel):
    """One At a glance meter: where the phone sits in the whole catalogue."""

    label: str
    value: str
    at: float
    min: float
    max: float
    bins: list[int]
    sentence: str


class Listing(BaseModel):
    """One idealo product (a colour, an edition): its offers are on its page on idealo.it."""

    name: str = Field(description="idealo's name as written")
    price: str = Field(description='Its lowest price on idealo.it, e.g. "€838"')
    offers: str = Field(description='e.g. "43 offers"')
    href: str | None = Field(None, description="Its page on idealo.it, which lists the offers; absent when none")


class AmazonListing(BaseModel):
    """One Amazon.it listing of a configuration, as the seller titles it: its page is on amazon.it."""

    name: str = Field(description="The listing's title as the seller wrote it")
    price: str = Field(description='Its price on Amazon.it, e.g. "€849"')
    seen: str = Field(description='The day it was scraped, e.g. "24 Nov 2026"')
    href: str = Field(description="Its page on amazon.it")


class AmazonVersion(BaseModel):
    """The Amazon.it listings of a configuration: an extra beside idealo's, never the phone's price."""

    price: str = Field(description='Lowest price on Amazon.it, e.g. "€849"')
    detail: str = Field(description='"2 listings on Amazon.it"')
    listings: list[AmazonListing] = Field(description="Its listings on Amazon.it, cheapest first")


class Version(BaseModel):
    """One memory configuration of the phone on GSMArena, with its price on idealo.it; or the products whose
    configuration could not be told ("Other listings")."""

    label: str = Field(description='"256 GB · 8 GB RAM", or "Other listings"')
    price: str | None = Field(None, description='Lowest price on idealo.it, e.g. "€838"; absent when not sold there')
    detail: str = Field(
        description='"5 listings on idealo.it"; with no price "Not on idealo.it", or "No listing matched" when some '
        "listings' configuration is unknown"
    )
    source: bool | None = Field(None, description="True on the line holding the phone's cheapest product: the price")
    listings: list[Listing] | None = Field(None, description="Its products on idealo.it, cheapest first")
    amazon: AmazonVersion | None = Field(
        None, description="Its listings on Amazon.it, when it has any; the lines say nothing of Amazon.it otherwise"
    )


class Datasheet(BaseModel):
    slug: str
    brand: str
    name: str
    fullName: str
    released: str | None = None
    announced: str | None = None
    status: str | None = None
    image: str | None = None
    price: str | None = None
    new: bool | None = Field(None, description="True when released in the last 90 days; absent otherwise")
    priceNote: str | None = None
    priceUrl: str | None = Field(
        None, description="The page on idealo.it of the product the price comes from; absent when there is none"
    )
    versions: list[Version] = Field(
        default_factory=list,
        description="The phone's memory configurations, priced on idealo.it and, where it has listings, Amazon.it",
    )
    glance: list[Meter]
    catalogueSize: str
    groups: list[Group]


class ChatInfo(BaseModel):
    mode: Literal["stub", "llm"] = Field(description="Which assistant answers: the scripted demo or the LLM")
    model: str | None = Field(None, description="The model id, in llm mode")


class Health(BaseModel):
    ok: bool
    phones: int
    combos: int
