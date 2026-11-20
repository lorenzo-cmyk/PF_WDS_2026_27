"""Settings, read from the environment once at import. Importing never exits: the API calls
`require_dataset()` at startup, scripts decide for themselves."""

from __future__ import annotations

import os
import sys
from pathlib import Path

try:  # an untracked src/backend/.env (see .env.example) is read before anything below, for the API and for scripts
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

# The parser's output in this repository: gsmarena-datasheets/Datasheets/data.
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[4] / "Datasheets" / "data"

# The scraper's data folder: parsed/datasheets.jsonl, parsed/combos.jsonl and images/.
DATA_DIR = Path(os.environ.get("PHONE_FINDER_DATA_DIR", DEFAULT_DATA_DIR)).expanduser()

# Origins allowed to call the API directly (the chat transports connect to the backend itself).
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "PHONE_FINDER_CORS_ORIGINS", "http://localhost:3077,http://127.0.0.1:3077,http://localhost:3000"
    ).split(",")
    if o.strip()
]

PER_PAGE = 24

# Filter scales shared with the frontend (src/shared/scales.json).
SCALES_FILE = Path(
    os.environ.get("PHONE_FINDER_SCALES", Path(__file__).resolve().parents[2] / "shared" / "scales.json")
)

# The assistant. The key is read from the environment only (an untracked .env is loaded by the API).
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
MODEL = os.environ.get("PHONE_FINDER_MODEL", "anthropic/claude-sonnet-4.5")
# OpenRouter provider policy for prompts: "deny" (default) keeps requests off providers that may
# train on them, which also rules out the free models; "allow" lifts that.
DATA_COLLECTION = os.environ.get("PHONE_FINDER_DATA_COLLECTION", "deny")


def missing_dataset(data_dir: Path = DATA_DIR) -> list[str]:
    return [p for p in ("parsed/datasheets.jsonl", "images") if not (data_dir / p).exists()]


def require_dataset(data_dir: Path = DATA_DIR) -> None:
    """Fail at startup with a plain message, not a traceback, when the dataset isn't there."""
    missing = missing_dataset(data_dir)
    if missing:
        sys.exit(
            f"Phone Finder: no dataset in {data_dir} (missing {', '.join(missing)}).\n"
            "Run the parser in Datasheets/, or set PHONE_FINDER_DATA_DIR to its data/ folder."
        )
