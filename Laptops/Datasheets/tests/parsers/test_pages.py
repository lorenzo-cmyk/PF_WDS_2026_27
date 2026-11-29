"""The notebook pages parsed into documents (pages.py, pages_models.py, htmltree.py).

The fixtures in tests/parsers/pages/ are real pages cut down (scripts, styles, menus and most of
the reviews dropped, the markup of what is left untouched): the newer layout with an intro block
(1244083, Apple), the older one with a photo beside the specifications (1041907, Dell; 603237,
Asus; 715914, MSI) and a page with foreign reviews and a verdict (1042077, MSI).
"""

# pylint: disable=missing-function-docstring,redefined-outer-name  # test names say what they check

import copy
import json
import shutil
from pathlib import Path

import pytest

from src.parsers import htmltree, pages, pages_reviews, pages_specs
from src.parsers.pages_models import Page

NB = "https://www.notebookcheck.net/"
FIXTURES = Path(__file__).parent / "pages"
META = {
    "source": "live",
    "downloaded_at": "2026-11-29T12:00:00Z",
    "sha256": "0" * 64,
    "bytes": 1,
}


def url(page_id: int) -> str:
    return f"https://www.notebookcheck.net/Name.{page_id}.0.html"


def doc_of(page_id: int):
    source = (FIXTURES / f"{page_id}.html").read_text(encoding="utf-8")
    doc, problems = pages.parse_page(source, META, url(page_id))
    return doc, problems, source


@pytest.fixture(scope="module")
def apple():
    return doc_of(1244083)


@pytest.fixture(scope="module")
def dell():
    return doc_of(1041907)


def row(doc, label):
    return next(r for r in doc["specs"]["elements"] if r["label"] == label)


# ---- the fixtures, whole -----------------------------------------------------------------------


@pytest.mark.parametrize("page_id", [1244083, 1041907, 603237, 1042077, 715914])
def test_every_fixture_is_read_completely_and_valid(page_id):
    doc, problems, _ = doc_of(page_id)
    assert not problems
    assert "unplaced" not in doc
    dumped = Page.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
    assert json.dumps(dumped, sort_keys=True) == json.dumps(doc, sort_keys=True)


# ---- the newer layout --------------------------------------------------------------------------


def test_the_header_of_a_page_with_an_intro(apple):
    doc = apple[0]
    assert doc["_schema"] == "notebookcheck.page/1"
    assert doc["snapshot"] == "2026-11-29"
    assert doc["id"] == 1244083
    assert doc["title"] == "Apple MacBook Air 13 M5"
    assert doc["spec_id"] == 359903
    intro = doc["intro"]
    assert intro["text"].startswith("The Apple MacBook Air 13 M5 is reviewed")
    assert intro["author"]["name"] == "DeepL / Ninh Duy"
    assert intro["published"] == "2026-03-06T05:39:25+01:00"
    assert intro["translations"][0] == {
        "language": "de",
        "url": "https://www.notebookcheck.com/Apple-MacBook-Air-13-M5.1244082.0.html",
    }
    assert len(intro["translations"]) == 12  # the two shown and the ten behind the dots
    assert doc["pros"][0] == "Excellent M5 performance"
    assert doc["cons"][-1] == "Weak upgrade incentive"
    assert doc["description"][0]["tag"] == "p"


def test_the_teaser_image(apple):
    image = apple[0]["images"][0]
    assert image["kind"] == "teaser"
    assert image["url"].endswith("mba_13_m4_case_05-JPG-q82-w2560-h.webp")
    assert image["url"].startswith("https://www.notebookcheck.net/fileadmin/")
    assert image["full_resolution"].endswith(
        "Notebooks/Apple/MacBook_Air_13_M4_Entry/mba_13_m4_case_05.JPG"
    )
    assert len(image["srcset"]) == 2
    assert image["caption"] == image["alt"] == "Apple MacBook Air 13 M5"


