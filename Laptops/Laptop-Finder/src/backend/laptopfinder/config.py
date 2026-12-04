"""Settings, read from the environment once at import. Importing never exits: the API calls
`require_dataset()` at startup, scripts decide for themselves."""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # Laptop-Finder/

try:  # the untracked .env (see .env.example) is read first, for the API and for scripts; src/backend/.env still works
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass


def env(name: str, default: str = "") -> str:
    """A setting from the environment; one left empty in the .env counts as not set."""
    return os.environ.get(name, "").strip() or default


# The app's dataset, built offline from Prices and Datasheets (`python -m laptopfinder.build`): laptops.jsonl and
# images/. Read once, when the backend starts.
DATA_DIR = Path(env("LAPTOP_FINDER_DATA_DIR", str(ROOT / "data"))).expanduser()

# The build's inputs (the backend never reads them): Prices' parsed folder (the newest `<date>/` is read), Datasheets'
# pages.jsonl and Prices' pictures, all in this repository.
REPO = ROOT.parent
PRICES_DIR = Path(env("LAPTOP_FINDER_PRICES_DIR", str(REPO / "Prices" / "data" / "parsed"))).expanduser()
PAGES_FILE = Path(env("LAPTOP_FINDER_PAGES", str(REPO / "Datasheets" / "data" / "parsed" / "pages.jsonl"))).expanduser()
LIBRARY_FILE = Path(
    env("LAPTOP_FINDER_LIBRARY", str(REPO / "Datasheets" / "data" / "parsed" / "library.jsonl"))
).expanduser()
IMAGES_SOURCE = Path(env("LAPTOP_FINDER_IMAGES", str(REPO / "Prices" / "data" / "images"))).expanduser()

PER_PAGE = 24

# Filter scales shared with the frontend (src/shared/scales.json).
SCALES_FILE = Path(env("LAPTOP_FINDER_SCALES", str(ROOT / "src" / "shared" / "scales.json")))

# The assistant: which provider serves the model, and the model it serves. Each provider has its own settings below.
PROVIDERS = ("openrouter", "alibaba", "ollama", "opencode")
PROVIDER = env("LAPTOP_FINDER_PROVIDER", "openrouter").lower()
DEFAULT_MODELS = {"openrouter": "anthropic/claude-sonnet-4.5"}  # the others have none: the user picks
MODEL = env("LAPTOP_FINDER_MODEL", DEFAULT_MODELS.get(PROVIDER, ""))

# OpenRouter, or any server that speaks its API.
OPENROUTER_BASE_URL = env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
# OpenRouter provider policy for prompts: "deny" (default) keeps requests off providers that may
# train on them, which also rules out the free models; "allow" lifts that.
DATA_COLLECTION = env("LAPTOP_FINDER_DATA_COLLECTION", "deny")
# "true" routes only to endpoints with zero data retention (OpenRouter's `zdr`): stricter than "deny", which
# only rules out training. Off by default: it narrows the providers, and some models have none.
ZDR = env("LAPTOP_FINDER_ZDR", "false").lower() in ("1", "true", "yes")

# Alibaba Cloud Model Studio (DashScope), through its OpenAI-compatible API. The key belongs to a region, and so does
# the URL: Singapore (international, the default), US (Virginia), or China (Beijing) with
# https://dashscope.aliyuncs.com/compatible-mode/v1.
ALIBABA_BASE_URL = env("ALIBABA_BASE_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1")

# OpenCode Go, a subscription to open-weight models. Its public model list (`{base}/v1/models`) says what each takes;
# OPENCODE_BASE_URL sets another endpoint (the pay-as-you-go one).
OPENCODE_BASE_URL = env("OPENCODE_BASE_URL", "https://opencode.ai/inference/go").rstrip("/")

# Ollama's OpenAI-compatible API: no key, and OpenRouter's settings above don't apply.
OLLAMA_BASE_URL = env("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")


