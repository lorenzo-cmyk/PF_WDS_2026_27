"""
Pydantic model of the document written by pages.py (pages.jsonl in data/parsed/): one notebook's
page. The JSON Schema in schema/ is generated from it.

Same rules as base_models.py: optional fields are omitted, never null. Every value the page gives
is kept as written in a `text` field next to the typed fields read from it, so nothing depends on
a pattern being right.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from .base_models import Model, PosInt, PosNumber, Sha256, SnapshotDate, Text, Timestamp

PAGE_URL = r"^https://www\.notebookcheck\.net/[^/\s]+\.[0-9]+\.0\.html$"
Percent = Annotated[int | float, Field(ge=0, le=100)]
NonNeg = Annotated[int | float, Field(ge=0)]
Lines = Annotated[list[Text], Field(min_length=1)]
# the page's own time stamp, with its UTC offset ('2026-03-06T05:39:25+01:00')
LocalTimestamp = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")
]


class Link(Model):
    """A link as written: the address is kept as the page has it (often relative)."""

    text: str = Field(description="the link text; empty for an image or an empty anchor")
    url: Text = Field(description="the href as written")


class Provenance(Model):
    """The sidecar of the saved page (data/pages/<id>.json)."""

    source: Literal["live", "wayback"]
    downloaded_at: Timestamp
    sha256: Sha256
    bytes: PosInt
    snapshot: Text | None = Field(None, description="the Wayback capture, when it came from there")
    snapshot_url: Text | None = None
    live_note: Text | None = Field(None, description="why the site was not used")


class Author(Model):
    """The byline of the page's intro."""

    name: Text
    url: Text | None = None


class Translation(Model):
    """The same page in another language edition of the site."""

    language: Text = Field(description="the hreflang")
    url: Text


class Intro(Model):
    """The header of a page with an intro block (the newer pages)."""

    text: Text | None = Field(None, description="the intro text under the title")
    author: Author | None = None
    published: LocalTimestamp | None = Field(
        None, description="the <time datetime> (UTC offset kept)"
    )
    translations: Annotated[list[Translation], Field(min_length=1)] | None = None


class Image(Model):
    """A picture of the page: the teaser, the photo beside the specifications, a gallery photo."""

    kind: Literal["teaser", "photo", "gallery"] = Field(
        description="teaser: the intro block's; photo: beside the specifications; gallery: the "
        "photo strip"
    )
    url: Text = Field(description="what the picture links to (absolute), else its src")
    thumbnail: Text | None = Field(None, description="the img src (absolute), when it differs")
    srcset: Annotated[list[Text], Field(min_length=1)] | None = Field(
        None, description="the picture's source URLs (absolute), 1x then 2x"
    )
    full_resolution: Text | None = Field(None, description="the 'full resolution' link (absolute)")
    alt: Text | None = None
    caption: Text | None = Field(None, description="the figcaption or the link's data-caption")
    credit: Text | None = Field(None, description="the 'ⓘ source' label on the picture")


class Block(Model):
    """A heading or paragraph of the page's own text."""

    tag: Literal["h2", "h3", "p"]
    text: Text
    links: Annotated[list[Link], Field(min_length=1)] | None = None


class Indicator(Model):
    """The little bar the page draws next to a memory or storage size."""

    fill_percent: Percent | None = Field(None, description="how much of the bar is coloured")
    color: Text | None = None


class SpecElement(Model):
    """One label/value pair of the specifications block, exactly as written."""

    label: Text
    text: str = Field(
        description="the value as text: spaces collapsed, <br> as a newline, the indicator bar "
        "dropped; empty when the value is only a link (Amazon)"
    )
    links: Annotated[list[Link], Field(min_length=1)] | None = None
    indicators: Annotated[list[Indicator], Field(min_length=1)] | None = None


class Series(Model):
    """The series link of the specifications header."""

    name: Text
    id: PosInt | None = None
    url: Text


class Cpu(Model):
    """The Processor element, read."""

    name: Text | None = Field(None, description="the linked name")
    id: PosInt | None = Field(None, description="the number in the CPU page's address")
    url: Text | None = None
    cores: PosInt | None = None
    threads: PosInt | None = None
    max_ghz: PosNumber | None = Field(None, description="the highest clock the text gives")
    pl1_w: PosNumber | None = None
    pl2_w: PosNumber | None = None


class Gpu(Model):
    """The Graphics adapter element, read."""

    name: Text | None = Field(None, description="the linked name, else the text before a comma")
    id: PosInt | None = None
    url: Text | None = None
    vram_gb: PosNumber | None = None
    core_mhz: PosNumber | None = None
    memory_mhz: PosNumber | None = None
    tdp_w: PosNumber | None = None


