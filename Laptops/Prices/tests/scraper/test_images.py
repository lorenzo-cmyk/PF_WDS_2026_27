"""`images`: the product pictures from idealo's CDN, saved with their provenance."""

# pylint: disable=missing-function-docstring

import http.client
import io
import json
import urllib.error

import pytest

from src.scraper import cli, images
from src.scraper.cli import EXIT_ERROR, EXIT_OK

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 100 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100 + b"\x00\x00\x00\x00IEND\xaeB`\x82"
BIG = "https://cdn.idealo.com/folder/Product/1/0/1/s10_produktbild_gross/a.jpg"
SMALL = "https://cdn.idealo.com/folder/Product/1/0/1/s10_produktbild_mittelgross/a.jpg"


class Response:
    """What urlopen returns: a context manager with read() and headers."""

    def __init__(self, body, kind="image/jpeg", length=None):
        self.body, self.headers = body, {"Content-Type": kind}
        if length is not None:
            self.headers["Content-Length"] = str(length)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, amount=-1):
        return self.body if amount < 0 else self.body[:amount]


class Opener:
    """A scripted urlopen: each call plays the next answer (bytes or an exception); the last
    one repeats. The requested URLs are recorded."""

    def __init__(self, *answers):
        self.answers, self.urls = list(answers), []

    def __call__(self, request, timeout=None):
        self.urls.append(request.full_url)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, Response) else Response(answer)


def http_error(code):
    return urllib.error.HTTPError("https://x.test/", code, "x", {}, io.BytesIO(b""))


def product(number, big=BIG, small=SMALL):
    image = {"url": small}
    if big:
        image["url_2x"] = big
    return {"id": number, "name": f"P{number}", "image": image}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(images.time, "sleep", lambda _seconds: None)


def test_the_larger_picture_is_the_one_asked_for_and_the_small_one_when_there_is_no_other():
    assert images.picture_url(product(1)) == BIG
    assert images.picture_url(product(1, big=None)) == SMALL
    assert images.picture_url({"id": 1}) is None


@pytest.mark.parametrize(
    ("data", "is_it", "extension"),
    [
        (JPEG, True, "jpg"),
        (PNG, True, "png"),
        (b"GIF89a....", True, "gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", True, "webp"),
        (b"<html>denied</html>", False, "jpg"),
        (b"", False, "jpg"),
    ],
)
def test_what_is_a_picture(data, is_it, extension):
    assert images.is_image(data) is is_it
    assert images.extension_of(data) == extension


def test_a_picture_is_saved_as_served_with_its_provenance(tmp_path):
    opener = Opener(JPEG)
    counts = images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    assert counts == {"saved": 1, "already": 0, "failed": 0, "no_picture": 0}
    assert (tmp_path / "7.jpg").read_bytes() == JPEG
    meta = json.loads((tmp_path / "7.json").read_text(encoding="utf-8"))
    assert (meta["id"], meta["url"], meta["bytes"]) == (7, BIG, len(JPEG))
    assert meta["extension"] == "jpg" and meta["content_type"] == "image/jpeg"
    assert len(meta["sha256"]) == 64 and meta["downloaded_at"].endswith("+00:00")
    assert opener.urls == [BIG]
    assert not list(tmp_path.glob("*.part")) and not (tmp_path / "failed.tsv").exists()


def test_a_saved_picture_is_not_downloaded_again_unless_its_address_changed_or_refresh(tmp_path):
    opener = Opener(JPEG)
    images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    counts = images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    assert counts["already"] == 1 and len(opener.urls) == 1
    images.fetch_images([product(7, big=BIG + "?v=2")], tmp_path, delay=0, opener=opener)
    assert len(opener.urls) == 2  # another address: another picture
    images.fetch_images(
        [product(7, big=BIG + "?v=2")], tmp_path, refresh=True, delay=0, opener=opener
    )
    assert len(opener.urls) == 3


def test_a_saved_picture_whose_file_is_gone_is_downloaded_again(tmp_path):
    opener = Opener(JPEG)
    images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    (tmp_path / "7.jpg").unlink()
    images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    assert len(opener.urls) == 2 and (tmp_path / "7.jpg").exists()


def test_a_picture_that_changed_its_type_replaces_the_old_file(tmp_path):
    images.fetch_images([product(7)], tmp_path, delay=0, opener=Opener(JPEG))
    images.fetch_images([product(7)], tmp_path, refresh=True, delay=0, opener=Opener(PNG))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["7.json", "7.png"]


