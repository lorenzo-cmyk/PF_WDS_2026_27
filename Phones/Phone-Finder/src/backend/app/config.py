"""Settings, read from the environment once at import."""
from __future__ import annotations

import os
from pathlib import Path

# The parser's output in this repository: gsmarena-datasheets/Datasheets/data.
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[4] / "Datasheets" / "data"

# The scraper's data folder: parsed/datasheets.jsonl, parsed/combos.jsonl and images/.
DATA_DIR = Path(os.environ.get("PHONE_FINDER_DATA_DIR", DEFAULT_DATA_DIR)).expanduser()

# Origins allowed to call the API directly (the chat transports connect to the backend itself).
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("PHONE_FINDER_CORS_ORIGINS", "http://localhost:3077,http://127.0.0.1:3077,http://localhost:3000").split(",")
    if o.strip()
]

PER_PAGE = 24

# Filter scales shared with the frontend (src/shared/scales.json).
SCALES_FILE = Path(os.environ.get("PHONE_FINDER_SCALES", Path(__file__).resolve().parents[2] / "shared" / "scales.json"))