class Ram(Model):
    """The Memory element, read."""

    size_gb: PosNumber | None = None
    type: Text | None = Field(None, description="'DDR5', 'LPDDR5x'")
    speed_mts: PosInt | None = Field(None, description="'DDR5-5200' or '5200 MT/s'")
    soldered: bool | None = Field(None, description="true for onboard/soldered memory")


class Drive(Model):
    """One line of the Storage element."""

    text: Text
    size_gb: PosNumber | None = None
    free_gb: NonNeg | None = None


class Display(Model):
    """The Display element, read."""

    diagonal_inches: PosNumber | None = None
    aspect_ratio: Text | None = None
    width_px: PosInt | None = None
    height_px: PosInt | None = None
    ppi: PosInt | None = None
    panel: Text | None = Field(None, description="IPS, OLED, TN, VA ...")
    glossy: bool | None = None
    refresh_hz: PosNumber | None = None


class Battery(Model):
    """The Battery element, read."""

    wh: PosNumber | None = None
    chemistry: Text | None = None
    cells: PosInt | None = None


class Dimensions(Model):
    """The Size element, read (millimetres)."""

    height_mm: PosNumber
    width_mm: PosNumber
    depth_mm: PosNumber


class Price(Model):
    """The Price element, read."""

    amount: NonNeg
    currency: Text = Field(description="as written: 'Euro', 'EUR', 'USD' ...")


class Specs(Model):
    """The specifications block: header, every label/value pair as written, and the typed reading
    of the common ones (each present only when the text could be read)."""

    header: Text = Field(description="the header line (device name, series in parentheses)")
    series: Series | None = None
    elements: Annotated[list[SpecElement], Field(min_length=1)]
    cpu: Cpu | None = None
    gpu: Gpu | None = None
    ram: Ram | None = None
    storage: Annotated[list[Drive], Field(min_length=1)] | None = None
    display: Display | None = None
    battery: Battery | None = None
    weight_kg: PosNumber | None = None
    power_supply_g: PosNumber | None = None
    dimensions: Dimensions | None = None
    os: Text | None = None
    price: Price | None = None
    amazon_price: Text | None = Field(None, description="the Amazon element's text, '$1,299.00'")
    amazon_url: Text | None = None
    released: SnapshotDate | None = None
    bluetooth: Text | None = Field(None, description="the version after 'Bluetooth', '5.3'")


class Score(Model):
    """The average score of the page ('Average Score: 88.18% - very good')."""

    average_percent: Percent
    name: Text | None = Field(
        None, description="the device name in the score box, when it differs from the title"
    )
    label: Text | None = Field(None, description="'very good'")
    votes: Annotated[int, Field(ge=0)] | None = Field(None, description="'Average of 31 scores'")
    reviews: Annotated[int, Field(ge=0)] | None = Field(None, description="'from 54 reviews'")
    ratings: dict[str, NonNeg] | None = Field(
        None, description="the line under it: price, performance, features, display, mobility..."
    )
    ratings_text: Text | None = Field(None, description="that line as written")


class ImageInfo(Model):
    """An image the schema.org blocks name."""

    url: Text
    width: PosInt | None = None
    height: PosInt | None = None


class StructuredData(Model):
    """The schema.org blocks of the page (<script type=application/ld+json>: Article, Product)."""

    name: Text | None = None
    headline: Text | None = None
    brand: Text | None = None
    description: Text | None = Field(None, description="the page's summary sentence")
    language: Text | None = Field(None, description="inLanguage")
    published: LocalTimestamp | None = Field(None, description="datePublished")
    modified: LocalTimestamp | None = Field(None, description="dateModified")
    author: Author | None = None
    author_same_as: Annotated[list[Text], Field(min_length=1)] | None = None
    thumbnail_url: Text | None = None
    images: Annotated[list[ImageInfo], Field(min_length=1)] | None = None
    rating_value: NonNeg | None = None
    rating_count: NonNeg | None = None
    best_rating: NonNeg | None = None
    worst_rating: NonNeg | None = None
    reviewed: NonNeg | None = Field(None, description="itemReviewed as the page gives it")
    blocks: Annotated[list[Any], Field(min_length=1)] | None = Field(
        None,
        description="every <script type=application/ld+json> block of the page, parsed and "
        "otherwise unchanged and in order (the fields above are read from the first block that "
        "has each); a block that is not valid JSON is not here but is reported as a problem",
    )


