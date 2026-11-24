"""What counts as a spec page, a listing, a picture, and a slug that is safe on disk."""

import pytest

from src.scraper import checks

from .support import PIC_URL, listing_page, spec_page


def test_spec_page_needs_both_markers():
    """A spec page has the spec list and the phone-name title; either alone is not enough."""
    assert checks.is_phone_page(spec_page())
    assert not checks.is_phone_page('<div id="specs-list"></div>')
    assert not checks.is_phone_page('<h1 class="specs-phone-name-title">X</h1>')


@pytest.mark.parametrize("marker", ["Too Many Requests", "tollbit gateway"])
def test_small_gateway_page_is_a_block(marker):
    """A tiny page that says 'too many requests' or names the bot gateway is a block."""
    assert checks.is_blocked(f"<html>{marker}</html>")


def test_block_markers_in_a_real_page_do_not_block():
    """Big pages and spec pages are never blocks, even if they mention the words."""
    assert not checks.is_blocked("<p>too many requests</p>" + "x" * 15000)
    assert not checks.is_blocked(spec_page(status="Too many requests"))
    assert not checks.is_blocked("<html>an ordinary small page</html>")


def test_listing_page_is_a_brand_page_or_the_brand_index():
    """Listings are brand pages (even empty ones) and makers.php3; nothing else."""
    assert checks.is_listing_page(listing_page())
    assert checks.is_listing_page("<span>12 devices</span>")
    assert not checks.is_listing_page("<html>hello</html>")


def test_listing_check_rejects_spec_and_block_pages():
    """A spec page or a block page that happens to carry listing markers is not a listing."""
    assert not checks.is_listing_page(spec_page() + 'class="makers"')
    assert not checks.is_listing_page('Too many requests <div class="makers">')


@pytest.mark.parametrize(
    "blob",
    [
        b"\xff\xd8\xff\xe0jpeg",
        b"\x89PNG\r\n\x1a\nrest",
        b"GIF89a...",
        b"RIFF\x00\x00\x00\x00WEBPVP8 ",
    ],
)
def test_image_magic_bytes(blob):
    """JPEG, PNG, GIF and WebP are recognised by their first bytes."""
    assert checks.is_image(blob)


@pytest.mark.parametrize("blob", [b"", b"<html>", b"RIFF\x00\x00\x00\x00WAVEfmt ", b"\x89PNG"])
def test_non_images_are_rejected(blob):
    """HTML, empty bodies, other RIFF files and truncated signatures are not images."""
    assert not checks.is_image(blob)


def test_picture_url_of_a_spec_page():
    """The main picture is the img inside specs-photo-main."""
    assert checks.picture_url(spec_page()) == PIC_URL


def test_picture_url_unescapes_and_completes_protocol_relative_urls():
    """HTML entities are decoded and //host/... gets https:."""
    html = '<div class="specs-photo-main"><a><img alt="" src=//cdn.test/a.jpg?x=1&amp;y=2></a>'
    assert checks.picture_url(html) == "https://cdn.test/a.jpg?x=1&y=2"


def test_picture_url_is_none_without_a_main_picture():
    """A page with no specs-photo-main block has no picture."""
    assert checks.picture_url(spec_page(picture=None)) is None


@pytest.mark.parametrize(
    "slug",
    ["realme_c01-15025", "samsung_ch@t_333-5634", "vivo_y51_(2020,_december)-10621", "a-1"],
)
def test_valid_slugs(slug):
    """Slugs gsmarena really uses, with odd characters, are accepted."""
    assert checks.valid_slug(slug)


@pytest.mark.parametrize(
    "slug",
    ["", "no_id", "a/b-1", "a\\b-1", "a b-1", 'a"b-1', "a'b-1", "a..b-1", ".hidden-1", "a?b-1"],
)
def test_unsafe_slugs(slug):
    """Path separators, quotes, spaces, '..', leading dots and a missing id are refused."""
    assert not checks.valid_slug(slug)


def test_file_names_are_flat_and_visible():
    """A picture name may not contain a separator or NUL, nor start with a dot."""
    assert checks.valid_file_name("acme-one.jpg")
    for bad in ("", "a/b.jpg", "a\\b.jpg", "a\x00.jpg", ".htaccess"):
        assert not checks.valid_file_name(bad)


def test_brand_names_compare_by_letters_and_digits():
    """The slug and the display name of a brand normalise to the same string."""
    assert (
        checks.norm_brand("sony_ericsson") == checks.norm_brand("Sony Ericsson") == "sonyericsson"
    )
    assert checks.norm_brand("HTC-One!") == "htcone"


@pytest.mark.parametrize(
    "item",
    [
        "realme_c01-15025",
        "https://www.gsmarena.com/realme_c01-15025.php",
        "https://www.gsmarena.com/realme_c01-15025.php?x=1#top",
        "  realme_c01-15025.php  ",
        "https://www.gsmarena.com/realme_c01-15025.php/",
    ],
)
def test_to_slug_accepts_slugs_urls_and_file_names(item):
    """A slug, a spec page URL (with query, fragment, trailing slash) or file name works."""
    assert checks.to_slug(item) == "realme_c01-15025"


@pytest.mark.parametrize("item", ["", "https://www.gsmarena.com/makers.php3", "../../etc/passwd"])
def test_to_slug_rejects_what_is_not_a_phone_page(item):
    """Brand pages and path tricks are not phone pages."""
    with pytest.raises(ValueError):
        checks.to_slug(item)


def test_picture_url_stops_at_the_end_of_the_photo_block():
    """An empty photo block: an image further down the page is not the phone's picture."""
    html = (
        '<div class="specs-photo-main"><a href="#">More pictures</a></div>'
        '<div id="specs-list"></div><img src="https://cdn.test/ad.jpg">'
    )
    assert checks.picture_url(html) is None