def test_the_specifications_are_kept_as_written_with_a_typed_reading(apple):
    doc = apple[0]
    specs = doc["specs"]
    assert specs["header"] == "Apple MacBook Air 13 M5"
    assert "series" not in specs  # this header does not link its series
    assert [r["label"] for r in specs["elements"]][:3] == [
        "Processor",
        "Graphics adapter",
        "Memory",
    ]
    memory = row(doc, "Memory")
    assert memory["text"] == "16 GB, LPDDR5x-9600, onboard"  # the bar is not text
    assert memory["indicators"] == [{"fill_percent": 100, "color": "#00ff00"}]
    assert row(doc, "Camera")["text"] == "Webcam: 12 MP Center Stage\nPrimary Camera: 12 MPix"
    assert specs["cpu"] == {
        "name": "Apple M5 10-Core",
        "url": NB + "Apple-M5-10-Cores-Processor-Benchmarks-and-Specs.1139129.0.html",
        "id": 1139129,
        "cores": 10,
        "threads": 10,
        "max_ghz": 4.6,
        "pl1_w": 9,
        "pl2_w": 24,
    }
    assert specs["gpu"]["name"] == "Apple M5 8-Core GPU"
    assert specs["gpu"]["tdp_w"] == 16.5
    assert specs["ram"] == {"size_gb": 16, "type": "LPDDR5x", "speed_mts": 9600, "soldered": True}
    assert specs["storage"] == [
        {"text": "Apple SSD AP0512Z, 512 GB, 440 GB free", "size_gb": 512, "free_gb": 440}
    ]
    assert specs["display"] == {
        "diagonal_inches": 13.6,
        "aspect_ratio": "16:10",
        "width_px": 2560,
        "height_px": 1664,
        "ppi": 225,
        "panel": "IPS",
        "glossy": True,
        "refresh_hz": 60,
    }
    assert specs["battery"] == {"wh": 53.8, "chemistry": "Lithium-Polymer"}
    assert specs["weight_kg"] == 1.23
    assert specs["power_supply_g"] == 167
    assert specs["dimensions"] == {"height_mm": 11.3, "width_mm": 304.1, "depth_mm": 215}
    assert specs["os"] == "Apple macOS 26 Tahoe"
    assert specs["price"] == {"amount": 1199, "currency": "Euro"}
    assert specs["bluetooth"] == "6"
    assert row(doc, "Links")["links"] == [{"text": "Apple homepage", "url": "http://www.apple.com"}]


def test_the_score_and_the_structured_data(apple):
    doc = apple[0]
    assert doc["score"]["average_percent"] == 88.18
    assert doc["score"]["label"] == "very good"
    assert (doc["score"]["votes"], doc["score"]["reviews"]) == (31, 54)
    assert doc["score"]["ratings"]["ergonomy"] == 95
    assert doc["score"]["ratings_text"].startswith("price: 88%, performance: 87%")
    data = doc["structured_data"]
    assert data["published"] == "2026-03-06T05:39:25+01:00"
    assert data["modified"] == "2026-05-25T17:56:44+02:00"
    assert data["brand"] == "Apple"
    assert data["rating_value"] == 88.2
    assert data["images"][0] == {
        "url": NB + "fileadmin/Notebooks/Apple/MacBook_Air_13_M4_Entry/mba_13_m4_case_05.JPG",
        "width": 4032,
        "height": 3024,
    }


def test_the_reviews_own_external_and_foreign(apple):
    reviews = apple[0]["reviews"]
    own = reviews[0]
    assert own["section"] == "own"
    assert own["rating_percent"] == 91.6
    assert own["source"] == "Notebookcheck"
    assert own["url"].endswith("Entry-Review.1242707.0.html")
    assert own["text"].endswith("Update: Additional battery life test")
    external = reviews[1]
    assert external["section"] == "external"
    assert external["source"] == "PC Mag"
    assert external["language"] == "English"
    assert external["kind"] == "Comparison"
    assert external["date"] == "2026-07-03"  # month first on the page
    assert external["ratings"] == {"total": 80}
    video = next(r for r in reviews if "video" in r)
    assert video["video"].startswith("https://www.youtube-nocookie.com/embed/")
    foreign = [r for r in reviews if r["section"] == "foreign"]
    assert foreign[0]["translate_from"] == "DE"
    assert foreign[0]["language_icon"] == 1


