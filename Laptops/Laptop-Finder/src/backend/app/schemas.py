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

    cpu: str | Spec | None = None
    gpu: str | Spec | None = None
    memory: str | Spec | None = None
    screen: str | Spec | None = None
    battery: str | Spec | None = None
    weight: str | Spec | None = None


class Card(BaseModel):
    """A laptop as the card shows it."""

    slug: str
    href: str
    brand: str
    name: str = Field(description="Model name without the brand")
    image: str | None = None
    price: str = Field(description='Lowest price on idealo.it in EUR, e.g. "€1,349"')
    offers: int = Field(description="Offers idealo lists for the cheapest product")
    use: list[str] = Field(
        description='What it suits: "gaming", "creator", "ultraportable", "office", "2in1", "chromebook"'
    )
    specs: Specs


class CatalogueItem(Card):
    """A card plus the cells of the table view, by column key."""

    cells: dict[str, str]


class Histogram(BaseModel):
    stops: list[float] = Field(description="Slider stops: values at equal distances along the track")
    bins: list[int] = Field(description="Laptops per bin along the track, on the other filters in force")


class FacetOption(BaseModel):
    value: str
    label: str
    count: int


class Facets(BaseModel):
    """Each control's counts apply every other filter in force, but not its own."""

    price: Histogram
    battery: Histogram = Field(description="Battery capacity in Wh (Notebookcheck's pages only)")
    screen: Histogram
    weight: Histogram = Field(description="kg")
    brand: list[FacetOption]
    vendor: list[FacetOption] = Field(description="Processor makers: Intel, AMD, Apple, Qualcomm...")
    use: list[FacetOption] = Field(description="Uses a laptop suits (a laptop can suit several)")
    os: list[FacetOption] = Field(description="System families: Windows, macOS, ChromeOS, Linux, None")
    ram: dict[str, int] = Field(description='Laptops with at least this much, by threshold ("16": 1200)')
    storage: dict[str, int]
    refresh: dict[str, int]
    cpu: dict[str, int] = Field(description='Laptops with a processor of at least this class, by class ("3": 900)')
    gpu: dict[str, int] = Field(description="The same for the graphics class")
    features: dict[str, int] = Field(description="Laptops with the feature, by switch key")
    missing: dict[str, int] = Field(
        description="Laptops matching every other filter but lacking this spec's value (for cpu and gpu: kept anyway)"
    )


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
    relax: dict[str, int] = Field(description="Laptops each filter would bring back if removed alone")
    didYouMean: DidYouMean | None = Field(None, description="A search that found nothing, with misspelt words fixed")
    items: list[CatalogueItem] | None = Field(None, description="The page's laptops; absent with items=0")


class Row(BaseModel):
    label: str
    value: str


class Group(BaseModel):
    """A datasheet group: rows."""

    title: str
    rows: list[Row]


class Meter(BaseModel):
    """One At a glance meter: where the laptop sits in the whole catalogue."""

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
    note: str | None = Field(None, description="Present for a medium-confidence match: the product may differ somewhat")


class Version(BaseModel):
    """One idealo product of the laptop (RAM, storage and system as idealo states them), with its price."""

    label: str = Field(description="idealo's product name as written")
    price: str = Field(description='Lowest price on idealo.it, e.g. "€838"')
    detail: str = Field(
        description='"16 GB RAM · 512 GB SSD · Windows 11 Home · 2 offers on idealo.it": what idealo states'
    )
    source: bool | None = Field(None, description="True on the line holding the laptop's cheapest product: the price")
    listings: list[Listing] = Field(description="Its products on idealo.it, cheapest first")


class Datasheet(BaseModel):
    slug: str
    brand: str
    name: str
    fullName: str
    image: str | None = None
    price: str
    priceNote: str
    priceUrl: str | None = Field(None, description="The cheapest product's page on idealo.it; absent when we have none")
    reviewUrl: str = Field(description="The laptop's page on notebookcheck.net")
    use: list[str]
    versions: list[Version] = Field(description="The laptop's configurations on idealo.it, cheapest first")
    glance: list[Meter]
    catalogueSize: str
    groups: list[Group]


class ChatInfo(BaseModel):
    mode: Literal["stub", "llm"] = Field(description="Which assistant answers: the scripted demo or the LLM")
    model: str | None = Field(None, description="The model id, in llm mode")


class Health(BaseModel):
    ok: bool
    laptops: int
    skus: int