def test_limit_stops_after_that_many(tmp_path):
    opener = Opener(JPEG)
    counts = images.fetch_images(
        [product(1), product(2), product(3)], tmp_path, limit=2, delay=0, opener=opener
    )
    assert counts["saved"] == 2 and len(opener.urls) == 2


def test_a_product_without_a_picture_is_counted_not_asked_for(tmp_path):
    counts = images.fetch_images([{"id": 1, "image": {}}], tmp_path, delay=0, opener=Opener(JPEG))
    assert counts["no_picture"] == 1 and counts["saved"] == 0


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (http_error(404), "HTTP 404"),
        (http_error(410), "HTTP 410"),
        (b"<html>x</html>", "not a picture"),
    ],
)
def test_a_picture_that_cannot_be_had_is_named_and_the_run_goes_on(tmp_path, answer, reason):
    opener = Opener(answer, JPEG)
    counts = images.fetch_images([product(1), product(2)], tmp_path, delay=0, opener=opener)
    assert counts["failed"] == 1 and counts["saved"] == 1
    assert not (tmp_path / "1.jpg").exists() and (tmp_path / "2.jpg").exists()
    failed = (tmp_path / "failed.tsv").read_text(encoding="utf-8")
    assert failed.startswith("id\treason\n1\t") and reason in failed


def test_a_later_success_clears_the_failure(tmp_path):
    images.fetch_images([product(1)], tmp_path, delay=0, opener=Opener(http_error(404)))
    assert (tmp_path / "failed.tsv").exists()
    images.fetch_images([product(1)], tmp_path, delay=0, opener=Opener(JPEG))
    assert not (tmp_path / "failed.tsv").exists()


def test_a_failure_of_a_product_not_asked_for_again_is_kept(tmp_path):
    images.fetch_images([product(1), product(2)], tmp_path, delay=0, opener=Opener(http_error(404)))
    images.fetch_images([product(1), product(2)], tmp_path, limit=1, delay=0, opener=Opener(JPEG))
    assert (tmp_path / "failed.tsv").read_text(encoding="utf-8").count("\n") == 2  # header + one


def test_server_errors_and_network_errors_are_retried_then_given_up(tmp_path):
    opener = Opener(http_error(503), urllib.error.URLError("down"), JPEG)
    assert images.download(BIG, opener, waits=(1, 1)) == (JPEG, "image/jpeg")
    assert len(opener.urls) == 3
    stuck = Opener(http_error(503))
    with pytest.raises(images.Missing, match="HTTP 503"):
        images.download(BIG, stuck, waits=(1, 1))
    assert len(stuck.urls) == 3  # the first try and one per wait
    counts = images.fetch_images([product(1)], tmp_path, delay=0, opener=stuck, waits=())
    assert counts["failed"] == 1


@pytest.mark.parametrize("code", [403, 429])
def test_a_throttled_request_is_retried_then_given_up(code):
    opener = Opener(http_error(code), http_error(code), JPEG)
    assert images.download(BIG, opener, waits=(1, 1))[0] == JPEG
    stuck = Opener(http_error(code))
    with pytest.raises(images.Missing, match=f"HTTP {code}"):
        images.download(BIG, stuck, waits=(1, 1))
    assert len(stuck.urls) == 3  # bounded: the first try and one per wait


@pytest.mark.parametrize(
    "error",
    [
        http.client.IncompleteRead(b"x", 100),
        http.client.RemoteDisconnected("closed without a response"),
        ConnectionResetError("reset"),
    ],
)
def test_a_connection_that_drops_is_retried_and_does_not_end_the_run(tmp_path, error):
    assert images.download(BIG, Opener(error, JPEG), waits=(1,))[0] == JPEG
    counts = images.fetch_images(
        [product(1), product(2)], tmp_path, delay=0, opener=Opener(error, error, JPEG), waits=(1,)
    )
    assert counts["failed"] == 1 and counts["saved"] == 1  # the run goes on to the next picture


def test_a_body_shorter_than_the_server_said_is_retried():
    short = Response(JPEG[:50], length=len(JPEG))
    assert (
        images.download(BIG, Opener(short, Response(JPEG, length=len(JPEG))), waits=(1,))[0] == JPEG
    )
    with pytest.raises(images.Missing, match="truncated: 50 of 106 bytes"):
        images.download(BIG, Opener(short), waits=(1,))


