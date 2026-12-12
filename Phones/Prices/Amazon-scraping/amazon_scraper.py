import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus
from bs4 import BeautifulSoup
from curl_cffi import requests

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_CATALOG = BASE_DIR / "rag_price_catalog_discovered.json"
STATE_FILE = BASE_DIR / "discovery_state.json"

# --- Configuration Flags ---
MIN_PRICE_EUR = 65.0
MAX_PRICE_EUR = 2800.0
MIN_YEAR = 2023
MAX_PAGES_PER_QUERY = 6

# True = visits /dp/{asin} for each unique candidate to extract "Disponibile su Amazon.it a partire dal"
FETCH_LISTING_DATE = True

# True = keeps 1 entry per (Model, Storage), e.g. 128GB and 256GB separately
DEDUPLICATE_BY_STORAGE = True

DISCOVERY_QUERIES = [
    "Apple iPhone",
    "Samsung Galaxy smartphone",
    "Google Pixel smartphone",
    "Xiaomi smartphone",
    "Redmi smartphone",
    "POCO smartphone",
    "OPPO smartphone",
    "realme smartphone",
    "OnePlus smartphone",
    "vivo smartphone",
    "Sony Xperia",
    "Nothing Phone",
    "Motorola smartphone",
    "HONOR smartphone",
    "ASUS smartphone",
    "nubia smartphone",
    "REDMAGIC smartphone",
    "TCL smartphone",
    "Fairphone",
    "smartphone 5g",
]

KNOWN_BRANDS = [
    "Apple", "Samsung", "Google", "Xiaomi", "Redmi", "POCO", "OPPO",
    "realme", "OnePlus", "vivo", "Sony", "Nothing", "CMF", "Motorola",
    "HONOR", "ASUS", "nubia", "REDMAGIC", "TCL", "Fairphone", "HMD", "Nokia",
]

ITALIAN_MONTHS = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4,
    "maggio": 5, "giugno": 6, "luglio": 7, "agosto": 8,
    "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}

REFURBISHED_PATTERN = re.compile(
    r"\b(ricondizionat[oaie]|renewed|refurbished|usat[oaie]|seconda\s+mano|"
    r"grado\s+[abc]|ex[\s-]?demo|rigenerat[oaie])\b",
    re.IGNORECASE,
)

ACCESSORY_OR_NON_SMARTPHONE_PATTERN = re.compile(
    r"\b(cover|custodia|pellicola|vetro\s+temperato|caricabatterie|caricatore|"
    r"cavo|alimentatore|supporto|auricolari|cuffie|smartwatch|orologio|tablet|ipad|"
    r"galaxy\s+tab|redmi\s+pad|tasti\s+grandi|per\s+anziani|telefono\s+fisso|"
    r"cordless|ricambio|batteria\s+di\s+ricambio|schermo\s+lcd|walkie\s+talkie)\b",
    re.IGNORECASE,
)

COMPATIBLE_WITH_PATTERN = re.compile(
    r"\b(per|for|compatibile\s+con|adatto\s+a)\s+"
    r"(apple|iphone|samsung|galaxy|xiaomi|redmi|poco|google|pixel|motorola|"
    r"honor|oppo|realme|oneplus|vivo|sony|nothing|asus|nubia|redmagic|tcl|fairphone)\b",
    re.IGNORECASE,
)

PRE_2023_PATTERN = re.compile(
    r"\b("
    r"iphone\s+(se|xr|xs|x|7|8|11|12|13|14)\b|"
    r"galaxy\s+(s10|s20|s21|s22|note\s*10|note\s*20|a12|a13|a22|a23|a32|a33|a51|a52|a53|m12|m13|m23|m33|m53|z\s*flip\s*[34]|z\s*fold\s*[234])\b|"
    r"pixel\s+(4a?|5a?|6a?|6\s+pro|7|7\s+pro)\b|"
    r"xiaomi\s+(11|11t|12|12t|12x|mi\s*10|mi\s*11)\b|"
    r"redmi\s+(note\s*9|note\s*10|note\s*11|9a|9c|10|10c)\b|"
    r"poco\s+(x3|x4|f3|f4|m3|m4)\b|"
    r"oneplus\s+(8|8t|9|9r|10\s*pro|10t|nord\s*2|nord\s*2t|nord\s*ce\s*2)\b|"
    r"oppo\s+(find\s*x3|find\s*x5|reno\s*[45678])\b|"
    r"realme\s+(gt\s*2|gt\s*neo\s*[23]|[789]\s*pro|c30|c31|c33|c35)\b|"
    r"motorola\s+(edge\s*20|edge\s*30|moto\s*g[12345678]2|moto\s*g[123456]0|razr\s*2022)\b|"
    r"honor\s+(50|70|magic\s*4)\b|"
    r"xperia\s+(1\s+iii|1\s+iv|5\s+iii|5\s+iv|10\s+iii|10\s+iv)\b|"
    r"nothing\s+phone\s*\(?1\)?\b|"
    r"zenfone\s+[89]\b|rog\s+phone\s+[56]\b|"
    r"redmagic\s+[67]s?\b|"
    r"fairphone\s+[34]\b|"
    r"tcl\s+(20|30)\b"
    r")",
    re.IGNORECASE,
)

