"""
One product tile of a saved listing page (the HTML between two `result-item` blocks) parsed into
a dict of the fields the tile shows.

Nothing here reads a file or a manifest: the input is the page's HTML text, so it is the
raw pages that are parsed, never idealo's site. Fields the tile does not show are absent.

Not every tile is a product: page 1 of a listing sometimes carries a sponsored tile
("Sponsorizzato"), the advert of one shop's offer with no product id, no description and no offer
count. `is_sponsored` tells it from a product, and the page parser counts it and goes on.
"""

from __future__ import annotations

import re
from html import unescape

from .specs import parse_specs, rebuild
from .text import it_format, it_number, squash

TILE_START = '<div data-testid="result-item" class='
# what follows the last tile of a page
PAGE_TAIL = (
    'data-testid="pagination"',
    'data-testid="black-friday-image-mobile"',
    'data-testid="related-queries"',
)
SPONSORED_MARKER = 'data-testid="sponsored-badge"'
ID_RE = re.compile(r"&quot;id&quot;:&quot;(\d+)&quot;")
URL_RE = re.compile(r'data-testid="resultItemLink"><a href="([^"]+)"')
TITLE_RE = re.compile(r'data-testid="product-summary-title"[^>]*>(.*?)</div>', re.S)
DESCRIPTION_RE = re.compile(r'<p class="relative mb-0 mt-1\.25[^>]*>(.*?)</p>', re.S)
SPAN_RE = re.compile(r"<span[^>]*>(.*?)</span>", re.S)
PRICE_BLOCK_RE = re.compile(r'data-testid="detailed-price-info" [^>]*>(.*?)</div></div>', re.S)
OFFERS_RE = re.compile(r"(\d+) offert[ae]")
AMOUNT_RE = re.compile(r"€ ([\d.]+,\d{2})")
RATING_BLOCK_RE = re.compile(r'data-testid="product-rating"(.*?)(?=<div class="mt-auto")', re.S)
STARS_RE = re.compile(r'role="meter" aria-label="([\d.]+) su 5"')
PERCENT_RE = re.compile(r"--rating-percent:([\d.]+)%")
REVIEWS_RE = re.compile(r"</div><span[^>]*>(\d+(?:\.\d{3})*)</span>")
SCORE_RE = re.compile(r"Voto medio<!-- --> <!-- -->(\d+(?:,\d+)?)/10")
ENERGY_RE = re.compile(
    r'energylabels\.idealo\.com/energy-labels/[^"]*?/([A-G])-[^"]*" alt="([^"]*)"'
)
IMAGE_RE = re.compile(
    r'data-testid="result-item-image" title="([^"]*)" src="([^"]+)"\s+(?:srcSet="([^"]*)")?\s*'
    r'alt="([^"]*)"'
)
SRCSET_RE = re.compile(r"(\S+) (\d)x")
DISCOUNT_LABEL_RE = re.compile(r'aria-label="Discount -(\d+)"')
DISCOUNT_TEXT_RE = re.compile(r"^\s*-\s*(\d+)\s*%")
TESTID_RE = re.compile(r'data-testid="([^"]+)"')
# every data-testid a tile is known to hold; a new one is an element the parser does not read
KNOWN_TESTIDS = frozenset(
    {
        "Icon",
        "result-item",
        "item-tile",
        "wishlist-heart",
        "result-item-image",
        "energy-image",
        "bestseller-badge",
        "black-friday-badge",
        "sponsored-badge",
        "info-tooltip-trigger",
        "unit-product-summary",
        "resultItemLink",
        "link",
        "form",
        "button",
        "product-summary-title",
        "product-rating",
        "detailed-price-info",
        "detailed-price-info-price",
        "product-information-overlay-trigger",
    }
)
TAG_RE = re.compile(r"<[^>]+>")


def split_tiles(html: str) -> list[str]:
    """The HTML of each product tile of a page, in page order."""
    starts = [m.start() for m in re.finditer(re.escape(TILE_START), html)]
    tiles = []
    for index, start in enumerate(starts):
        if index + 1 < len(starts):
            end = starts[index + 1]
        else:
            tails = [html.find(mark, start) for mark in PAGE_TAIL]
            end = min((t for t in tails if t != -1), default=len(html))
        tiles.append(html[start:end])
    return tiles


def is_sponsored(tile: str) -> bool:
    """True for the sponsored tile of a page: marked as such, and with no product id."""
    return SPONSORED_MARKER in tile and ID_RE.search(tile) is None


def page_product_ids(html: str) -> list[int] | None:
    """The product ids the page announces in its analytics data layer, in page order."""
    match = re.search(r'"product_ids":\[([\d,]*)\]', html)
    return [int(i) for i in match.group(1).split(",") if i] if match else None


def _text(fragment: str) -> str:
    return squash(unescape(TAG_RE.sub("", fragment)))


