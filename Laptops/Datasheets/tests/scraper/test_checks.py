"""What is the library index and what is a block page (checks.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check
import pytest

from src.scraper import checks
from src.scraper.checks import is_blocked, is_library_index, notebook_count

from .support import library_page, notebook_page


def test_the_library_index_is_recognised_by_its_title_and_its_count():
    assert is_library_index(library_page())
    assert not is_library_index(library_page(title="Reviews"))  # another page of the site
    assert not is_library_index("<title>Sorting by manufacturer - x</title> no count")
    assert not is_library_index("")


@pytest.mark.parametrize(
    "text, count",
    [
        ("17753 notebooks found", 17753),
        ("17,753 notebooks found", 17753),
        ("17.753 Notebooks found", 17753),
        ("1 notebooks found", 1),
        ("no count here", None),
        (". notebooks found", None),
    ],
)
def test_notebook_count_reads_the_number_the_library_announces(text, count):
    assert notebook_count(text) == count


@pytest.mark.parametrize(
    "html",
    [
        "<html><title>Just a moment...</title></html>",
        "<html>Too Many Requests</html>",
        "<h1>Attention Required! | Cloudflare</h1> cf-chl-bypass",
        "<html>Access denied | error 1020</html>",
    ],
)
def test_block_pages_are_recognised(html):
    assert is_blocked(html)


def test_a_normal_page_is_not_a_block():
    assert not is_blocked(library_page())
    assert not is_blocked("<html>some page</html>")


def test_a_big_page_that_mentions_a_block_phrase_is_not_a_block():
    """A real page is megabytes: it may say 'access denied' in a review without being a block."""
    assert not is_blocked("<html>" + "x" * 30000 + " access denied </html>")
    assert not is_blocked(library_page() + " just a moment")  # the library index never is


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://www.notebookcheck.net/Acemagic-AX15.815767.0.html", 815767),
        ("https://www.notebookcheck.net/Acemagic-AX15.815767.0.html?x=1", 815767),
        ("https://www.notebookcheck.net/Sorting-by-manufacturer.html", None),
        ("", None),
    ],
)
def test_the_id_of_a_page_address(url, expected):
    assert checks.page_id(url) == expected


def test_a_notebook_page_says_which_address_it_has():
    page = notebook_page(815767)
    assert checks.is_notebook_page(page) and checks.canonical_id(page) == 815767
    assert not checks.is_notebook_page("<html><h1>Hi</h1></html>")  # no address
    assert not checks.is_notebook_page(page.replace("<h1>", "<p>"))  # no heading
    assert checks.canonical_id("<html></html>") is None