COLOR_WORDS_PATTERN = re.compile(
    r"\b(nero|bianco|blu|azzurro|verde|rosso|giallo|viola|rosa|arancione|grigio|"
    r"argento|oro|bronzo|titanio|grafite|ossidiana|porcellana|lavanda|menta|"
    r"black|white|blue|green|red|yellow|purple|violet|pink|orange|grey|gray|"
    r"silver|gold|bronze|titanium|obsidian|porcelain|lavender|mint|midnight|"
    r"starlight|graphite|cream|beige|brown|marrone|celeste|corallo|coral)\b.*$",
    re.IGNORECASE,
)


def is_captcha_or_blocked(status_code: int, html: str) -> bool:
    if status_code in (403, 429, 503):
        return True
    lower_html = html.lower()
    markers = (
        "digita i caratteri che vedi",
        "inserisci i caratteri visualizzati",
        "api-services-support@amazon.com",
        "opps! qualcosa è andato storto",
        "validatecaptcha",
    )
    return any(m in lower_html for m in markers)


def is_valid_candidate(title: str, card_text: str, price: float) -> bool:
    if not (MIN_PRICE_EUR <= price <= MAX_PRICE_EUR):
        return False
    combined = f"{title} {card_text}"
    if REFURBISHED_PATTERN.search(combined):
        return False
    if ACCESSORY_OR_NON_SMARTPHONE_PATTERN.search(title):
        return False
    if COMPATIBLE_WITH_PATTERN.search(title):
        return False
    if PRE_2023_PATTERN.search(title):
        return False
    return True


def extract_brand(title: str) -> str:
    for brand in KNOWN_BRANDS:
        if re.search(rf"\b{re.escape(brand)}\b", title, re.IGNORECASE):
            return brand
    first_word = title.split()[0] if title.split() else "Other"
    return re.sub(r"[^a-zA-Z0-9]", "", first_word) or "Other"


def extract_storage(title: str) -> str:
    combo = re.search(r"\b(?:4|6|8|12|16|24)\s*[+/]\s*(64|128|256|512)\s*GB\b", title, re.IGNORECASE)
    if combo:
        return f"{combo.group(1)}GB"

    tb_match = re.search(r"\b(1|2)\s*TB\b", title, re.IGNORECASE)
    if tb_match:
        return f"{tb_match.group(1)}TB"

    gb_matches = re.findall(r"\b(32|64|128|256|512)\s*GB\b", title, re.IGNORECASE)
    if gb_matches:
        return f"{max(int(x) for x in gb_matches)}GB"

    return "UNKNOWN"