def test_related_articles_and_comment(apple):
    doc = apple[0]
    related = doc["related"]
    assert related["device_name"] == "Apple MacBook Air 13 M5"
    assert related["series_name"] == "MacBook Air 13 M5 Series"
    assert "series" not in related  # no link
    assert related["articles"][-1]["type"] == "Review"
    assert related["similar_devices"][0]["group"] == "Devices with Same Screen Size and/or Weight"
    assert related["similar_devices"][0]["id"] == 1250877
    assert doc["comment"][0]["text"].startswith("Apple M5 8-Core GPU: An integrated graphics card")
    assert doc["comment"][2]["links"][0]["url"] == "Comparison-of-Laptop-Graphics-Cards.130.0.html"


# ---- the older layout --------------------------------------------------------------------------


def test_an_older_page_has_a_photo_a_series_and_an_amazon_row(dell):
    doc = dell[0]
    assert doc["title"] == "Dell 14 Plus"
    assert "intro" not in doc
    assert doc["images"][0]["kind"] == "photo"
    assert doc["images"][0]["url"] == "https://www.notebookcheck.net/uploads/tx_nbc2/dell14plus.png"
    assert doc["images"][0]["thumbnail"].startswith("https://www.notebookcheck.net/typo3temp/")
    assert doc["specs"]["series"] == {
        "name": "14 Series",
        "id": 1068580,
        "url": "Dell-14-Series.1068580.0.html",
    }
    assert doc["specs"]["header"] == "Dell 14 Plus (14 Series)"
    amazon = row(doc, "Amazon")
    assert amazon["links"][0]["text"] == amazon["text"] or amazon["text"] == ""
    assert doc["related"]["series"]["url"].startswith(
        "https://www.notebookcheck.net/Dell-14-Series"
    )


def test_rows_that_only_some_pages_have():
    doc = doc_of(715914)[0]
    labels = [r["label"] for r in doc["specs"]["elements"]]
    assert "Mainboard" in labels and "Soundcard" in labels
    assert row(doc, "Mainboard")["text"] == "Intel Alder Lake-P PCH"
    assert doc["specs"]["price"] == {"amount": 3100, "currency": "EUR"}
    assert doc["specs"]["storage"][0]["size_gb"] == 2048
    assert doc["specs"]["gpu"]["vram_gb"] == 8
    assert doc["specs"]["gpu"]["core_mhz"] == 1980


def test_a_page_with_foreign_reviews():
    doc = doc_of(1042077)[0]
    assert [r["section"] for r in doc["reviews"]].count("foreign") == 2


# ---- what is checked ---------------------------------------------------------------------------


def test_a_specification_that_does_not_rebuild_is_a_problem(apple):
    doc, _, source = apple
    for change, message in (
        (lambda d: d["specs"]["elements"][0].update(text="tampered"), "do not rebuild"),
        (lambda d: d["specs"]["elements"][0].pop("links"), "links in the spec"),
        (lambda d: d["specs"]["elements"][2].pop("indicators"), "indicator bars"),
    ):
        broken = copy.deepcopy(doc["specs"])
        change({"specs": broken})
        assert any(message in p for p in pages_specs.check_specs(broken, source))


def test_text_the_document_lacks_is_found(apple):
    doc, _, source = apple
    parts = pages.find_content(htmltree.parse(source))
    assert not pages.missing_text(parts, doc)
    broken = copy.deepcopy(doc)
    broken["reviews"][1].pop("text")
    broken["comment"].pop(0)
    lost = pages.missing_text(parts, broken)
    assert any(item["text"].startswith("The now-$1,299 M5 MacBook Air") for item in lost)
    assert any("An integrated graphics card" in item["text"] for item in lost)


def test_text_no_field_took_is_listed_as_unplaced():
    source = (
        '<html><body><div id="content"><h1>X</h1><h2>Specifications</h2>'
        '<div class="specs_whole "><div class="specs_header">X</div></div>'
        "<table><tr><td>stray words</td></tr></table></div></body></html>"
    )
    doc, _ = pages.parse_page(source, META, url(5))
    assert doc["unplaced"] == [{"where": "td < tr < table", "text": "stray words"}]