# The most a chat turn may take, in seconds: a slow local model needs more.
def _positive_float(name: str, default: str) -> float:
    """A setting that must be a positive number: anything else stops the start with a plain message."""
    raw = env(name, default)
    try:
        value = float(raw)
    except ValueError:
        sys.exit(f"Laptop Finder: {name}={raw!r} is not a number.")
    if not math.isfinite(value) or value <= 0:
        sys.exit(f"Laptop Finder: {name}={raw!r} must be a number above 0.")
    return value


TURN_TIMEOUT_S = _positive_float("LAPTOP_FINDER_TURN_TIMEOUT", "90")


def openrouter_api_key() -> str:
    """Read when asked, not at import: without a key the chat answers with the scripted demo."""
    return env("OPENROUTER_API_KEY")


def alibaba_api_key() -> str:
    """Model Studio's key: ALIBABA_API_KEY, or DASHSCOPE_API_KEY as Alibaba's own docs name it."""
    return env("ALIBABA_API_KEY") or env("DASHSCOPE_API_KEY")


def opencode_api_key() -> str:
    return env("OPENCODE_API_KEY")


def provider_api_key(provider: str | None = None) -> str:
    """The key of `provider` (default: the configured one); empty for Ollama, which has none."""
    provider = provider or PROVIDER
    if provider == "alibaba":
        return alibaba_api_key()
    if provider == "opencode":
        return opencode_api_key()
    return "" if provider == "ollama" else openrouter_api_key()


def llm_configured() -> bool:
    """True when the assistant can be the LLM: OpenRouter with a key, Alibaba or OpenCode with a key and a model, or
    Ollama (which needs no key) with a model. Otherwise the chat answers with the scripted demo."""
    if PROVIDER == "ollama":
        return bool(MODEL)
    if PROVIDER == "alibaba":
        return bool(MODEL and alibaba_api_key())
    if PROVIDER == "opencode":
        return bool(MODEL and opencode_api_key())
    return bool(openrouter_api_key())


def check_provider() -> None:
    """Fail at startup with a plain message when the provider settings can't work."""
    if PROVIDER not in PROVIDERS:
        sys.exit(f"Laptop Finder: LAPTOP_FINDER_PROVIDER={PROVIDER!r} is not one of {', '.join(PROVIDERS)}.")
    if MODEL.startswith("ollama:"):  # an old-style value (the prefix selected Ollama before LAPTOP_FINDER_PROVIDER)
        sys.exit(
            f"Laptop Finder: LAPTOP_FINDER_MODEL={MODEL} uses a prefix that is no longer read. "
            f"Set LAPTOP_FINDER_PROVIDER=ollama and LAPTOP_FINDER_MODEL={MODEL.removeprefix('ollama:')}."
        )
    if PROVIDER == "ollama" and not MODEL:
        sys.exit(
            "Laptop Finder: LAPTOP_FINDER_PROVIDER=ollama needs LAPTOP_FINDER_MODEL (a model `ollama list` shows)."
        )
    if PROVIDER == "alibaba" and not MODEL:
        sys.exit(
            "Laptop Finder: LAPTOP_FINDER_PROVIDER=alibaba needs LAPTOP_FINDER_MODEL "
            "(a Model Studio model, e.g. qwen-plus)."
        )
    if PROVIDER == "opencode" and not MODEL:
        sys.exit(
            "Laptop Finder: LAPTOP_FINDER_PROVIDER=opencode needs LAPTOP_FINDER_MODEL (an id of OpenCode Go's list)."
        )


def missing_dataset(data_dir: Path = DATA_DIR) -> list[str]:
    return [p for p in ("laptops.jsonl", "images") if not (data_dir / p).exists()]


def require_dataset(data_dir: Path = DATA_DIR) -> None:
    """Fail at startup with a plain message, not a traceback, when the dataset isn't built."""
    missing = missing_dataset(data_dir)
    if missing:
        sys.exit(
            f"Laptop Finder: no dataset in {data_dir} (missing {', '.join(missing)}).\n"
            "Build it with `uv run python -m laptopfinder.build` (it reads Prices/ and Datasheets/), "
            "or set LAPTOP_FINDER_DATA_DIR to a built data/ folder."
        )
