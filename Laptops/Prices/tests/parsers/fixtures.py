"""Synthetic idealo pages and snapshots for the parser tests (the markup mirrors the real tiles)."""

# pylint: disable=missing-function-docstring,too-many-arguments,too-many-locals

import json
import re
from pathlib import Path

from src.scraper.plan import Plan, Slice
from src.scraper.store import Snapshot, write_plan

DESCRIPTION = (
    "Notebook AI, 16 Pollici, WUXGA, Formato immagine 16:10, Processore AMD Ryzen AI 7 350, "
    "RAM 32 GB, Dimensione SSD 1.000 GB, Windows 11 Home, 2,1 kg"
)
YEAR_2023, YEAR_2024 = 104247101, 104832283


def tile(
    pid: int = 207643424,
    name: str = "Lenovo V15 G5",
    *,
    description: str = DESCRIPTION,
    price: str = "€ 835,90",
    offers: int = 341,
    link: bool = True,
    rating: tuple[str, str | None, str | None, str] | None = None,
    energy: str | None = None,
    bestseller: bool = False,
    black_friday: bool = False,
    discount: int | None = None,
    alt: str | None = None,
) -> str:
    """One `result-item` block. `rating` is (stars, review count, score out of 10, bar percent)."""
    items = description.split(", ")
    spans = f"<span>{', '.join(items[:3])}</span><span class=\"hidden md:inline\">"
    spans += (", " + ", ".join(items[3:]) if items[3:] else "") + "</span>"
    title = f'<div data-testid="product-summary-title" class="x">{name}</div>'
    slug = name.lower().replace(" ", "-")
    if link:
        head = (
            f'<a href="https://www.idealo.it/confronta-prezzi/{pid}/{slug}.html" '
            f'class="block w-full" data-testid="link">{title}</a>'
        )
    else:
        head = (
            '<form class="contents" data-testid="form" action="https://www.idealo.it/ipc/prg" '
            'method="POST"><input type="hidden" name="value" value="abc"/>'
            f'<button type="submit" data-testid="button"><div>{title}</div></button></form>'
        )
    rating_html = ""
    if rating:
        stars, count, score, percent = rating
        rating_html = '<div data-testid="product-rating" class="flex">'
        if score:
            rating_html += f"<span>Voto medio<!-- --> <!-- -->{score}/10</span>"
        rating_html += (
            f'<div class="flex"><div class="_rating_1" style="--rating-percent:{percent}%" '
            f'role="meter" aria-label="{stars} su 5"></div>'
        )
        rating_html += f"<span>{count}</span>" if count else ""
        rating_html += "</div></div>"
    badges = '<div class="absolute left-1 flex flex-col gap-1 top-2">'
    if bestseller:
        badges += '<div data-testid="bestseller-badge"><span>Più venduto</span></div>'
    if black_friday or discount is not None:
        badges += '<button data-testid="info-tooltip-trigger"><div class="flex">'
        if black_friday:
            badges += (
                '<svg viewBox="0 0 1 1" data-testid="black-friday-badge" role="img" '
                'aria-label="Black Friday"><path d="M0"/></svg>'
            )
        if discount is not None:
            badges += (
                f'<div aria-label="Discount -{discount}"><div>-<!-- -->{discount}<span> %</span>'
                "</div></div>"
            )
        badges += "</div></button>"
    badges += "</div>"
    energy_html = ""
    if energy:
        energy_html = (
            '<div data-testid="energy-image" class="h-5"><img src="https://energylabels.idealo.com'
            f'/energy-labels/arrows-with-scale/{energy}-Right-WithAGScale.svg" alt="{energy}"/>'
            "</div>"
        )
    base = f"https://cdn.idealo.com/folder/Product/{pid}/s10_produktbild_"
    return (
        '<div data-testid="result-item" class="-mr-px"><div data-testid="item-tile">'
        f'<button data-testid="wishlist-heart" data-wishlist-heart="{{&quot;id&quot;:&quot;{pid}'
        '&quot;,&quot;type&quot;:&quot;PRODUCT&quot;}"></button>'
        f'<img data-testid="result-item-image" title="{name}" src="{base}mittelgross/{slug}.jpg" '
        f'srcSet="{base}mittelgross/{slug}.jpg 1x, {base}gross/{slug}.jpg 2x" '
        f'alt="{alt or name}" width="168"/>{energy_html}{badges}'
        f'<div data-testid="unit-product-summary"><div class="flex w-full" '
        f'data-testid="resultItemLink">{head}</div><div><p class="relative mb-0 mt-1.25 text-xs">'
        f"{spans}</p></div></div>{rating_html}"
        '<div class="mt-auto"><div data-testid="detailed-price-info" data-view-mode="grid" '
        f'class="flex"><div class="text-xs">{offers} offert{"a" if offers == 1 else "e"}</div>'
        '<div data-testid="detailed-price-info-price" class="flex">'
        f'{"<span>a partire da</span>" if offers > 1 else ""}<span>{price}</span></div></div></div>'
        "</div></div>"
    )


