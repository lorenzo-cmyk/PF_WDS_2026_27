"""
Parse the saved notebook pages (data/pages/<id>.html) into typed JSON Lines, offline:

    data/parsed/pages.jsonl        one document per page (see pages_models.py)

A page has two layouts: an older one (the title, the photo, the specifications) and a newer one
that opens with an intro block (title, teaser, summary, author, date, translations, pros and
cons). Both then hold the specifications block (`Label: value` rows, each a `specs_element`),
the average score, the reviews, a 'Comment' about the CPU and GPU, links to related articles and
to similar devices. Menus, ads, scripts, the social buttons and the ajax lists of news are the
site's, not the notebook's, and are not kept.

The parse is lossless by construction and checked two ways:

* every row of the specifications block is kept as written (`label`, `text`, `links`,
  `indicators`) next to the typed reading of the common ones, and `rebuild()` writes the block
  back from the document: its text, its link count and its indicator count must equal those of
  the page's own markup (read independently of the tree);
* every text node of the page's content is either taken by a field or is a known structural
  word ('Specifications', 'Foreign Reviews'); the rest is listed in the document's `unplaced`
  and reported.

Documents are validated with the Pydantic model in pages_models.py (the JSON Schema in schema/
is generated from it); if one is invalid nothing is written. Never contacts any endpoint.

Exit status: 0 if all is well, 1 if validation failed (nothing is written) or problems were
reported (the file is written): a page does not match its sha256, a specifications block that
does not rebuild, text that no field took.

    uv run python -m src.parsers.pages
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin

from pydantic import ValidationError

from ..scraper.config import DATA, PAGES_DIR
from ..scraper.store import read_meta, write_atomic
from ..scraper.util import configure_logging, sha256
from .htmltree import Node, Text, clean, parse
from .pages_models import DOCUMENTS
from .pages_related import parse_related
from .pages_reviews import parse_reviews
from .pages_specs import check_specs, parse_specs
from .pagetools import (
    NUM,
    DATE_RE,
    a_text,
    first,
    iso_date,
    mark,
    BLOCK_TAGS,
    nearest_block,
    number,
    page_id,
    squash,
    where,
    words,
)

logger = logging.getLogger(__name__)


PARSED_DIR = DATA / "parsed"


SCHEMA_VERSION = "notebookcheck.page/1"


# words of the page's structure: headings and buttons, placed by being recognised
STRUCTURE = {
    "Specifications",
    "Price comparison",
    "Foreign Reviews",
    "Comment",
    "More articles related to this device",
    "Related Articles",
    "[+] Add to comparison",
    "» Compare devices",
    "Current Prices",
    "|",
    "•",
}


# labels of the markup that the fields stand for ('Source:' is the `source`, 'Rating:' and 'Total
# score' the `ratings`), words of the intro block and the pros/cons headings
LABELS = {
    "...",
    "Published",
    "Pros",
    "Cons",
    "Source:",
    "Rating:",
    "Total score",
    "Archive.org version",
    "Average Score:",
    "Average of",
    "scores (from",
    "reviews)",
}


STRUCTURE_PREFIX = ("Reviews for the ",)


REST_KEYS = ("description", "comment", "unplaced")  # what collect_blocks returns


RATINGS_LINE = re.compile(r"^: \d+%( \w+: \d+%)*$")  # 'Total score': 80% price: 70% ...
SUBSCORES_RE = re.compile(r"(?:\s*(\w+):\s*(-|\d+(?:\.\d+)?)\s*%,?)+\s*")


SUBSCORE_RE = re.compile(r"(\w+):\s*(-|\d+(?:\.\d+)?)\s*%")


def parse_intro(header: Node) -> dict:
    """The newer pages' intro: text, author, date, language editions."""
    intro: dict = {}
    if node := header.find("div", "intro-text"):
        if text := words(node):
            intro["text"] = text
    if node := header.find("div", "intro-author"):
        author = node.find("a", None)
        if author is not None and "hreflang" not in author.attrs and "href" in author.attrs:
            intro["author"] = {"name": words(author), "url": author.attrs["href"]}
        if stamp := node.find("time"):
            intro["published"] = stamp.attrs.get("datetime", "")
        translations = [
            {"language": a.attrs["hreflang"], "url": a.attrs["href"]}
            for a in node.find_all("a")
            if "hreflang" in a.attrs
        ]
        if translations:
            intro["translations"] = translations
        mark(node)
    if node := header.find("div", "intro-tags"):
        mark(node)
    return {k: v for k, v in intro.items() if v}


