"""Writes the API's OpenAPI schema to src/shared/openapi.json, the source of the frontend's types:

    uv run python -m app.openapi

`npm run api-types` in src/frontend turns it into lib/api-schema.d.ts. tests/test_schemas.py fails when the
file is out of date.
"""

import json
from pathlib import Path

from .main import app

PATH = Path(__file__).resolve().parents[2] / "shared" / "openapi.json"


def schema() -> dict:
    return app.openapi()


if __name__ == "__main__":
    PATH.write_text(json.dumps(schema(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {PATH}")