def test_a_page_without_content_or_specifications_is_refused():
    with pytest.raises(ValueError, match="no content"):
        pages.parse_page("<html></html>", META, url(5))
    with pytest.raises(ValueError, match="no specifications"):
        pages.parse_page('<div id="content"><h1>X</h1></div>', META, url(5))


# ---- the typed reading, on odd values ----------------------------------------------------------


def test_typed_specs_on_odd_values():
    rows = [
        {"label": "Weight", "text": "990 g ( = 34.92 oz / 2.18 pounds)"},
        {"label": "Storage", "text": "Samsung 2TB\n512GB SSD, 100 GB free"},
        {"label": "Price", "text": "0 2100"},
        {"label": "Released", "text": "01/06/2026"},
        {"label": "Released", "text": "13/45/2026"},
        {"label": "Amazon", "text": "$1,299.00", "links": [{"text": "$1,299.00", "url": "u"}]},
        {"label": "Processor", "text": "Intel Core i3, 2c/4t"},
        {
            "label": "Graphics adapter",
            "text": "NVIDIA RTX - 8 GB VRAM, Core: 1980 MHz, RAM: 2000 MHz",
        },
        {"label": "Memory", "text": "8 GB, DDR4-3200, Soldered"},
        {"label": "Display", "text": "13 inch, TN LED"},
    ]
    typed = pages_specs.typed_specs(rows)
    assert typed["weight_kg"] == 0.99
    assert typed["storage"][0] == {"text": "Samsung 2TB", "size_gb": 2000}
    assert typed["storage"][1] == {"text": "512GB SSD, 100 GB free", "size_gb": 512, "free_gb": 100}
    assert "price" not in typed  # not an amount and a currency
    assert typed["released"] == "2026-01-06"
    assert typed["amazon_price"] == "$1,299.00" and typed["amazon_url"] == "u"
    assert typed["cpu"] == {"name": "Intel Core i3", "cores": 2, "threads": 4}
    assert typed["gpu"] == {
        "name": "NVIDIA RTX",
        "vram_gb": 8,
        "core_mhz": 1980,
        "memory_mhz": 2000,
    }
    assert typed["ram"] == {"size_gb": 8, "type": "DDR4", "speed_mts": 3200, "soldered": True}
    assert typed["display"] == {"diagonal_inches": 13, "panel": "TN LED"}
    assert pages_specs.typed_specs([{"label": "Price", "text": "1,299.50 USD"}])["price"] == {
        "amount": 1299.5,
        "currency": "USD",
    }
    assert not pages_specs.typed_specs([{"label": "Size", "text": "unknown"}])
    assert pages.iso_date("13/45/2026") is None


def test_a_row_without_a_value_wrapper_is_kept():
    source = (
        '<div class="specs_whole "><div class="specs_header">X</div>'
        '<div class="specs_element"><div class="specs">Released</div>01/06/2026</div></div>'
    )
    block = htmltree.parse(source).find("div", "specs_whole")
    assert pages_specs.parse_specs(block)["elements"] == [
        {"label": "Released", "text": "01/06/2026"}
    ]


REVIEW = (
    '<div class="ersingle_erelement"> <b>T</b><br>Source: <a href="https://x/y" rel="nofollow">'
    'Site</a> - <i>abc</i> <img src="lang_s_5.gif" alt=""> <a href="">&rarr;EN</a> '
    '<a href="https://web.archive.org/web/1/https://x/y">Archive.org version</a><br>'
    "Text one.<br> Single Review, , Short, Date: 02/03/2024<br>"
    "<i>Positive: a; b.\nNegative: c.</i><br>"
    "an unknown line | <b>?</b></div>"
)


def test_review_lines_are_placed_or_kept():
    review = pages_reviews.parse_review(htmltree.parse(REVIEW).find("div"), "external")
    assert review == {
        "section": "external",
        "title": "T",
        "source": "Site",
        "url": "https://x/y",
        "source_detail": "abc",
        "language_icon": 5,
        "archive_url": "https://web.archive.org/web/1/https://x/y",
        "kind": "Single Review",
        "length": "Short",
        "date": "2024-02-03",
        "verdict": "Positive: a; b.\nNegative: c.",
        "text": "Text one.\nan unknown line | ?",
    }