def extract_canonical_model(title: str, brand: str) -> str:
    cut_pattern = (
        r"\s*(?:,| - | – | — |\||\[|\(|"
        r"\bsmartphone\b|\btelefono\b|\bcellulare\b|\bdisplay\b|\bschermo\b|"
        r"\bfotocamera\b|\bbatteria\b|\bversione\b|\bgaranzia\b|\bsbloccato\b|"
        r"\bdual\s*sim\b|\bandroid\b|\bcon\s+ai\b|\bprocessore\b|\bricarica\b)"
    )
    core = re.split(cut_pattern, title, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    core = re.sub(r"\b\d+\s*[+/]\s*\d+\s*(?:GB|TB)\b", "", core, flags=re.IGNORECASE)
    core = re.sub(r"\b\d+\s*(?:GB|TB)(?:\s*RAM|\s*ROM)?\b", "", core, flags=re.IGNORECASE)
    core = COLOR_WORDS_PATTERN.sub("", core).strip(" -–—,./")
    core = re.sub(r"\s+", " ", core).strip()

    if brand != "Other" and not re.search(rf"\b{re.escape(brand)}\b", core, re.IGNORECASE):
        core = f"{brand} {core}"

    return core


def build_dedup_key(brand: str, canonical_model: str, storage: str) -> str:
    model_slug = re.sub(r"[^a-z0-9]+", "_", canonical_model.lower()).strip("_")
    if DEDUPLICATE_BY_STORAGE and storage != "UNKNOWN":
        return f"{brand.lower()}|{model_slug}|{storage.lower()}"
    return f"{brand.lower()}|{model_slug}"


def parse_eur_price(price_str: str) -> float | None:
    if not price_str:
        return None
    cleaned = re.sub(r"[^\d,.]", "", price_str)
    if not cleaned:
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_search_page(html: str) -> tuple[int, list[dict]]:
    """
    Returns (total_raw_cards, parsed_organic_items).
    total_raw_cards == 0 on a valid query indicates a soft-block by Amazon.
    """
    soup = BeautifulSoup(html, "html.parser")
    raw_cards = soup.select('div[data-component-type="s-search-result"]')
    items = []

    for card in raw_cards:
        asin = card.get("data-asin", "").strip()
        if not asin or card.select_one(".puis-sponsored-label-text"):
            continue

        title_el = (
            card.select_one('div[data-cy="title-recipe"] h2 span')
            or card.select_one("h2 a span")
            or card.select_one("h2 span")
        )
        price_el = card.select_one(".a-price .a-offscreen")
        if not title_el or not price_el:
            continue

        title = title_el.get_text(strip=True)
        price = parse_eur_price(price_el.get_text(strip=True))
        if title and price is not None:
            items.append({
                "asin": asin,
                "title": title,
                "card_text": card.get_text(" ", strip=True),
                "price": price,
            })

    return len(raw_cards), items


def fetch_amazon_listing_date(session: requests.Session, asin: str) -> tuple[str | None, int | None]:
    """
    Visits /dp/{asin} and parses 'Disponibile su Amazon.it a partire dal : GG mese AAAA'.
    Returns (iso_date_str, year_int).
    """
    dp_url = f"https://www.amazon.it/dp/{asin}"
    res = session.get(dp_url, headers={"Referer": "https://www.amazon.it/"}, timeout=30)

    if is_captcha_or_blocked(res.status_code, res.text):
        raise ConnectionAbortedError("Blocked while checking product listing date")

    # Search full text for Italian "Disponibile su Amazon.it a partire dal"
    page_text = BeautifulSoup(res.text, "html.parser").get_text(" ", strip=True)
    match = re.search(
        r"Disponibile\s+su\s+Amazon\.it\s+a\s+partire\s+dal\s*:?\s*"
        r"(\d{1,2})\s+([a-zà]+)\s+(20\d{2})",
        page_text,
        re.IGNORECASE,
    )
    if not match:
        return None, None

    day = int(match.group(1))
    month_name = match.group(2).lower()
    year = int(match.group(3))
    month = ITALIAN_MONTHS.get(month_name)

    if not month:
        return f"{year}-01-01", year

    return f"{year:04d}-{month:02d}-{day:02d}", year


def load_json(filepath: Path, default):
    if filepath.exists():
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(filepath: Path, data) -> None:
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def create_session() -> requests.Session:
    session = requests.Session(impersonate="chrome")
    session.headers.update({
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
        "Upgrade-Insecure-Requests": "1",
    })
    session.get("https://www.amazon.it/", timeout=30)
    time.sleep(random.uniform(2.5, 4.5))
    return session


def main():
    catalog = load_json(OUTPUT_CATALOG, [])
    state = load_json(STATE_FILE, {"completed_pages": [], "seen_keys": []})

    completed_pages = set(state["completed_pages"])
    seen_keys = set(state["seen_keys"])

    for entry in catalog:
        seen_keys.add(entry["dedup_key"])

    print(f"Loaded {len(catalog)} unique models from existing catalog.")
    session = create_session()
    consecutive_blocks = 0
    total_requests = 0

    for query in DISCOVERY_QUERIES:
        empty_streak = 0

        for page in range(1, MAX_PAGES_PER_QUERY + 1):
            page_id = f"{query}|p{page}"
            if page_id in completed_pages:
                continue

            url = f"https://www.amazon.it/s?k={quote_plus(query)}&i=electronics&page={page}"

            page_done = False
            for attempt in range(1, 3):
                try:
                    res = session.get(url, headers={"Referer": "https://www.amazon.it/"}, timeout=30)
                    total_requests += 1

                    raw_count, listings = parse_search_page(res.text)

                    is_soft_block = (page == 1 and raw_count == 0)

                    if is_captcha_or_blocked(res.status_code, res.text) or is_soft_block:
                        consecutive_blocks += 1
                        reason_tag = "Soft-block (0 cards)" if is_soft_block else f"HTTP {res.status_code}/CAPTCHA"
                        print(f"BLOCK [{query} - p{page}] {reason_tag} (attempt {attempt}/2)")

                        save_json(OUTPUT_CATALOG, catalog)
                        save_json(STATE_FILE, {"completed_pages": list(completed_pages), "seen_keys": list(seen_keys)})

                        if consecutive_blocks >= 4:
                            print("\nStopped after 4 consecutive blocks. Re-run later to resume automatically.")
                            return

                        cooldown = random.uniform(45.0, 75.0)
                        print(f"Cooling down for {cooldown:.0f}s and rotating session...")
                        time.sleep(cooldown)
                        session = create_session()
                        continue

                    consecutive_blocks = 0

                    if raw_count == 0 and page > 1:
                        print(f"END   [{query} - p{page}] Reached last page.")
                        completed_pages.add(page_id)
                        page_done = True
                        empty_streak = 99
                        break

                    added_on_page = 0
                    for item in listings:
                        if not is_valid_candidate(item["title"], item["card_text"], item["price"]):
                            continue

                        brand = extract_brand(item["title"])
                        canonical_model = extract_canonical_model(item["title"], brand)
                        storage = extract_storage(item["title"])
                        dedup_key = build_dedup_key(brand, canonical_model, storage)

                        if dedup_key in seen_keys:
                            continue

                        listing_date = None
                        if FETCH_LISTING_DATE:
                            time.sleep(random.uniform(3.0, 5.5))
                            listing_date, listing_year = fetch_amazon_listing_date(session, item["asin"])
                            total_requests += 1
                            if listing_year is not None and listing_year < MIN_YEAR:
                                print(f"  OLD  Skipped '{canonical_model}' (listed {listing_date} < {MIN_YEAR})")
                                seen_keys.add(dedup_key)
                                continue

                        seen_keys.add(dedup_key)
                        added_on_page += 1
                        catalog.append({
                            "dedup_key": dedup_key,
                            "brand": brand,
                            "model": canonical_model,
                            "storage": storage,
                            "amazon_first_available": listing_date,
                            "discovery_query": query,
                            "amazon_title": item["title"],
                            "price_eur": item["price"],
                            "asin": item["asin"],
                            "url": f"https://www.amazon.it/dp/{item['asin']}",
                            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                        })

                    completed_pages.add(page_id)
                    page_done = True
                    print(
                        f"OK    [{query} - p{page}] +{added_on_page} new models "
                        f"(Total unique: {len(catalog)})"
                    )

                    save_json(OUTPUT_CATALOG, catalog)
                    save_json(STATE_FILE, {"completed_pages": list(completed_pages), "seen_keys": list(seen_keys)})

                    if added_on_page == 0:
                        empty_streak += 1
                    else:
                        empty_streak = 0

                    time.sleep(random.uniform(4.5, 8.5))

                    if total_requests % 25 == 0:
                        pause = random.uniform(25.0, 40.0)
                        print(f"--- Batch pause ({pause:.0f}s) ---")
                        time.sleep(pause)

                    break

                except ConnectionAbortedError as dp_block:
                    consecutive_blocks += 1
                    print(f"BLOCK [{query} - p{page}] {dp_block}")
                    cooldown = random.uniform(45.0, 75.0)
                    time.sleep(cooldown)
                    session = create_session()
                except Exception as e:
                    print(f"ERR   [{query} - p{page}] {e}")
                    time.sleep(5)

            if not page_done or empty_streak >= 2:
                print(f"NEXT  [{query}] Moving to next query.")
                break

    print("\n--- Discovery Completed ---")
    print(f"Total unique smartphones saved to '{OUTPUT_CATALOG.name}': {len(catalog)}")


if __name__ == "__main__":
    main()