def srcset_urls(picture: Node | None, base: str) -> list[str]:
    """The URLs of the sources of a <picture>, absolute."""
    urls = []
    if picture is None:
        return urls
    for source in picture.find_all("source"):
        for item in source.attrs.get("srcset", "").split(","):
            if item.strip():
                urls.append(urljoin(base, item.split()[0]))
    return urls


def image_of(anchor: Node, kind: str, base: str) -> dict | None:
    """An image from the `a` that wraps it."""
    img = anchor.find("img")
    if img is None:
        return None
    href, src = anchor.attrs.get("href", ""), img.attrs.get("src", "")
    target = href if href and not href.endswith("/") else src
    if not target:
        return None
    out: dict = {"kind": kind, "url": urljoin(base, target)}
    if src and urljoin(base, src) != out["url"]:
        out["thumbnail"] = urljoin(base, src)
    if srcset := srcset_urls(anchor.find("picture"), base):
        out["srcset"] = srcset
    caption = anchor.attrs.get("data-caption", "")
    if caption:
        inner = parse(caption)
        if full := inner.find("a"):
            out["full_resolution"] = urljoin(base, full.attrs.get("href", ""))
        text = clean(
            re.sub(r"\[\s*full resolution\s*\]", "", "".join(t.text for t in inner.texts()))
        )
        if text:
            out["caption"] = text
    if alt := clean(img.attrs.get("alt", "")):
        out["alt"] = alt
    if credit := anchor.find("div", "csc-image-source"):
        out["credit"] = words(credit)
    return out


def parse_images(content: Node, base: str) -> list[dict]:
    """The teaser, the photo beside the specifications and the gallery."""
    images = []
    for figure in content.find_all("figure", "news-teaser-image"):
        for anchor in figure.find_all("a"):
            if image := image_of(anchor, "teaser", base):
                if cap := figure.find("figcaption"):
                    image.setdefault("caption", words(cap))
                images.append(image)
        if cap := figure.find("figcaption"):
            mark(cap)
        for credit in figure.find_all("div", "csc-image-source"):
            mark(credit)
    for anchor in content.find_all("a", "lightbox"):
        if any(a.tag == "figure" and a.has_class("news-teaser-image") for a in anchor.ancestors()):
            continue
        in_gallery = any(
            a.tag == "figure" and a.has_class("il_img_s_sur2") for a in anchor.ancestors()
        )
        if image := image_of(anchor, "gallery" if in_gallery else "photo", base):
            images.append(image)
            for credit in anchor.find_all("div", "csc-image-source"):
                mark(credit)
    return images


def parse_pros_cons(content: Node) -> tuple[list[str], list[str]]:
    """The pros and cons lists."""
    pros, cons = [], []
    for entry in content.find_all("span", "pro_eintrag"):
        pros.append(words(entry))
    for entry in content.find_all("span", "contra_eintrag"):
        cons.append(words(entry))
    for whole in content.find_all("div", "pc_whole"):
        mark(whole)
    return pros, cons


def parse_score(content: Node) -> dict | None:
    """The average score box and the line of sub-scores under it."""
    box = content.find("div", "hreview-aggregate")
    score: dict = {}
    if box is not None:
        average = box.find("span", "average")
        text = words(average) if average is not None else ""
        if found := first(NUM, text):
            score["average_percent"] = number(found.group(1))
        rating = box.find("span", "rating")
        if rating is not None:
            tail = clean(
                "".join(t.text for t in rating.texts() if t.parent is rating).replace("-", " ")
            )
            if tail:
                score["label"] = tail
        for key, cls in (("votes", "votes"), ("reviews", "count")):
            node = box.find("span", cls)
            if node is not None and words(node).isdigit():
                score[key] = int(words(node))
        mark(box)
    for div in content.find_all("div"):
        if not div.find_all() and div.children:
            text = clean(a_text(div))
            if SUBSCORES_RE.fullmatch(text):
                score["ratings_text"] = text
                ratings = {k: number(v) for k, v in SUBSCORE_RE.findall(text) if v != "-"}
                if ratings:
                    score["ratings"] = ratings
                mark(div)
                break
    return score or None


