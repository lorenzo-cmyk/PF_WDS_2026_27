"""The parts of the browser module that need no browser."""

# pylint: disable=missing-function-docstring

import pytest

from src.scraper import browser
from src.scraper.errors import BrowserError, PageRejected


def test_an_explicit_path_wins_and_must_exist(tmp_path, monkeypatch):
    chrome = tmp_path / "chrome"
    chrome.write_text("")
    monkeypatch.setenv("CHROME_PATH", "/not/used")
    assert browser.find_chrome(str(chrome)) == str(chrome)
    with pytest.raises(BrowserError, match="not found at"):
        browser.find_chrome(str(tmp_path / "missing"))


def test_chrome_path_is_used_when_no_option_is_given(tmp_path, monkeypatch):
    chrome = tmp_path / "chrome"
    chrome.write_text("")
    monkeypatch.setenv("CHROME_PATH", str(chrome))
    assert browser.find_chrome() == str(chrome)


def test_the_usual_names_are_tried_in_order(monkeypatch):
    monkeypatch.delenv("CHROME_PATH", raising=False)
    monkeypatch.setattr(
        browser.shutil, "which", lambda name: "/usr/bin/chromium" if name == "chromium" else None
    )
    assert browser.find_chrome() == "/usr/bin/chromium"


def test_no_chrome_at_all_is_an_error_with_the_way_out(monkeypatch):
    monkeypatch.delenv("CHROME_PATH", raising=False)
    monkeypatch.setattr(browser.shutil, "which", lambda name: None)
    with pytest.raises(BrowserError, match="--chrome PATH"):
        browser.find_chrome()


def test_a_click_must_add_exactly_one_id():
    assert browser._the_new_id({1, 2, 9}, {1, 2}, "brand X") == 9  # pylint: disable=W0212
    for ids in ({1, 2}, {1, 2, 8, 9}, {2, 9}):  # none added, two added, a known id lost
        with pytest.raises(PageRejected, match="brand X"):
            browser._the_new_id(ids, {1, 2}, "brand X")  # pylint: disable=W0212
