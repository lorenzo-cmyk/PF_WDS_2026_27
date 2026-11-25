"""
Writes every JSON Schema in schema/ from the Pydantic models (parsers/models.py,
matching/models.py and amazon/models.py).

    uv run python -m src.schemas            # write schema/*.schema.json
    uv run python -m src.schemas --check    # fail if schema/ is out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from pydantic.json_schema import GenerateJsonSchema

from .amazon.models import DOCUMENTS as AMAZON_DOCUMENTS
from .common.base_models import Model
from .common.paths import ROOT
from .matching.models import DOCUMENTS as MATCH_DOCUMENTS
from .parsers.models import DOCUMENTS

SCHEMA_DIR = ROOT / "schema"
SCHEMA_ID = "urn:idealo-prices:{}"


class NoNullSchema(GenerateJsonSchema):
    """Optional fields are omitted, never null: '<T> | None = None' becomes a plain,
    non-required <T> (no null branch, no "default": null)."""

    def field_title_should_be_set(self, schema) -> bool:
        return False  # "Idealo Id", "Mah"...: noise

    def nullable_schema(self, schema):
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema):
        js = super().default_schema(schema)
        if schema.get("default", ...) is None:
            js.pop("default", None)
        return js


def json_schema(model: type[Model]) -> dict:
    """The model's JSON Schema (draft 2020-12), as written to schema/."""
    schema = model.model_json_schema(by_alias=True, schema_generator=NoNullSchema)
    name = model.model_config["title"].removeprefix("idealo.").replace("/", ":")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID.format(name),
        **schema,
    }


def schema_files() -> dict[Path, str]:
    """schema/ file -> content generated from the models."""
    return {
        SCHEMA_DIR
        / f"{file}.schema.json": json.dumps(json_schema(model), indent=2, ensure_ascii=False)
        + "\n"
        for file, model in (
            *DOCUMENTS.values(),
            *MATCH_DOCUMENTS.values(),
            *AMAZON_DOCUMENTS.values(),
        )
    }


def main(argv: list[str] | None = None) -> int:
    """Write schema/ from the models, or with --check verify it is up to date."""
    stale = 0
    for path, content in schema_files().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if "--check" in (sys.argv[1:] if argv is None else argv):
            if current != content:
                stale += 1
                print(f"{path.relative_to(ROOT)} is out of date: run python -m src.schemas")
        elif current != content:
            path.parent.mkdir(exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
