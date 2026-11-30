"""Rules about the repository itself."""

from pathlib import Path

MAX_LINES = 1000
ROOT = Path(__file__).resolve().parents[2].parent  # Laptop-Finder/
SKIP_DIRS = {".venv", "node_modules", ".next", "__pycache__", ".pytest_cache", "runs"}
SKIP_FILES = {"package-lock.json", "uv.lock", "openapi.json", "api-schema.d.ts"}  # written by tools
TEXT = {".py", ".ts", ".tsx", ".mjs", ".js", ".css", ".json", ".md", ".yaml", ".yml", ".toml"}


def test_no_file_is_over_the_line_limit():
    long = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix not in TEXT or path.name in SKIP_FILES:
            continue
        if SKIP_DIRS & set(path.relative_to(ROOT).parts):
            continue
        n = len(path.read_text(encoding="utf-8").splitlines())
        if n > MAX_LINES:
            long.append(f"{path.relative_to(ROOT)}: {n} lines")
    assert not long, long