class Review(Model):
    """A review listed on the page: Notebookcheck's own, or another site's."""

    section: Literal["own", "external", "foreign"] = Field(
        description="own: Notebookcheck's; external: other sites; foreign: listed under 'Foreign "
        "Reviews'"
    )
    title: Text | None = None
    url: Text | None = Field(None, description="the review's address, when the page links it")
    source: Text | None = Field(None, description="the site ('PC Mag'); 'Notebookcheck' for own")
    rating_percent: Percent | None = None
    language_icon: PosInt | None = Field(None, description="the lang_s_<n>.gif of the flag")
    language: Text | None = Field(None, description="the flag's alt, when it has one")
    translate_url: Text | None = Field(None, description="the Google Translate link")
    translate_from: Text | None = Field(None, description="'DA' of 'DA→EN'")
    kind: Text | None = Field(None, description="'Single Review', 'Comparison', 'User Review'")
    availability: Text | None = Field(None, description="'online available'")
    length: Text | None = Field(None, description="'Short', 'Very Long' ...")
    date: SnapshotDate | None = None
    text: Text | None = Field(None, description="the excerpt")
    verdict: Text | None = Field(None, description="the 'Positive: ... Negative: ...' summary")
    source_detail: Text | None = Field(
        None, description="the italic note next to the source: a '4/5' score, a video id"
    )
    archive_url: Text | None = Field(None, description="the 'Archive.org version' link")
    ratings: dict[str, NonNeg] | None = Field(
        None, description="'Rating: Total score: 80% price: 70% ...'"
    )
    video: Text | None = Field(None, description="the embedded video's address")
    other: Lines | None = Field(None, description="lines that were not placed in a field")


class ArticleLink(Model):
    """A linked article under 'More articles related to this device'."""

    type: str = Field(description="'News', 'Review' ...; empty when the page gives none")
    title: Text = Field(description="the link text; the line's text when it has no link")
    url: Text | None = Field(None, description="absent when the line has no link")


class RelatedArticle(Model):
    """A line of 'Related Articles'."""

    title: Text = Field(description="the link text; the line's text when it has no link")
    url: Text | None = Field(None, description="absent when the line has no link")
    page_type: Text | None = Field(None, description="'Magazine @'")
    date: SnapshotDate | None = None
    language: Text | None = None


class SimilarDevice(Model):
    """A device the page suggests ('Devices with the same GPU')."""

    group: Text | None = Field(
        None, description="the sentence above the list, as written; absent when there is none"
    )
    name: Text = Field(description="the link text; the entry's text when it has no link")
    url: Text | None = Field(None, description="absent when the entry has no link")
    id: PosInt | None = None
    specs: Text | None = Field(None, description="the grey line under the name")


class Related(Model):
    """What the page links to."""

    device_name: Text | None = Field(None, description="the device named on that block")
    series_name: Text | None = Field(None, description="the series, as written in parentheses")
    series: Link | None = Field(None, description="the series link, when it has one")
    articles: Annotated[list[ArticleLink], Field(min_length=1)] | None = None
    articles_more: bool | None = Field(None, description="true when the list ends with '...'")
    related_articles: Annotated[list[RelatedArticle], Field(min_length=1)] | None = None
    similar_devices: Annotated[list[SimilarDevice], Field(min_length=1)] | None = None


class Unplaced(Model):
    """Text of the page that no field took (the parser reports these)."""

    where: Text = Field(description="the element it sits in, e.g. 'div.foo > p'")
    text: Text


class Page(Model):
    """One notebook's page of Notebookcheck."""

    model_config = ConfigDict(extra="forbid", title="notebookcheck.page/1")

    schema_: Literal["notebookcheck.page/1"] = Field(alias="_schema")
    snapshot: SnapshotDate = Field(description="the day the page was downloaded")
    id: PosInt = Field(description="the number in the page's address (Name.<id>.0.html)")
    url: Annotated[str, Field(pattern=PAGE_URL)]
    provenance: Provenance
    title: Text = Field(description="the h1")
    spec_id: PosInt | None = Field(
        None, description="the number the page's comparison button uses (nbcompare_addSpecs)"
    )
    intro: Intro | None = None
    images: Annotated[list[Image], Field(min_length=1)] | None = None
    pros: Lines | None = None
    cons: Lines | None = None
    description: Annotated[list[Block], Field(min_length=1)] | None = Field(
        None, description="the page's own text above the specifications (not the comment)"
    )
    specs: Specs
    score: Score | None = None
    structured_data: StructuredData | None = None
    reviews: Annotated[list[Review], Field(min_length=1)] | None = None
    comment: Annotated[list[Block], Field(min_length=1)] | None = Field(
        None, description="the 'Comment' section under the reviews, as written"
    )
    related: Related | None = None
    unplaced: Annotated[list[Unplaced], Field(min_length=1)] | None = Field(
        None, description="text no field took; absent when the page was read completely"
    )


DOCUMENTS: dict[str, tuple[str, type[Model]]] = {"pages": ("pages", Page)}
