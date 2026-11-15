"""
Shared Pydantic base and field types of every document model (listing_models.py,
datasheet_models.py).

Absent means "the page does not give it": optional fields are omitted, never null
(dump with exclude_none=True; an explicit null is rejected).
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, model_validator

PosInt = Annotated[int, Field(ge=1)]
Text = Annotated[str, Field(min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Timestamp = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
# gsmarena slugs: anything but path separators, quotes, spaces; no leading "." (and no
# "..", checked by ListingDevice); they end with the device id
Slug = Annotated[str, Field(pattern=r"^[^\s/\\\"'<>|?#.][^\s/\\\"'<>|?#]*-[0-9]+$")]
GsmarenaUrl = Annotated[str, Field(pattern=r"^https://www\.gsmarena\.com/.+\.php[0-9]?$")]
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