def parse_structured(root: Node) -> dict | None:
    """The schema.org blocks (Article, Product, Product with the rating), merged."""
    out: dict = {}
    images: list[dict] = []

    def put(key: str, value) -> None:
        if value not in (None, "", []) and key not in out:
            out[key] = value

    def add_image(image) -> None:
        if isinstance(image, dict) and isinstance(image.get("url"), str):
            item = {"url": image["url"]}
            for key in ("width", "height"):
                if str(image.get(key, "")).isdigit():
                    item[key] = int(image[key])
            if item not in images:
                images.append(item)

    for script in root.find_all("script"):
        if script.attrs.get("type") != "application/ld+json":
            continue
        try:
            data = json.loads(script.raw)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        put("name", data.get("name") if isinstance(data.get("name"), str) else None)
        put("headline", data.get("headline"))
        put("description", data.get("description"))
        put("language", data.get("inLanguage"))
        put("published", data.get("datePublished"))
        put("modified", data.get("dateModified"))
        put("thumbnail_url", data.get("thumbnailUrl"))
        brand = data.get("brand")
        if isinstance(brand, dict):
            put("brand", brand.get("name"))
        author = data.get("author")
        if isinstance(author, dict) and author.get("name"):
            put("author", {k: author[k] for k in ("name", "url") if author.get(k)})
            put("author_same_as", author.get("sameAs"))
        for image in data["image"] if isinstance(data.get("image"), list) else [data.get("image")]:
            add_image(image)
        rating = data.get("aggregateRating")
        if isinstance(rating, dict):
            for key, field in (
                ("ratingValue", "rating_value"),
                ("ratingCount", "rating_count"),
                ("bestRating", "best_rating"),
                ("worstRating", "worst_rating"),
                ("itemReviewed", "reviewed"),
            ):
                if isinstance(rating.get(key), (int, float)):
                    put(field, rating[key])
    if images:
        out["images"] = images
    return out or None


def is_structure(text: str) -> bool:
    """True for the page's own words (headings, buttons)."""
    return text in STRUCTURE or text.startswith(STRUCTURE_PREFIX)


def group_texts(content: Node) -> list[tuple[Node, list[Text]]]:
    """The texts nobody took, grouped by the paragraph (or heading) they sit in."""
    groups: dict[int, tuple[Node, list[Text]]] = {}
    for text in content.texts():
        if text.placed or not text.text.strip():
            continue
        block = text.parent if text.parent.tag in BLOCK_TAGS else nearest_block(text.parent)
        if block.tag not in BLOCK_TAGS:
            block = text.parent
        groups.setdefault(id(block), (block, []))[1].append(text)
    return list(groups.values())


def block_entry(block: Node, text: str) -> dict:
    """A paragraph or heading as a `Block`: its text and the links it holds."""
    entry: dict = {"tag": block.tag, "text": text}
    anchors = [a for a in block.find_all("a") if "href" in a.attrs and nearest_block(a) is block]
    if anchors:
        entry["links"] = [{"text": clean(a_text(a)), "url": a.attrs["href"]} for a in anchors]
    return entry


def collect_blocks(
    content: Node, order: dict[int, int], spec_at: int, comment_at: int | None
) -> tuple[list[dict], list[dict], list[dict]]:
    """What is left, grouped in paragraphs: the page's own text before the specifications, the
    'Comment' after the reviews, and the unplaced."""
    description, comment, unplaced = [], [], []
    for block, texts in group_texts(content):
        text = clean("".join(t.text for t in texts))
        for item in texts:
            item.placed = True
        if is_structure(text) or not text:
            continue
        position = order[id(texts[0])]
        if block.tag in ("p", "h2", "h3") and position < spec_at:
            description.append(block_entry(block, text))
        elif block.tag in ("p", "h2", "h3") and comment_at is not None and position > comment_at:
            comment.append(block_entry(block, text))
        else:
            unplaced.append({"where": where(block), "text": text})
    return description, comment, unplaced


