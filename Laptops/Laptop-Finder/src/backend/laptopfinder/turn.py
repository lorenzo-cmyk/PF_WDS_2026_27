"""The chat request, validated. One model for every way in (the SSE endpoint and scripts), so a malformed
body is refused at the door and the assistant only ever sees well-formed turns.

    {"session": "...", "resume": true, "text": "...", "answer": {"questionId", "value", "context"},
     "context": {"slug", "lastPicks"}}
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_TEXT = 2_000  # characters per user message; longer text is cut, not refused
Slug = Annotated[str, StringConstraints(max_length=120)]


class Answer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    questionId: str = Field("", max_length=64)
    value: Any = None
    context: dict[str, Any] = Field(default_factory=dict)


class PageContext(BaseModel):
    """What the user is looking at: the datasheet open, the laptops suggested last. Checked against
    the catalogue before it reaches the model."""

    model_config = ConfigDict(extra="ignore")
    slug: Slug | None = None
    lastPicks: list[Slug] = Field(default_factory=list, max_length=10)


class Turn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    session: str | None = Field(None, max_length=200)
    # The browser's thread already holds earlier turns of this conversation (it may outlive the server's copy).
    resume: bool = False
    text: str | None = None
    answer: Answer | None = None
    context: PageContext = Field(default_factory=PageContext)

    @field_validator("text", mode="after")
    @classmethod
    def _cut(cls, v: str | None) -> str | None:
        return v[:MAX_TEXT] if v else v

    @field_validator("context", mode="before")
    @classmethod
    def _no_context(cls, v: Any) -> Any:
        return {} if v is None else v
