"""
Pydantic models of the documents written for the Amazon listings (data/extra/amazon/parsed/):
products.jsonl by products.py, matches.jsonl by matching.py. The JSON Schemas in schema/ are
generated from them.

Amazon is an extra beside idealo, the reference: these documents are their own, never mixed into
idealo's. Same rules as there: optional fields are omitted, never null.
"""

# pylint: disable=duplicate-code  # the phone fields of a match document, as in idealo's

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from ..common.base_models import Model, PosInt, PosNumber, Text, Timestamp
from ..matching.models import Candidate, FactName, Memory
from ..parsers.models import Display, Size

ASIN = Annotated[str, Field(pattern=r"^[A-Z0-9]{10}$")]
PRODUCT_URL = r"^https://www\.amazon\.it/dp/[A-Z0-9]{10}$"
Date = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


# --------------------------------------------------------------------------
# Product
# --------------------------------------------------------------------------


class Specs(Model):
    """What the title says about the phone. Sellers write these, and they are sometimes wrong."""

    display: Display | None = Field(None, description="the size only: '6,7\"' -> 6.7")
    ram: Size | None = None
    storage: Size | None = Field(
        None, description="the title's, else the scraper's when the title gives none"
    )
    battery_mah: PosInt | None = None


class Price(Model):
    """The price the scraper saw."""

    amount: PosNumber = Field(description="euro")
    currency: Literal["EUR"]


class Product(Model):
    """One Amazon.it listing of the scraped catalogue."""

    model_config = ConfigDict(extra="forbid", title="amazon.product/1")

    schema_: Literal["amazon.product/1"] = Field(alias="_schema")
    asin: ASIN = Field(description="Amazon's product id")
    url: Annotated[str, Field(pattern=PRODUCT_URL)]
    title: Text = Field(description="the listing's title as the seller wrote it")
    brand: Text = Field(
        description="as the scraper read it, which is often not the maker: the title's first word "
        "('Redmi', 'POCO', 'Note', 'Smartphone')"
    )
    model: Text | None = Field(None, description="as the scraper read it")
    name: Text | None = Field(
        None,
        description="the phone's name as the title opens with it, without the description, the "
        "memory, the colour and the manufacturer's model code: what the matching compares",
    )
    specs: Specs | None = None
    price: Price
    scraped_at: Timestamp = Field(description="to the second")
    first_available: Date | None = Field(
        None, description="'Disponibile su Amazon.it a partire dal', when the scraper found it"
    )
    discovery_query: Text = Field(description="the search that found the listing")
    dedup_key: Text = Field(
        description="the scraper's key: one listing per brand, model and storage"
    )
    warnings: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="parser diagnostics (a field not read, figures that disagree)"
    )

    @model_validator(mode="after")
    def _consistent(self):
        if not self.url.endswith(f"/dp/{self.asin}"):
            raise ValueError("url does not match the asin")
        return self


# --------------------------------------------------------------------------
# Match
# --------------------------------------------------------------------------


class Fact(Model):
    """One figure both sides give, and whether they fit."""

    name: FactName
    amazon: Annotated[str | int | float, Field(description="what the listing says")] | None = None
    gsmarena: Annotated[str | int | float, Field(description="what GSMArena says")]
    agrees: bool


class Match(Model):
    """What the matching says about one Amazon listing: the same decision as for an idealo
    product (see idealo.match/1), made by the same matcher."""

    model_config = ConfigDict(extra="forbid", title="amazon.match/1")

    schema_: Literal["amazon.match/1"] = Field(alias="_schema")
    asin: ASIN
    name: Text | None = Field(None, description="the product's `name`, which was compared")
    brand: Text = Field(
        description="the maker as GSMArena names it, found from the name ('POCO' and 'Redmi' are "
        "Xiaomi); the product's own `brand` where the name does not say"
    )
    status: Literal["matched", "ambiguous", "unmatched"]
    gsmarena_id: PosInt | None = Field(None, description="the phone, when matched")
    slug: Text | None = None
    gsmarena_name: Text | None = Field(None, description="the phone's name on GSMArena")
    memory: Memory | None = Field(
        None,
        description="which of the phone's memory configurations on GSMArena the listing is, when "
        "the sizes in its title single one out",
    )
    confidence: Literal["high", "medium"] | None = Field(
        None,
        description="high: the phone's whole name is in the listing's, the score is high and "
        "the next phone is far behind",
    )
    score: float | None = None
    margin: float | None = Field(None, description="the score's lead over the next phone")
    left_over: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="words of the listing's name that are not the phone's: colours, ..."
    )
    missing: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="words of the phone's name that the listing's name lacks"
    )
    facts: Annotated[list[Fact], Field(min_length=1)] | None = Field(
        None, description="what was compared with the matched (or best) phone"
    )
    candidates: Annotated[list[Candidate], Field(min_length=1)] | None = Field(
        None, description="the other phones that came close, best first"
    )
    reason: Literal["no_name", "no_candidate", "low_score"] | None = Field(
        None,
        description="unmatched: the title gives no name, no phone of the brand shares a word, or "
        "none fits",
    )

    @model_validator(mode="after")
    def _consistent(self):
        matched = self.status == "matched"
        if matched != (self.gsmarena_id is not None and self.slug is not None):
            raise ValueError("a matched listing has a gsmarena_id and a slug, others do not")
        if self.status == "unmatched" and not self.reason:
            raise ValueError("an unmatched listing says why")
        if self.confidence and not matched:
            raise ValueError("only a match has a confidence")
        if self.memory and not matched:
            raise ValueError("only a match has a memory configuration")
        if (self.reason == "no_name") != (self.name is None):
            raise ValueError("a listing has no name exactly when its reason is no_name")
        return self


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {
    "products": ("amazon-product", Product),
    "matches": ("amazon-match", Match),
}