def test_the_second_review_shape_leftovers_go_to_other():
    odd = (
        '<div class="ersingle_erelement_own"> stray <a href="u">T</a> | <b>Notebookcheck</b>'
        "<span>x</span><br></div>"
    )
    review = pages_reviews.parse_review(htmltree.parse(odd).find("div"), "own")
    assert review["title"] == "T" and review["source"] == "Notebookcheck"
    assert review["other"] == ["stray", "x"]


# ---- the HTML tree -----------------------------------------------------------------------------


def test_the_tree_copes_with_untidy_markup():
    root = htmltree.parse(
        "<div id=a><p>one<br>two<p>three</p></p></b></div><script>x < y</script><img src=i>"
    )
    div = root.find("div")
    assert [t.text for t in div.texts()] == ["one", "two", "three"]
    assert root.find("script").raw == "x < y"
    assert root.find("img").children == []
    assert div.has_class("a") is False and div.attrs["id"] == "a"
    assert [n.tag for n in root.find("p").ancestors()] == ["div", "#root"]
    assert htmltree.clean("a\xa0 b\n c") == "a b c"


# ---- the command -------------------------------------------------------------------------------


@pytest.fixture
def saved(tmp_path, monkeypatch):
    """A data/ folder with two fixture pages and their sidecars."""
    folder = tmp_path / "pages"
    folder.mkdir()
    for page_id in (1244083, 603237):
        source = (FIXTURES / f"{page_id}.html").read_bytes()
        shutil.copy(FIXTURES / f"{page_id}.html", folder / f"{page_id}.html")
        meta = {
            **META,
            "id": page_id,
            "url": url(page_id),
            "snapshot": None,
            "sha256": pages.sha256(source),
            "bytes": len(source),
        }
        (folder / f"{page_id}.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(pages, "PAGES_DIR", folder)
    monkeypatch.setattr(pages, "PARSED_DIR", tmp_path / "parsed")
    monkeypatch.setattr(pages, "DATA", tmp_path)
    return folder


def test_main_writes_one_document_per_page(saved, capsys):
    assert pages.main([]) == 0
    out = capsys.readouterr().out
    assert "pages 2" in out and "validation errors (Pydantic model): 0" in out
    lines = (saved.parent / "parsed" / "pages.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == [603237, 1244083]


def test_main_with_ids_parses_but_writes_nothing(saved, capsys):
    assert pages.main(["603237"]) == 0
    assert not (saved.parent / "parsed").exists()
    assert "pages 1" in capsys.readouterr().out


def test_main_reports_a_page_that_does_not_match_its_sha256(saved, capsys):
    meta_file = saved / "603237.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    meta["sha256"] = "1" * 64
    meta_file.write_text(json.dumps(meta), encoding="utf-8")
    assert pages.main([]) == 1
    assert "603237.html does not match its sha256" in capsys.readouterr().out


def test_main_reports_a_page_it_cannot_parse_and_a_missing_sidecar(saved, capsys):
    (saved / "603237.html").write_text("<html></html>", encoding="utf-8")
    (saved / "1244083.json").unlink()
    assert pages.main([]) == 1
    out = capsys.readouterr().out
    assert "603237.html: not parsed" in out
    assert "1244083.html: not parsed" in out


def test_main_refuses_to_write_invalid_documents(saved, monkeypatch, capsys):
    real = pages.read_page

    def broken(file):
        doc, problems = real(file)
        doc["title"] = ""
        return doc, problems

    monkeypatch.setattr(pages, "read_page", broken)
    assert pages.main([]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out
    assert not (saved.parent / "parsed").exists()


def test_main_without_pages_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "PAGES_DIR", tmp_path)
    with pytest.raises(SystemExit):
        pages.main([])


def test_the_model_changes_nothing_and_rejects_nulls(apple):
    doc = copy.deepcopy(apple[0])
    doc["intro"]["text"] = None
    errors = pages.validate([doc])[1]
    assert errors and "null not allowed" in errors[0]
    doc = copy.deepcopy(apple[0])
    doc["score"]["average_percent"] = "88.18"  # coerced to a float by the model: changed
    assert "changed by the model" in pages.validate([doc])[1][0]
