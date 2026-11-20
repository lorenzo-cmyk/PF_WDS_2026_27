"""Settings, read from the environment once at import. Importing never exits: the API calls
`require_dataset()` at startup, scripts decide for themselves."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # Phone-Finder/

try:  # the untracked .env (see .env.example) is read first, for the API and for scripts; src/backend/.env still works
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass


def env(name: str, default: str = "") -> str:
    """A setting from the environment; one left empty in the .env counts as not set."""
    return os.environ.get(name, "").strip() or default


# The parser's output in this repository: gsmarena-datasheets/Datasheets/data.
DEFAULT_DATA_DIR = ROOT.parent / "Datasheets" / "data"

# The scraper's data folder: parsed/datasheets.jsonl, parsed/combos.jsonl and images/. Read once at start.
DATA_DIR = Path(env("PHONE_FINDER_DATA_DIR", str(DEFAULT_DATA_DIR))).expanduser()

PER_PAGE = 24

# Filter scales shared with the frontend (src/shared/scales.json).
SCALES_FILE = Path(env("PHONE_FINDER_SCALES", str(ROOT / "src" / "shared" / "scales.json")))

# The assistant, through OpenRouter (or any server that speaks its API).
OPENROUTER_BASE_URL = env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL = env("PHONE_FINDER_MODEL", "anthropic/claude-sonnet-4.5")
# OpenRouter provider policy for prompts: "deny" (default) keeps requests off providers that may
# train on them, which also rules out the free models; "allow" lifts that.
DATA_COLLECTION = env("PHONE_FINDER_DATA_COLLECTION", "deny")


def openrouter_api_key() -> str:
    """Read when asked, not at import: without a key the chat answers with the scripted demo."""
    return env("OPENROUTER_API_KEY")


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
