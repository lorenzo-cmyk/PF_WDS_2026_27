"""
Pydantic model of the document written by library.py (library.jsonl in data/parsed/): one
entry of the Notebook Library index. The JSON Schema in schema/ is generated from it.

Same rules as base_models.py: optional fields are omitted, never null.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from .base_models import Model, PosInt, PosNumber, SnapshotDate, Text

PAGE_URL = r"^https://www\.notebookcheck\.net/[^/\s]+\.[0-9]+\.0\.html$"


class Series(Model):
    """The series heading an entry sits under ('» Series Aspire 1 114'). A heading may have no
    link of its own (it then links to nothing)."""

    name: Text = Field(description="as written, with the word 'Series'")
    id: PosInt | None = Field(None, description="the number in the series page's address")
    url: Annotated[str, Field(pattern=PAGE_URL)] | None = None


class LibraryEntry(Model):
    """One notebook (or phone, tablet, ... : the library holds them all) of the library index."""

    model_config = ConfigDict(extra="forbid", title="notebookcheck.library/1")

    schema_: Literal["notebookcheck.library/1"] = Field(alias="_schema")
    snapshot: SnapshotDate = Field(description="the day the index page was downloaded")
    id: PosInt = Field(description="the number in the review's address (Name.<id>.0.html)")
    url: Annotated[str, Field(pattern=PAGE_URL)]
    name: Text = Field(description="the name of the device as the index writes it")
    manufacturer: Text = Field(description="the heading the entry is listed under")
    series: Series | None = None
    category: Text | None = Field(
        None,
        description="as written: 'Gaming', 'Office', 'Convertible', 'Multimedia', 'Subnotebook', "
        "'Workstation', 'Smartphone', 'Tablet', ...; absent when the index gives none",
    )
    date: SnapshotDate = Field(description="the date shown under the name (YYYY-MM-DD)")
    display_inches: PosNumber | None = None
    gpu: Text | None = Field(None, description="as written; absent when the index says unknown")
    cpu: Text | None = Field(
        None, description="as written, with the architecture ('Raptor Lake-H i7-13620H')"
    )
    weight_kg: PosNumber | None = None
    rating_percent: Annotated[int, Field(ge=0, le=100)] | None = Field(
        None, description="the review's overall rating, when it has one"
    )
    reviews: Annotated[int, Field(ge=0)] | None = Field(
        None, description="'3 review(s)'; absent where the index does not say"
    )
    ratings: Annotated[int, Field(ge=0)] | None = Field(None, description="'2 rating(s)'")
    other: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="items of the details line that were not placed in a field"
    )


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {"library": ("library", LibraryEntry)}
