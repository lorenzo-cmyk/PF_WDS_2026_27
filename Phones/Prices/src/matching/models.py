"""
Pydantic model of the document written by the matching (matches.jsonl in
data/parsed/<snapshot>/): what is known about the GSMArena phone behind each idealo product.
The JSON Schema in schema/ is generated from it.

Same rules as the parsers: optional fields are omitted, never null.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from ..common.base_models import Model, PosInt, PosNumber, SnapshotDate, Text

FactName = Literal[
    "inches", "battery_mah", "chipset", "memory", "camera_mp", "generation", "year", "region"
]


class Fact(Model):
    """One figure both sides give, and whether they fit."""

    name: FactName
    idealo: Annotated[str | int | float, Field(description="what idealo says")] | None = None
    gsmarena: Annotated[str | int | float, Field(description="what GSMArena says")]
    agrees: bool


class Memory(Model):
    """One of the memory configurations of the phone's GSMArena datasheet (memory.internal)."""

    ram_gb: PosNumber | None = Field(None, description="absent where GSMArena gives no RAM")
    storage_gb: PosNumber = Field(description="1 TB is 1024")


class Candidate(Model):
    """A GSMArena phone that came close."""

    gsmarena_id: PosInt
    slug: Text
    name: Text
    score: float


class Match(Model):
    """What the matching says about one idealo product."""

    model_config = ConfigDict(extra="forbid", title="idealo.match/1")

    schema_: Literal["idealo.match/1"] = Field(alias="_schema")
    snapshot: SnapshotDate
    idealo_id: PosInt
    name: Text
    brand: Text
    status: Literal["matched", "ambiguous", "unmatched"]
    method: Literal["algorithm", "override"]
    gsmarena_id: PosInt | None = Field(None, description="the phone, when matched")
    slug: Text | None = None
    gsmarena_name: Text | None = Field(None, description="the phone's name on GSMArena")
    memory: Memory | None = Field(
        None,
        description="which of the phone's memory configurations on GSMArena the product is, when "
        "idealo's sizes (description, else name) single one out",
    )
    confidence: Literal["high", "medium"] | None = Field(
        None,
        description="high: the phone's whole name is in the product's, the score is high and "
        "the next phone is far behind",
    )
    score: float | None = None
    margin: float | None = Field(None, description="the score's lead over the next phone")
    left_over: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="words of the product's name that are not the phone's: colours, ..."
    )
    missing: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="words of the phone's name that the product's name lacks"
    )
    facts: Annotated[list[Fact], Field(min_length=1)] | None = Field(
        None, description="what was compared with the matched (or best) phone"
    )
    candidates: Annotated[list[Candidate], Field(min_length=1)] | None = Field(
        None, description="the other phones that came close, best first"
    )
    reason: Literal["no_candidate", "low_score"] | None = Field(
        None, description="unmatched: no phone of the brand shares a word, or none fits"
    )
    note: Text | None = Field(None, description="the override's note")

    @model_validator(mode="after")
    def _consistent(self):
        matched = self.status == "matched"
        if matched != (self.gsmarena_id is not None and self.slug is not None):
            raise ValueError("a matched product has a gsmarena_id and a slug, others do not")
        if self.status == "unmatched" and self.method == "algorithm" and not self.reason:
            raise ValueError("an unmatched product says why")
        if self.confidence and not matched:
            raise ValueError("only a match has a confidence")
        if self.memory and not matched:
            raise ValueError("only a match has a memory configuration")
        return self


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {"matches": ("match", Match)}
