"""`status` (what is saved, from files only) and `combos` (one download of the combos list)."""

import json
from types import SimpleNamespace

import pytest

from src.scraper import combos, status
from src.scraper.config import COMBOS_URL
from src.scraper.errors import Unavailable

from .support import http_error

LIST_JS = b"var phoneComboData = [{name: 'Acme One'}];\n"


def save_phone(data, slug, meta, html=True):
    """Save a phone's provenance (and its page) as `fetch` would."""
    data.phones_dir.mkdir(parents=True, exist_ok=True)
    (data.phones_dir / f"{slug}.json").write_text(json.dumps(meta), encoding="utf-8")
    if html:
        (data.phones_dir / f"{slug}.html").write_text("<html>")


def save_picture(data, name):
    """Save a picture file."""
    data.images_dir.mkdir(parents=True, exist_ok=True)
    (data.images_dir / name).write_bytes(b"\xff\xd8\xff")


def write_tsv(data, rows):
    """Write phones.tsv from (slug, brand, kind) tuples."""
    lines = ["slug\tbrand\tkind\tannounced"] + [f"{s}\t{b}\t{k}\t2025" for s, b, k in rows]
    data.phones_tsv.parent.mkdir(parents=True, exist_ok=True)
    data.phones_tsv.write_text("\n".join(lines) + "\n", encoding="utf-8")


def report(capsys):
    """The status lines printed so far."""
    return capsys.readouterr().err.splitlines()


def test_status_of_an_empty_snapshot(capsys):
    """No phones.tsv: everything is zero and nothing is said about failures."""
    status.cmd_status(None, None)
    assert report(capsys) == [
        "devices listed: 0 (0 phones, 0 tablets/watches not fetched)",
        "phone pages saved: 0 (Wayback 0, gsmarena 0), missing 0, saved without picture 0",
    ]


def test_status_counts_sources_missing_and_pictures(data, capsys):
    """Saved pages by source, phones missing a page, saved without a picture, tablets apart."""
    write_tsv(
        data,
        [
            ("a-1", "acme", "phone"),
            ("b-2", "acme", "phone"),
            ("c-3", "zeta", "phone"),
            ("d-4", "zeta", "phone"),
            ("e-5", "zeta", "phone"),
            ("f-6", "zeta", "phone"),
            ("t-7", "acme", "tablet"),
        ],
    )
    save_picture(data, "a.jpg")
    save_phone(data, "a-1", {"source": "wayback", "picture": {"file": "images/a.jpg"}})
    save_phone(data, "b-2", {"source": "live", "picture": {"file": "images/gone.jpg"}})
    save_phone(data, "c-3", {"source": "live", "picture": None})  # a page without a picture
    save_phone(data, "d-4", {"picture": {"file": "images/a.jpg"}})  # no source: counts as live
    save_phone(data, "e-5", {"source": "live"}, html=False)  # provenance without the page
    # f-6 has nothing at all
    status.cmd_status(None, None)
    assert report(capsys) == [
        "devices listed: 7 (6 phones, 1 tablets/watches not fetched)",
        "phone pages saved: 4 (Wayback 1, gsmarena 3), missing 2, saved without picture 2",
        "missing by brand: zeta 2",
    ]


def test_status_reads_a_phones_tsv_without_a_kind_column(data, capsys):
    """Older tables have no kind: every row is a phone."""
    data.phones_tsv.parent.mkdir(parents=True)
    data.phones_tsv.write_text("slug\tbrand\na-1\tacme\n", encoding="utf-8")
    status.cmd_status(None, None)
    assert report(capsys)[0] == "devices listed: 1 (1 phones, 0 tablets/watches not fetched)"


def test_status_lists_failures_and_the_worst_brands(data, capsys):
    """failed.tsv is mentioned; only the 15 brands with most missing pages are listed."""
    write_tsv(data, [(f"p{n}-{n}", f"brand{n:02}", "phone") for n in range(1, 18)])
    data.failed_tsv.write_text(
        "failed_at\tslug\treason\n2026-01-01T00:00:00Z\tp1-1\tboom\n", encoding="utf-8"
    )
    status.cmd_status(None, None)
    lines = report(capsys)
    assert lines[2] == "failing: 1 (see data/failed.tsv)"
    assert len(lines[3].split(", ")) == 15
    assert lines[3].startswith("missing by brand: brand01 1, brand02 1")


def test_status_ignores_a_corrupt_provenance_file(data, capsys):
    """An unreadable sidecar counts the phone as missing (it will be downloaded again)."""
    write_tsv(data, [("a-1", "acme", "phone")])
    data.phones_dir.mkdir(parents=True)
    (data.phones_dir / "a-1.json").write_text("{broken")
    (data.phones_dir / "a-1.html").write_text("<html>")
    status.cmd_status(None, None)
    assert "missing 1" in report(capsys)[1]


# --- combos ---


def args(refresh=False):
    """The parsed arguments of `combos`."""
    return SimpleNamespace(refresh=refresh)


def test_combos_saves_the_list_as_received_with_provenance(site, net, data, capsys):
    """The file is saved byte for byte; the sidecar has URL, time and hash."""
    site.route(COMBOS_URL, LIST_JS)
    combos.cmd_combos(net, args())
    saved = data.combos_dir / "phone-combo-data.js"
    assert saved.read_bytes() == LIST_JS
    meta = json.loads(saved.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["url"] == COMBOS_URL and len(meta["sha256"]) == 64 and "downloaded_at" in meta
    assert (
        f"saved data/combos/phone-combo-data.js ({len(LIST_JS):,} bytes)" in capsys.readouterr().err
    )


def test_combos_is_downloaded_once_unless_refreshed(site, net, data, capsys):
    """A saved list is kept (no request); --refresh downloads it again."""
    site.route(COMBOS_URL, LIST_JS)
    combos.cmd_combos(net, args())
    combos.cmd_combos(net, args())
    assert len(site.calls) == 1
    assert "already saved (--refresh to download it again)" in capsys.readouterr().err
    site.route(COMBOS_URL, LIST_JS + b"// newer\n")
    combos.cmd_combos(net, args(refresh=True))
    assert len(site.calls) == 2
    assert (data.combos_dir / "phone-combo-data.js").read_bytes().endswith(b"// newer\n")


def test_combos_refuses_a_download_that_is_not_the_list(site, net, data):
    """Whatever else the site (or a proxy) answers is not saved."""
    site.route(COMBOS_URL, b"<html>404 not found</html>")
    with pytest.raises(Unavailable, match="not the combos list"):
        combos.cmd_combos(net, args())
    assert not data.combos_dir.exists()


def test_combos_download_failure_is_unavailable(site, net):
    """An HTTP error from the site becomes Unavailable (exit status 1)."""
    site.route(COMBOS_URL, http_error(500))
    with pytest.raises(Unavailable, match="HTTP 500"):
        combos.cmd_combos(net, args())