def sponsored_tile(position: int = 4) -> str:
    """The advert page 1 carries: one shop's offer, no product id, no description, no offers."""
    return (
        '<div data-testid="result-item" class="-mr-px"><div role="button" data-testid="item-tile" '
        f'data-theme="card" id="sponsored-item-{position}"><img data-testid="result-item-image" '
        'title="Lenovo ThinkBook 16p G6" src="https://cdn.idealo.com/folder/Product/212605/3/'
        '212605398/s10_produktbild_mittelgross/lenovo-thinkbook-16p-g6.jpg" alt="Lenovo ThinkBook '
        '16p G6"/><button data-testid="info-tooltip-trigger"><span data-testid="sponsored-badge">'
        '<span>Sponsorizzato</span></span></button><div data-testid="unit-product-summary">'
        '<div data-testid="resultItemLink"><a href="https://www.idealo.it/relocator/relocate?'
        'offerKey=b33e&amp;price=2676.80&amp;sid=307643&amp;type=sponsoredoffer" '
        'data-testid="link"><div data-testid="product-summary-title">Lenovo ThinkBook 16p G6'
        '</div></a></div></div><div data-testid="price-info-price">€ 2.676,80<span> IVA compresa'
        "</span></div></div></div>"
    )


def listing(tiles: list[str], ids: list[int] | None = None) -> bytes:
    """A listing page holding `tiles`; `ids` overrides the ids its data layer announces (the
    sponsored tile has none, and the data layer does not list it)."""
    found = (
        ids
        if ids is not None
        else [int(m[1]) for t in tiles if (m := re.search(r"&quot;id&quot;:&quot;(\d+)", t))]
    )
    layer = f'var utag_data = [{{"product_ids":[{",".join(map(str, found))}]}}];'
    return (
        f'<html><script id="tagManagerDataLayer">{layer}</script>Mostra prodotti usati: No'
        f'<div data-testid="result-list">{"".join(tiles)}</div>'
        '<div data-testid="pagination"><a data-testid="link">1</a></div>'
        '<div data-testid="related-queries"><span data-testid="bestseller-badge"></span></div>'
        "</html>"
    ).encode()


def build_snapshot(
    root: Path,
    slices: dict[str, list[list[str]]],
    total: int | None = None,
    date: str = "2026-11-20",
) -> Path:
    """A snapshot folder: `slices` maps a slice key to its pages, each a list of tile HTML."""
    directory = root / "snapshots" / date
    plan_slices = []
    for key, pages in slices.items():
        brand = int(key.split("-")[1])
        ids = (brand, YEAR_2023) if key.count("-") == 2 else (brand, YEAR_2023, YEAR_2024)
        label = key.split("-")[0].title() + (f" {key[-4:]}" if key.count("-") == 2 else "")
        count = sum("sponsored-badge" not in t for p in pages for t in p)  # products only
        plan_slices.append(Slice(key, label, ids, count))
        snapshot = Snapshot(directory / key)
        for number, tiles in enumerate(pages, 1):
            snapshot.save(number, listing(tiles), len(pages), count)
    write_plan(directory, Plan("oE2oJ0", plan_slices, total))
    return directory


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
