"""
Writes every JSON Schema in schema/ from the Pydantic models (listing_models.py,
datasheet_models.py, combo_models.py).

    uv run python -m src.parsers.schemas            # write schema/*.schema.json
    uv run python -m src.parsers.schemas --check    # fail if schema/ is out of date
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from pydantic.json_schema import GenerateJsonSchema

from .base_models import Model
from .combo_models import PhoneCombos
from .datasheet_models import Datasheet
from .listing_models import DOCUMENTS

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "schema"
SCHEMA_ID = "urn:gsmarena-datasheets:{}"


# --------------------------------------------------------------------------
# JSON Schema export
# --------------------------------------------------------------------------


class NoNullSchema(GenerateJsonSchema):
    """Optional fields are omitted, never null: '<T> | None = None' becomes a plain,
    non-required <T> (no null branch, no "default": null)."""

    def field_title_should_be_set(self, schema) -> bool:
        return False  # "Gsmarena Id", "Mah"...: noise

    def nullable_schema(self, schema):
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema):
        js = super().default_schema(schema)
        if schema.get("default", ...) is None:
            js.pop("default", None)
        return js


def json_schema(model: type[Model]) -> dict:
    """The model's JSON Schema (draft 2020-12), as written to schema/."""
    s = model.model_json_schema(by_alias=True, schema_generator=NoNullSchema)
    name = model.model_config["title"].removeprefix("gsmarena.").replace("/", ":")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID.format(name),
        **s,
    }


def schema_files() -> dict[Path, str]:
    """schema/ file -> content generated from the models."""
    models = [*DOCUMENTS.values(), ("datasheet", Datasheet), ("phone-combos", PhoneCombos)]
    return {
        SCHEMA_DIR
        / f"{file}.schema.json": json.dumps(json_schema(model), indent=2, ensure_ascii=False)
        + "\n"
        for file, model in models
    }


def main() -> int:
    """Write schema/ from the models, or with --check verify it is up to date."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    stale = 0
    for path, content in schema_files().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if "--check" in sys.argv:
            if current != content:
                stale += 1
                print(f"{path.relative_to(ROOT)} is out of date: run python -m src.parsers.schemas")
        elif current != content:
            logger.debug("%s differs from the models: rewriting", path)
            path.parent.mkdir(exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