def _price(block: str, warnings: list[str]) -> tuple[dict, int]:
    amount = AMOUNT_RE.search(block)
    offers = OFFERS_RE.search(block)
    if not amount or not offers:
        raise ValueError("price or number of offers not found")
    price = {"amount": it_number(amount.group(1)), "currency": "EUR"}
    if "a partire da" in block:
        price["from_price"] = True
    if f"€ {it_format(price['amount'], 2)}" != f"€ {amount.group(1)}":
        warnings.append(f"price {amount.group(1)!r} is not what its number says")
    return price, int(offers.group(1))


def _rating(tile: str, warnings: list[str]) -> dict | None:
    block = RATING_BLOCK_RE.search(tile)
    if not block:
        return None
    text = block.group(1)
    stars = STARS_RE.search(text)
    if not stars:
        warnings.append("rating block without stars")
        return None
    rating: dict = {"stars": it_number(stars.group(1).replace(".", ","))}
    if reviews := REVIEWS_RE.search(text):
        rating["count"] = it_number(reviews.group(1))
    if score := SCORE_RE.search(text):
        rating["score_10"] = it_number(score.group(1))
    percent = PERCENT_RE.search(text)
    if percent and abs(float(percent.group(1)) - float(stars.group(1)) * 20) > 0.5:
        warnings.append(f"rating bar says {percent.group(1)}%, the stars {stars.group(1)}")
    return rating


def _badges(tile: str, warnings: list[str]) -> list[dict]:
    """'Più venduto', the Black Friday logo, and the '-14 %' discount label."""
    badges = []
    if 'data-testid="bestseller-badge"' in tile:
        badges.append({"type": "bestseller"})
    if 'data-testid="black-friday-badge"' in tile:
        badges.append({"type": "black_friday"})  # a logo: the percentage is the discount's
    if label := DISCOUNT_LABEL_RE.search(tile):
        badges.append({"type": "discount", "discount_percent": int(label.group(1))})
        after = tile.find(">", label.end()) + 1  # what the label's element holds
        shown = DISCOUNT_TEXT_RE.search(_text(tile[after : after + 600]))
        if not shown or shown.group(1) != label.group(1):
            warnings.append("the discount label and the discount shown differ")
    return badges


def _image(tile: str, name: str, warnings: list[str]) -> dict:
    match = IMAGE_RE.search(tile)
    if not match:
        raise ValueError("picture not found")
    title, src, srcset, alt = match.groups()
    image = {"url": unescape(src)}
    densities = {int(d): unescape(u) for u, d in SRCSET_RE.findall(srcset or "")}
    if 2 in densities:
        image["url_2x"] = densities[2]
    if densities.get(1, image["url"]) != image["url"]:
        warnings.append("the picture's srcset 1x differs from its src")
    if unescape(title) != name or unescape(alt) != name:
        warnings.append("the picture's title or alt differs from the product name")
    return image


def _specs(text: str, warnings: list[str]) -> dict:
    specs = parse_specs(text)
    if rebuild(specs) != text:
        warnings.append(f"the description is not what its fields say: {rebuild(specs)!r}")
    if specs.get("other"):
        warnings.append(f"description items not recognized: {specs['other']}")
    return specs


def _unread(tile: str, has_url: bool, warnings: list[str]) -> None:
    """Warn about what the tile holds that nothing above read: a lossless parse says so."""
    if unknown := sorted(set(TESTID_RE.findall(tile)) - KNOWN_TESTIDS):
        warnings.append(f"elements the parser does not read: {unknown}")
    if SPONSORED_MARKER in tile:  # with a product id: kept as a product, but not silently
        warnings.append("the tile is marked as sponsored")
    if not has_url and 'data-testid="form"' not in tile:
        warnings.append("no link to the product page and no form to it either")


def _required(tile: str) -> tuple[int, str, str, str]:
    """(id, name, description, price block) of a tile: what every tile has."""
    found = ID_RE.search(tile)
    title = TITLE_RE.search(tile)
    description = DESCRIPTION_RE.search(tile)
    block = PRICE_BLOCK_RE.search(tile)
    if not (found and title and description and block):
        raise ValueError("tile without id, title, description or price")
    text = squash(unescape("".join(SPAN_RE.findall(description.group(1)))))
    return int(found.group(1)), _text(title.group(1)), text, block.group(1)


def parse_tile(tile: str) -> dict:
    """The fields of one tile; ValueError when it lacks what every tile has (id, name, price...)."""
    warnings: list[str] = []
    pid, name, text, block = _required(tile)
    specs = _specs(text, warnings)
    price, offers = _price(block, warnings)
    doc: dict = {
        "id": pid,
        "name": name,
        "description": text,
        "specs": specs,
        "price": price,
        "offers": offers,
        "image": _image(tile, name, warnings),
    }
    link = URL_RE.search(tile)
    if link:
        doc["url"] = unescape(link.group(1))
    if rating := _rating(tile, warnings):
        doc["rating"] = rating
    if energy := ENERGY_RE.search(tile):
        doc["energy_class"] = energy.group(1)
        if energy.group(2) != energy.group(1):
            warnings.append("the energy label's alt differs from its picture")
    if badges := _badges(tile, warnings):
        doc["badges"] = badges
    _unread(tile, link is not None, warnings)
    if warnings:
        doc["warnings"] = warnings
    return doc
