# Datasheets TODO

State on 2026-11-17: 2,295 of 2,295 phone pages saved, all parsed with no validation errors
(`data/parsed/`, made by the reviewed parsers). The whole of `data/` is on S3 (rclone sync, see
the README), verified with `rclone check`; `parsed/combos.jsonl` was uploaded again after the
four combos mappings (`ALIASES` / `DUPLICATE_ROWS`) were added.

## Data

- [ ] **61 pages saved under older rules** that fail the 1-month-after-release rule:
  `python3 -m src.scraper fetch --refresh data/refresh.txt` (a page is replaced only when the
  new download succeeds).
  - 36 have a release date, captured 0–30 days after it (three Doogee say only "Released 2026"):
    most will get a valid Wayback capture within weeks.
  - 15 were "Coming soon" when captured: fine once released and captured a month later.
  - 9 Cancelled / Discontinued (Acer Super ZX Pro, six BLU, Honor X50 Pro, Nokia C12 Plus, ZTE Axon
    50 Ultra, Galaxy Z TriFold) and the Galaxy F06 5G ("Released February 20", no year) can never
    pass the Wayback rule: they need gsmarena.

## Accepted, not to do

- **7 brands short of the brand index counts** (Apple 153/154, Google 45/46, Honor 355/359,
  Huawei 556/557, Motorola 710/712, Samsung 1470/1472, vivo 630/631: 12 devices). The listing
  pages hold fewer devices than the index declares; it is not duplicates and the saved pages are
  complete. Taken as withdrawn or renamed products, not looked into any further.

## Procedure

- After any download: rerun the parsers (`listings`, `datasheets`, `combos`) and upload to S3.
- The combos list (dated 2026-11-11) changes now and then: `python3 -m src.scraper combos
  --refresh`, then `parsers.combos`. A row that is not matched to a GSMArena phone shows up
  under "not matched" and needs an entry in `ALIASES` or `DUPLICATE_ROWS`.
