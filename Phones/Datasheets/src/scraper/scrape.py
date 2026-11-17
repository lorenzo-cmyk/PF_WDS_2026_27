#!/usr/bin/env python3
"""
Launcher: `python3 src/scraper/scrape.py COMMAND` (from Datasheets/). The code is the
package src/scraper (see its __init__.py); this file only makes it runnable as a script.
"""

import sys
from pathlib import Path

# Run as a script, sys.path[0] is this directory: replace it with the one that holds `src`,
# so that the modules are imported as the package src.scraper (and cannot shadow others).
sys.path[0] = str(Path(__file__).resolve().parents[2])

from src.scraper.cli import main  # pylint: disable=wrong-import-position

if __name__ == "__main__":
    main()
