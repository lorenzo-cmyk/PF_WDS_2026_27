# TODO

## scrape.py — after the fetch run has finished

`scrape.py` is not edited while `fetch` runs from it. Goal: download utilities, plus
only the parsing its flags need (TSV as working format); everything else lives in
`parse_listings.py`.

### Trim parsing to what the flags need

The flags need, per device: slug, brand, kind (only phones are fetched; watch filter),
year (`--from`/`--to`) and announcement period (Wayback "settled" rule).

- [ ] Drop the `name` TSV column: nothing reads it (`phones_from_listing`, `TSV_COLUMNS`,
      the row built in `cmd_discover`).
- [ ] Keep `type` in memory only (it decides whether to read the smartwatch filter);
      drop it from the TSV.
- [ ] Drop `all_devices.tsv` (`ALL_DEVICES_TSV`, `catalog` in `cmd_discover`): the full
      catalogue is `data/parsed/devices.jsonl` now. The completeness check against the
      index count (`short`) already works on the in-memory device list.
- [ ] Update the module docstring, the "Layout" section and the README output table.

### Correctness and robustness

- [ ] `fetch` exits 0 even when phones were deferred because gsmarena blocked us: exit
      2 when `stats["deferred"] > 0`, so a wrapper knows to re-run.
- [ ] `failed.tsv` is appended on every run, so failures repeat across runs and
      `status` never reads it: rewrite it per run (or dedupe by slug), and show the
      failure count in `status`.
- [ ] CDX outages: each `newest_capture` failure costs ~4 min of retries (15+30+60+120 s)
      before falling back to gsmarena. Fewer retries for the CDX host, or remember an
      outage for a few minutes.
- [ ] `fetch --brand` is silently ignored when targets are given: reject the
      combination or apply both.
- [ ] gsmarena requests send a browser User-Agent while Wayback gets an honest one;
      decide whether gsmarena should get the honest one too (we said: no evasion).

### Consistency with the parser

- [ ] Phone/tablet/watch classification is implemented twice (`classify` here,
      `derived_kind` + smartwatch filter in `parse_listings.py`); both give the same
      result for all 14,989 devices today. Add a check (e.g. in `parse_listings.py`
      report: compare with `phones.tsv`) so they can't drift silently.
- [ ] `valid_slug`/`SLUG_RE` duplicates the `Slug` pattern in `models.py`; fine while
      scrape.py stays dependency-free, but keep them in sync.

### Code quality

- [ ] Run black (line length 100) and pylint; remove `scrape.py` from the exclusions
      in `pyproject.toml`. Expect: long lines, missing docstrings, too-many-locals in
      `cmd_discover`/`cmd_fetch`/`read_brand`, broad `except OSError`.

## After the fetch

- [ ] Re-run `fetch` for phones deferred or failed (`status` lists what is missing).
- [ ] Upload `data/phones/` and `data/images/` to Scaleway (`rclone copy`, no
      discovery-only filter).
- [ ] Rotate the Scaleway API key and update the rclone remote.
- [ ] Parser for the datasheet pages (`data/phones/*.html`), same approach: Pydantic
      models, lossless, validated output.
