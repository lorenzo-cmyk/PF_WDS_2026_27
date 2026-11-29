"""
Pydantic model of the document written by the matching (matches.jsonl in
data/parsed/<snapshot>/): what is known about the Notebookcheck page behind each idealo product.
The JSON Schema in schema/ is generated from it.

Same rules as the parsers: optional fields are omitted, never null.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from ..common.base_models import Model, PosInt, SnapshotDate, Text

FactName = Literal[
    "inches",
    "cpu",
    "gpu",
    "weight",
    "generation",
    "year",
    "model",
    "number",
    "code",
    "variant",
    "vendor",
    "line",
    "platform",
    "size",
]
PAGE_URL = r"^https://www\.notebookcheck\.net/[^/\s]+\.[0-9]+\.0\.html$"


class Fact(Model):
    """One figure both sides give, and whether they fit."""

    name: FactName
    idealo: Annotated[str | int | float, Field(description="what idealo says")]
    notebookcheck: Annotated[str | int | float, Field(description="what Notebookcheck says")]
    agrees: bool


class Candidate(Model):
    """A Notebookcheck entry that came close."""

    nbc_id: PosInt
    url: Annotated[str, Field(pattern=PAGE_URL)]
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
    nbc_id: PosInt | None = Field(None, description="the entry's number, when matched")
    url: Annotated[str, Field(pattern=PAGE_URL)] | None = Field(
        None, description="the entry's page on Notebookcheck, when matched"
    )
    nbc_name: Text | None = Field(None, description="the entry's name in the library")
    nbc_date: SnapshotDate | None = Field(None, description="the date the library shows for it")
    confidence: Literal["high", "medium"] | None = Field(
        None,
        description="high: the entry's whole name is in the product's, the score is high, the "
        "next entry is far behind and no fact disagrees",
    )
    score: float | None = Field(None, description="of the matched entry, or of the best one")
    name_points: float | None = Field(None, description="the part of the score that is the name")
    margin: float | None = Field(
        None, description="the score's lead over the first entry with another name"
    )
    left_over: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="model words of the product's name that are not the entry's"
    )
    missing: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="words of the entry's name that the product's name lacks"
    )
    code: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="retail or order codes that both names have"
    )
    facts: Annotated[list[Fact], Field(min_length=1)] | None = Field(
        None, description="what was compared with the matched (or best) entry"
    )
    candidates: Annotated[list[Candidate], Field(min_length=1)] | None = Field(
        None, description="the other entries that came close, best first"
    )
    reason: Literal["no_candidate", "low_score"] | None = Field(
        None, description="unmatched: no entry of the brand shares a word, or none fits"
    )
    note: Text | None = Field(None, description="the override's note")

    @model_validator(mode="after")
    def _consistent(self):
        matched = self.status == "matched"
        if matched != (self.nbc_id is not None and self.url is not None):
            raise ValueError("a matched product has an nbc_id and a url, others do not")
        if self.status == "unmatched" and self.method == "algorithm" and not self.reason:
            raise ValueError("an unmatched product says why")
        if self.confidence and not matched:
            raise ValueError("only a match has a confidence")
        return self


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {"matches": ("match", Match)}
