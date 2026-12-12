# The Amazon Scraper

This script has been run separately from the other price scrapers to extract prices from Amazon and integrate them with those from Idealo. 
There isn't a version for laptops as, late into the execution, the website was continuously blocking this script, even with all the employed countermeasures. 
The script performs discovery, filtering and deduplication ahead of saving the found prices.

---

## Key Features & Pipeline Architecture

1. **Dynamic Brand & Catch-All Discovery**
   - Iterates over 20 targeted queries covering 19 major smartphone manufacturers (Apple, Samsung, Google, Xiaomi, Redmi, POCO, OPPO, realme, OnePlus, vivo, Sony, Nothing, Motorola, HONOR, ASUS, nubia, REDMAGIC, TCL, Fairphone) plus a generic `"smartphone 5g"` sweep.
   - Paginates search results up to `MAX_PAGES_PER_QUERY` (default: `6`) and automatically moves to the next query if two consecutive pages yield no new valid models.

2. **Multi-Stage Data Cleaning & Filtering (`is_valid_candidate`)**
   - **Price Guardrails:** Discards listings outside the `€65.00 – €2,800.00` range to exclude accessories and pricing outliers.
   - **Refurbished & Used Exclusion:** Scans both the listing title and the full product card text (catching external *Amazon Renewed* badges) to filter out refurbished, renewed, open-box, or graded second-hand devices.
   - **Accessory & Non-Smartphone Filtering:** Rejects cases, screen protectors, chargers, smartwatches, tablets, senior feature phones, and compatibility listings (e.g., *"Cover per iPhone..."*).
   - **Release Year Filtering (2023+):**
     - *Heuristic Title Filter (`PRE_2023_PATTERN`):* Immediately skips pre-2023 device generations without incurring extra HTTP requests.
     - *Listing Date Verification (`FETCH_LISTING_DATE`):* Optionally visits each candidate's product page (`/dp/{asin}`) to parse `"Disponibile su Amazon.it a partire dal"` and discards ASINs created prior to `MIN_YEAR` (`2023`).

3. **Canonical Model Extraction & Deduplication**
   - Normalizes brand names, extracts ROM capacity while ignoring RAM sizes (e.g., parsing `256GB` from `8+256GB`), and strips marketing slogans, technical specs, and color variants from raw Amazon titles.
   - Generates a deterministic `dedup_key` (`brand|canonical_model|storage` when `DEDUPLICATE_BY_STORAGE=True`, or `brand|canonical_model` otherwise) to ensure **one representative price per SKU**.

4. **Anti-Bot Evasion & Session Resilience**
   - Uses `curl_cffi` with Chrome TLS fingerprint impersonation (`impersonate="chrome"`), Italian locale headers, and initial homepage cookie warm-up.
   - Applies randomized human-like jitter delays (`4.5–8.5s` between search pages, `3.0–5.5s` before `/dp/` requests) and periodic batch cooldowns (`25–40s` every 25 requests).
   - Detects both explicit blocks (HTTP `403`/`429`/`503`, CAPTCHA challenges) and silent soft-blocks (`0` product cards on page 1), triggering a `45–75s` cooldown and session rotation.

5. **Fault-Tolerant Checkpointing**
   - Saves extracted items incrementally after every page to `rag_price_catalog_discovered.json` and persists pagination/deduplication state in `discovery_state.json`, allowing seamless resumption after interruptions or IP rate-limiting.

---

## Requirements & Installation

- **Python:** `3.10+`
- **Dependencies:**
  ```bash
  pip install curl_cffi beautifulsoup4
  ```

---

## Usage

Run the script:
```bash
python amazon_scraper.py
```
- **To resume an interrupted run:** Simply re-run the command; completed pages and already-seen models are loaded automatically from `discovery_state.json`.
- **To start a fresh discovery:** Delete `discovery_state.json` (and optionally `rag_price_catalog_discovered.json`) before running.

---

## Configuration Parameters

| Flag | Default | Description |
| :--- | :--- | :--- |
| `MIN_PRICE_EUR` / `MAX_PRICE_EUR` | `65.0` / `2800.0` | Valid price window in EUR to filter out accessories and anomalies. |
| `MIN_YEAR` | `2023` | Minimum acceptable listing year when `FETCH_LISTING_DATE` is enabled. |
| `MAX_PAGES_PER_QUERY` | `6` | Maximum number of Amazon search result pages crawled per query. |
| `FETCH_LISTING_DATE` | `True` | If `True`, fetches `/dp/{asin}` to verify the Amazon listing creation date (`2023+`). Set to `False` for faster execution and fewer HTTP requests. |
| `DEDUPLICATE_BY_STORAGE` | `True` | If `True`, keeps separate entries per storage tier (e.g., `128GB` vs `256GB`). If `False`, keeps strictly one entry per model. |

---

## Output Files & JSON Schema

- **`discovery_state.json`**: Internal state file storing `completed_pages` and `seen_keys` for idempotent restarts.
- **`rag_price_catalog_discovered.json`**: Array of deduplicated smartphone objects ready for RAG ingestion:

```json
{
  "dedup_key": "google|google_pixel_9|128gb",
  "brand": "Google",
  "model": "Google Pixel 9",
  "storage": "128GB",
  "amazon_first_available": "2024-08-13",
  "discovery_query": "Google Pixel smartphone",
  "amazon_title": "Google Pixel 9 - Smartphone Android sbloccato con Gemini...",
  "price_eur": 699.0,
  "asin": "B0D7HWJDQM",
  "url": "[https://www.amazon.it/dp/B0D7HWJDQM](https://www.amazon.it/dp/B0D7HWJDQM)",
  "timestamp_utc": "2026-12-12T10:15:30.123456+00:00"
}
```

---

## Known Limitations & Testing Notes
- **Local IP Rate-Limiting:** Running from a single residential/university IP without proxy rotation requires conservative delays (~45–90 minutes for a full run, depending on whether `FETCH_LISTING_DATE` is enabled).
- **ASIN Date vs. Release Date:** Amazon's `"Disponibile su Amazon.it a partire dal"` reflects when the ASIN page was created; sellers occasionally attach newer phone models to legacy parent ASINs, which may cause valid newer devices to be filtered out when `FETCH_LISTING_DATE=True`.
- **Title Noise:** Non-standard third-party seller titles can occasionally bypass regex normalization and produce minor duplicate entries for the same device.

## Integration process with prices from Idealo
`rag_price_catalog_discovered.json` is parsed and matched together with the JSON file containing the prices from Idealo, creating the final listings database for each phone model
