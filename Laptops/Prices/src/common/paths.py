"""Where the subproject keeps its files."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # Prices/
DATA_DIR = ROOT / "data"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"  # raw pages (src.scraper)
PARSED_DIR = DATA_DIR / "parsed"  # typed documents (src.parsers)
IMAGES_DIR = DATA_DIR / "images"  # the product pictures (src.scraper images)

LIBRARY_FILE = (
    ROOT.parent / "Datasheets" / "data" / "parsed" / "library.jsonl"
)  # the Notebookcheck side