@pytest.mark.parametrize(
    "data", [JPEG[:-2], PNG[:-4], b"GIF89a....", b"RIFF\x10\x00\x00\x00WEBPVP8 "]
)
def test_a_picture_cut_short_is_never_saved(tmp_path, data):
    assert not images.is_complete(data)
    counts = images.fetch_images([product(1)], tmp_path, delay=0, opener=Opener(data), waits=())
    assert counts["failed"] == 1 and not (tmp_path / "1.jpg").exists()
    assert "truncated" in (tmp_path / "failed.tsv").read_text(encoding="utf-8")


def test_whole_pictures_are_complete():
    assert images.is_complete(JPEG) and images.is_complete(JPEG + b"\x00\x00")
    assert images.is_complete(PNG) and images.is_complete(b"GIF89a..;")
    assert images.is_complete(b"RIFF\x08\x00\x00\x00WEBPVP8 ")


@pytest.mark.parametrize(
    "url",
    [
        "http://cdn.idealo.com/a.jpg",
        "https://evil.example/cdn.idealo.com/a.jpg",
        "https://cdn.idealo.com.evil.example/a.jpg",
        "file:///etc/passwd",
    ],
)
def test_only_https_cdn_idealo_com_is_fetched(url):
    opener = Opener(JPEG)
    with pytest.raises(images.Missing, match="not an https://cdn.idealo.com address"):
        images.download(url, opener, waits=())
    assert not opener.urls


def test_a_saved_picture_that_disagrees_with_its_provenance_is_downloaded_again(tmp_path):
    opener = Opener(JPEG)
    images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    assert images.saved(tmp_path, 7, BIG)
    (tmp_path / "7.jpg").write_bytes(JPEG[:50])  # cut short: bytes and sha256 differ
    assert not images.saved(tmp_path, 7, BIG)
    images.fetch_images([product(7)], tmp_path, delay=0, opener=opener)
    assert len(opener.urls) == 2 and (tmp_path / "7.jpg").read_bytes() == JPEG
    (tmp_path / "7.jpg").write_bytes(b"y" * len(JPEG))  # same size, other bytes
    assert not images.saved(tmp_path, 7, BIG)
    (tmp_path / "7.json").write_text("[]", encoding="utf-8")
    assert not images.saved(tmp_path, 7, BIG)


def test_a_client_error_is_not_retried():
    opener = Opener(http_error(404))
    with pytest.raises(images.Missing, match="HTTP 404"):
        images.download(BIG, opener, waits=(1, 1))
    assert len(opener.urls) == 1


def test_a_file_that_is_too_big_is_not_a_product_picture(monkeypatch):
    monkeypatch.setattr(images, "MAX_BYTES", 50)
    with pytest.raises(images.Missing, match="5 MB"):
        images.download(BIG, Opener(JPEG), waits=())


def test_products_are_read_from_the_parsed_file(tmp_path):
    path = tmp_path / "products.jsonl"
    path.write_text('{"id": 1}\n\n{"id": 2}\n', encoding="utf-8")
    assert [p["id"] for p in images.read_products(path)] == [1, 2]
    path.write_text("not json\n", encoding="utf-8")
    with pytest.raises(images.ScraperError, match="cannot read"):
        images.read_products(path)
    with pytest.raises(images.ScraperError):
        images.read_products(tmp_path / "missing.jsonl")


def parsed_snapshot(tmp_path, *products):
    folder = tmp_path / "parsed" / "2026-11-29"
    folder.mkdir(parents=True)
    (folder / "products.jsonl").write_text("".join(json.dumps(p) + "\n" for p in products))
    return tmp_path / "parsed"


def test_the_command_saves_the_pictures_of_the_latest_parsed_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(images.urllib.request, "urlopen", Opener(JPEG))
    parsed = parsed_snapshot(tmp_path, product(1), product(2))
    code = cli.main(["images", "--delay", "0"], parsed=parsed, images=tmp_path / "images")
    assert code == EXIT_OK and (tmp_path / "images" / "2.jpg").exists()


def test_the_command_exits_with_an_error_when_a_picture_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(images.urllib.request, "urlopen", Opener(http_error(404)))
    parsed = parsed_snapshot(tmp_path, product(1))
    assert cli.main(["images", "--delay", "0"], parsed=parsed, images=tmp_path / "i") == EXIT_ERROR


def test_the_command_needs_a_parsed_snapshot(tmp_path, capsys):
    code = cli.main(["images"], parsed=tmp_path / "none", images=tmp_path / "images")
    assert code == EXIT_ERROR and "no parsed snapshot" in capsys.readouterr().out
