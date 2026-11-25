"""Where the subproject keeps its files."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # Prices/
DATA_DIR = ROOT / "data"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"  # raw pages (src.scraper)
PARSED_DIR = DATA_DIR / "parsed"  # typed documents (src.parsers, src.matching)
DATASHEETS_DIR = ROOT.parent / "Datasheets" / "data" / "parsed"  # the GSMArena phones
EXTRA_DIR = DATA_DIR / "extra"  # sources that are not the reference (idealo is): one folder each
AMAZON_DIR = EXTRA_DIR / "amazon"
AMAZON_SNAPSHOT = AMAZON_DIR / "snapshot" / "scraped-catalogue.json"  # scraped elsewhere
AMAZON_PARSED = AMAZON_DIR / "parsed"  # typed documents (src.amazon)