def strings(value) -> list[str]:
    """Every string of a document."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


def missing_text(parts: list[Node], doc: dict) -> list[dict]:
    """Text of the page's content that the document does not contain, whatever the parser
    marked: the independent check of the whole page (the specifications are checked by
    `check_specs`). Chrome (ajax lists, social buttons) and the page's own words don't count."""
    own = strings({k: v for k, v in doc.items() if k != "unplaced"})
    kept = squash(" ".join(own))
    tokens = set(re.findall(r"\w+", " ".join(own).lower())) | {"date"}  # 'Date:' labels a date
    chrome = [n for part in parts for n in part.find_all("aside", "introa_whole")]
    chrome += [n for part in parts for n in part.find_all("div", "socialarea")]
    skip = {id(t) for node in chrome for t in node.texts()}
    missing = []
    for part in parts:
        for text in part.texts():
            plain = DATE_RE.sub(lambda m: iso_date(m.group(0)) or m.group(0), clean(text.text))
            if not plain or id(text) in skip or is_structure(plain):
                continue
            if plain in LABELS or squash(plain) in kept:
                continue
            # a number or a code the document holds typed or split ('80%', 'DE→EN'): every word
            # of it is in the document (short texts only: a paragraph must be there whole)
            if (len(plain) <= 80 or RATINGS_LINE.match(plain)) and set(
                re.findall(r"\w+", plain.lower())
            ) <= tokens:
                continue
            missing.append({"where": where(text.parent), "text": plain})
    return missing


def find_content(root: Node) -> list[Node]:
    """The parts of the page that are about the notebook (not menus, footer, ajax lists)."""
    return [n for n in root.descendants() if n.attrs.get("id") in ("content", "nbc_subcontent")]


def order_of(root: Node) -> dict[int, int]:
    """The document order of every element and text."""
    order: dict[int, int] = {}

    def walk(node: Node) -> None:
        for child in node.children:
            order[id(child)] = len(order)
            if isinstance(child, Node):
                walk(child)

    walk(root)
    return order


def page_header(content: Node, source: str, meta: dict, url: str) -> dict:
    """The identity of a page: ids, address, provenance, title."""
    h1 = content.find("h1")
    doc: dict = {
        "_schema": SCHEMA_VERSION,
        "snapshot": str(meta["downloaded_at"])[:10],
        "id": page_id(url),
        "url": url,
        "provenance": {
            k: v
            for k, v in meta.items()
            if k in ("source", "downloaded_at", "sha256", "bytes", "snapshot", "snapshot_url")
            and v is not None
        },
        "title": words(h1) if h1 is not None else "",
    }
    if meta.get("live_note"):
        doc["provenance"]["live_note"] = meta["live_note"]
    if found := first(r"nbcompare_addSpecs\((\d+)\)", source):
        doc["spec_id"] = int(found.group(1))
    return doc


def place_rest(parts: list[Node], holder: Node, order: dict[int, int]) -> dict:
    """Everything no field took: the chrome is set aside, the paragraphs go to the description
    (above the specifications) and the comment (below the reviews), the rest is unplaced."""
    main_part = parts[0]
    for chrome in holder.find_all("aside", "introa_whole") + holder.find_all("div", "socialarea"):
        mark(chrome)
    for node in (main_part.find("h1"), main_part.find("div", "specs_whole")):
        if node is not None:
            mark(node)
    spec_heading = next(h for h in main_part.find_all("h2") if words(h) == "Specifications")
    comment_heading = [h for h in main_part.find_all("h2") if words(h) == "Comment"]
    comment_at = order[id(comment_heading[0])] if comment_heading else None
    rest = collect_blocks(holder, order, order[id(spec_heading)], comment_at)
    return {key: value for key, value in zip(REST_KEYS, rest) if value}


def parse_page(source: str, meta: dict, url: str) -> tuple[dict, list[str]]:
    """The document of a page and the problems found parsing it."""
    root = parse(source)
    order = order_of(root)
    parts = find_content(root)
    if not parts:
        raise ValueError("no content")
    block = parts[0].find("div", "specs_whole")
    if block is None or not any(words(h) == "Specifications" for h in parts[0].find_all("h2")):
        raise ValueError("no specifications block")
    # one synthetic node holds the parts, so the finders see all of them
    holder = Node("div", {})
    holder.children = list(parts)
    doc = page_header(parts[0], source, meta, url)
    header = parts[0].find("header", "tx-nbc2news-pi1")
    pros, cons = parse_pros_cons(holder)
    doc["specs"] = parse_specs(block)
    optional = {
        "intro": parse_intro(header) if header is not None else None,
        "images": parse_images(holder, url),
        "pros": pros,
        "cons": cons,
        "score": parse_score(holder),
        "structured_data": parse_structured(root),
        "reviews": parse_reviews(holder, order),
        "related": parse_related(holder),
    }
    doc.update({key: value for key, value in optional.items() if value})
    doc.update(place_rest(parts, holder, order))
    problems = check_specs(doc["specs"], source)
    problems += [
        f"text not in the document: {m['where']}: {m['text'][:60]!r}"
        for m in missing_text(parts, doc)
    ]
    return doc, problems


def read_page(page_file: Path) -> tuple[dict, list[str]]:
    """A saved page with its sidecar -> (document, problems)."""
    meta_file = page_file.with_suffix(".json")
    meta = read_meta(meta_file)
    if meta is None:
        raise ValueError(f"{meta_file.name}: no provenance")
    raw = page_file.read_bytes()
    problems = []
    if sha256(raw) != meta.get("sha256"):
        problems.append(f"{page_file.name} does not match its sha256 in {meta_file.name}")
    doc, found = parse_page(raw.decode("utf-8"), meta, meta["url"])
    if doc["id"] != meta.get("id"):
        problems.append(f"{page_file.name}: the address says {doc['id']}, the sidecar {meta['id']}")
    return doc, problems + found


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through the model, which must not change it.
    -> (the documents as the model dumps them; error messages)."""
    model = DOCUMENTS["pages"][1]
    valid, errors = [], []
    for doc in docs:
        try:
            dumped = model.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
        except ValidationError as error:
            errors.append(f"page {doc.get('id')}: {error}")
            continue
        if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
            errors.append(f"page {doc.get('id')}: changed by the model (types coerced?)")
        valid.append(dumped)
    return valid, errors


