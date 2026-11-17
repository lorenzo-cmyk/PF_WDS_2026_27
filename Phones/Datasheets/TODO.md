# Datasheets TODO

State on 2026-11-15: 2,290 of 2,292 phone pages saved, all parsed with no validation errors
(`data/parsed/`, uploaded to S3).

## Data

- [ ] **2 phones missing**: `itel_a300c-14956` (proxy did not reach gsmarena),
  `itel_zeno_100_pro-14999` (gsmarena answered with something that is not a spec page, most
  likely a proxy returning junk: `--socks5` now retries on another proxy). Both were
  tried with Wayback off; retry with the normal fetch, which tries Wayback first:
  `python3 -m src.scraper fetch itel_a300c-14956 itel_zeno_100_pro-14999`
- [ ] **61 pages saved under older rules** that fail the 1-month-after-release rule:
  `python3 -m src.scraper fetch --refresh data/refresh.txt` (a page is replaced only when the
  new download succeeds).
  - 36 have a release date, captured 0–30 days after it (three Doogee say only "Released 2026"):
    most will get a valid Wayback capture within weeks.
  - 15 were "Coming soon" when captured: fine once released and captured a month later.
  - 9 Cancelled / Discontinued (Acer Super ZX Pro, six BLU, Honor X50 Pro, Nokia C12 Plus, ZTE Axon
    50 Ultra, Galaxy Z TriFold) and the Galaxy F06 5G ("Released February 20", no year) can never
    pass the Wayback rule: they need gsmarena.
- [ ] **Discovery stopped on 2026-11-14**: phones announced since are not in `phones.tsv`.
  `python3 -m src.scraper discover --refresh` (about 380 gsmarena requests), then fetch.
- [ ] **11–14 devices short of the brand index counts**: discovery and `parsers.listings` both read
  fewer devices than the index declares (Apple 153/154, Google 45/46, Honor 355/359, Huawei 556/557,
  Motorola 710/712, Oppo 433/436, Samsung 1470/1472, vivo 630/631). Find out why, so that no
  2023–2026 phone is missing.
- [ ] **Combos list**: dated 2026-11-11; refresh now and then with
  `python3 -m src.scraper combos --refresh`. Three phones are not on gsmarena yet (Galaxy Z
  Fold8, Leica Leitzphone, Aquos wish5s): rerun `parsers.combos` after a discovery. A fourth
  row, `ASUS ROG Phone 9 Pro Edition`, is reported "not found" although
  `asus_rog_phone_9_pro-13469` exists: check whether it is the same phone and add an alias in
  `parsers/combos.py` (`ALIASES`) if so.
- [ ] After any download: rerun the parsers (`listings`, `datasheets`, `combos`) and upload to S3.

## Code

- [ ] `src/parsers/datasheet_fields.py` is at 1,096 of the 1,100 lines pylint allows: split it
  before adding more.
- [ ] No test suite: the checks are the parsers' own reports (validation, unrecognized rows, lost
  tokens). Some fixture-based tests would protect the row parsers.

## Elsewhere

- [ ] Share an updated archive with the colleague: the one sent has `phone-combos/1` (no
  `capabilities`), none of today's parser fixes and 142 fewer phones.
- [ ] Rotate the Scaleway keys, if not done yet.