def report(docs: list[dict]) -> None:
    """Counts worth checking after a parse."""
    print(f"pages {len(docs)}")
    for key in (
        "intro",
        "images",
        "pros",
        "description",
        "score",
        "structured_data",
        "reviews",
        "comment",
        "related",
        "spec_id",
    ):
        found = sum(key in d for d in docs)
        print(f"  {key:16} {found:5} {100 * found / len(docs):5.1f}%")
    for key in ("cpu", "gpu", "ram", "storage", "display", "battery", "weight_kg", "dimensions"):
        found = sum(key in d["specs"] for d in docs)
        print(f"  specs.{key:12} {found:5} {100 * found / len(docs):5.1f}%")
    labels = Counter(r["label"] for d in docs for r in d["specs"]["elements"])
    print("  rows:", sum(labels.values()), ", ".join(f"{k} {v}" for k, v in labels.most_common(8)))
    unplaced = Counter(u["where"] for d in docs for u in d.get("unplaced", []))
    print(
        f"  unplaced text: {sum(unplaced.values())} in {sum('unplaced' in d for d in docs)} pages"
    )
    for where_, count in unplaced.most_common(10):
        print(f"    {where_}: {count}")
    others = sum(len(r.get("other", [])) for d in docs for r in d.get("reviews", []))
    print(f"  review lines not placed: {others}")


def main(argv: list[str] | None = None) -> int:
    """Parse, validate, write, report."""
    configure_logging()
    files = sorted(PAGES_DIR.glob("*.html"), key=lambda p: int(p.stem))
    if argv:
        files = [PAGES_DIR / f"{i}.html" for i in argv]
    if not files:
        sys.exit(f"{PAGES_DIR}: no pages saved: run `uv run python -m src.scraper pages FILE`")
    docs, problems = [], []
    for file in files:
        try:
            doc, found = read_page(file)
        except (ValueError, KeyError, StopIteration) as error:
            problems.append(f"{file.name}: not parsed: {error!r}")
            continue
        docs.append(doc)
        problems += [f"{file.name}: {p}" for p in found]
    unplaced = sum(len(d.get("unplaced", [])) for d in docs)
    if unplaced:
        problems.append(f"{unplaced} texts of the pages were not placed (see `unplaced`)")
    logger.info("parsed %d pages, %d problems", len(docs), len(problems))
    for problem in problems:
        print("problem:", problem)
    if not docs:
        print("no page could be parsed: nothing written")
        return 1
    docs, errors = validate(docs)
    print("\n".join([f"validation errors (Pydantic model): {len(errors)}", *errors[:20]]))
    if errors:
        print("nothing written")
        return 1
    if not argv:
        target = PARSED_DIR / "pages.jsonl"
        write_atomic(
            target, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in docs).encode()
        )
        print(f"written to {target.relative_to(DATA.parent)}")
    report(docs)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
