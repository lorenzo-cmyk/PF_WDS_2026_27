"""
`images`: download the picture of each product of a parsed snapshot from idealo's CDN.

The catalogue pages have only the address of the picture (`image.url`, and `image.url_2x`, the
larger one, from the srcset); the parser keeps those. This command saves the larger one, the file
as served, next to a provenance file:

    data/images/<idealo id>.jpg     the picture
    data/images/<idealo id>.json    where it came from: url, when, sha256, bytes, content type

The CDN (`cdn.idealo.com`) is plain storage, not the Akamai-protected site: no browser is needed,
and a pause between requests is enough. A saved picture is not downloaded again unless the product's
address changed, its file no longer matches its provenance (size, sha256) or `--refresh` is given;
the old file is replaced only when the new download is a real image. A product whose picture
cannot be had is named in data/images/failed.tsv and the run
goes on.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from ..common.files import write_all
from .errors import ScraperError

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "image/jpeg,image/*;q=0.8",
    "Referer": "https://www.idealo.it/",
}
TIMEOUT = 30  # seconds a socket may stay silent
RETRY_WAITS = (5, 15, 45)  # seconds before each retry of a request that failed (see RETRIED)
RETRIED_CODES = frozenset({403, 429})  # the CDN throttles with these: wait, then try again
CDN_HOST = "cdn.idealo.com"  # the only host a picture is fetched from
DELAY_SECONDS = 0.3  # between two downloads
MAX_BYTES = 5_000_000  # a product picture is a few KB; more is not one
FAILED_NAME = "failed.tsv"

Opener = Callable[..., object]  # urlopen(request, timeout=...)


class Missing(Exception):
    """The picture cannot be had (the reason is in args[0]); another one may be."""


def picture_url(product: dict) -> str | None:
    """The address of the larger picture of a product, else the one of its src; None if neither."""
    image = product.get("image") or {}
    return image.get("url_2x") or image.get("url")


def is_image(data: bytes) -> bool:
    """Tell whether `data` starts like a JPEG, a PNG, a GIF or a WebP picture."""
    return (
        data[:3] == b"\xff\xd8\xff"
        or data[:8] == b"\x89PNG\r\n\x1a\n"
        or data[:6] in (b"GIF87a", b"GIF89a")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def is_complete(data: bytes) -> bool:
    """Tell whether a picture that starts like one also ends like one: a JPEG with its end marker
    (padding zeros after it are allowed), a PNG with its IEND chunk, a GIF with its trailer, a WebP
    as long as its header says. A download cut short is none of these."""
    if data[:3] == b"\xff\xd8\xff":
        return data.rstrip(b"\x00").endswith(b"\xff\xd9")
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data[-8:-4] == b"IEND"
    if data[:3] == b"GIF":
        return data.endswith(b"\x3b")
    if data[:4] == b"RIFF":
        return int.from_bytes(data[4:8], "little") + 8 == len(data)
    return False


def on_cdn(url: str) -> bool:
    """Tell whether `url` is an https address on the idealo CDN."""
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and parts.hostname == CDN_HOST


def extension_of(data: bytes) -> str:
    """The file extension of a picture, from what it starts with."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"GIF":
        return "gif"
    if data[:4] == b"RIFF":
        return "webp"
    return "jpg"


def download(
    url: str, opener: Opener | None = None, waits: tuple[int, ...] = RETRY_WAITS
) -> tuple[bytes, str]:
    """The picture at `url` and its content type. HTTP 403, 429 and 5xx, network errors (a
    connection that drops mid-body included) and a body shorter than the server said or cut short
    are retried after each of `waits` seconds; any other HTTP error, an address that is not
    https://cdn.idealo.com, or something that is not a picture, raises Missing. `opener` is
    urlopen unless a test gives another."""
    if not on_cdn(url):
        raise Missing(f"not an https://{CDN_HOST} address")
    opener = opener or urllib.request.urlopen
    for attempt in range(len(waits) + 1):
        try:
            with opener(urllib.request.Request(url, headers=HEADERS), timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
                kind = response.headers.get("Content-Type", "")
                length = response.headers.get("Content-Length", "")
        except urllib.error.HTTPError as error:
            if error.code < 500 and error.code not in RETRIED_CODES:
                raise Missing(f"HTTP {error.code}") from error
            why = f"HTTP {error.code}"
        except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
            why = f"{type(error).__name__}: {error}"
        else:
            if len(data) > MAX_BYTES:
                raise Missing("more than 5 MB: not a product picture")
            if not is_image(data):
                raise Missing("not a picture")
            if length.isdigit() and int(length) != len(data):
                why = f"truncated: {len(data)} of {length} bytes"
            elif not is_complete(data):
                why = "truncated: the picture ends early"
            else:
                return data, kind
        if attempt < len(waits):
            logger.warning("    %s: retrying in %d s", why, waits[attempt])
            time.sleep(waits[attempt])
    raise Missing(why)


def saved(directory: Path, product_id: int, url: str) -> bool:
    """Tell whether the product's picture is saved, from this address, and is what its provenance
    says (its size and sha256): a file that was cut short or changed is not saved."""
    meta = directory / f"{product_id}.json"
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        data = (directory / f"{product_id}.{info.get('extension', 'jpg')}").read_bytes()
    except (OSError, ValueError, AttributeError):
        return False
    return (
        info.get("url") == url
        and info.get("bytes") == len(data)
        and info.get("sha256") == hashlib.sha256(data).hexdigest()
    )


def save(directory: Path, product_id: int, url: str, data: bytes, kind: str) -> None:
    """Write the picture, then its provenance (a provenance without a picture is not a save)."""
    extension = extension_of(data)
    for old in directory.glob(f"{product_id}.*"):  # a picture that changed its type
        if old.suffix not in (".json", f".{extension}"):
            old.unlink()
    directory.mkdir(parents=True, exist_ok=True)
    write_all({directory / f"{product_id}.{extension}": data})
    meta = {
        "id": product_id,
        "url": url,
        "extension": extension,
        "content_type": kind,
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }
    write_all({directory / f"{product_id}.json": json.dumps(meta, indent=1) + "\n"})


def read_products(path: Path) -> list[dict]:
    """The products of a parsed snapshot (products.jsonl)."""
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    except (OSError, ValueError) as error:
        raise ScraperError(f"{path}: cannot read ({error})") from error


def write_failed(directory: Path, failed: dict[int, str]) -> None:
    """Rewrite failed.tsv (id, reason); the file goes when nothing fails."""
    path = directory / FAILED_NAME
    if not failed:
        path.unlink(missing_ok=True)
        return
    directory.mkdir(parents=True, exist_ok=True)
    lines = ["id\treason"] + [f"{i}\t{why.replace(chr(9), ' ')}" for i, why in failed.items()]
    write_all({path: "\n".join(lines) + "\n"})


def to_download(
    products: list[dict], directory: Path, refresh: bool
) -> tuple[list[tuple[int, str]], dict[str, int]]:
    """The (id, address) pairs still to download, and the counts so far: already saved, products
    without a picture."""
    counts = {"saved": 0, "already": 0, "failed": 0, "no_picture": 0}
    todo = []
    for product in products:
        url = picture_url(product)
        if not url:
            counts["no_picture"] += 1
        elif not refresh and saved(directory, product["id"], url):
            counts["already"] += 1
        else:
            todo.append((product["id"], url))
    return todo, counts


def fetch_images(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    products: list[dict],
    directory: Path,
    *,
    refresh: bool = False,
    limit: int | None = None,
    delay: float = DELAY_SECONDS,
    opener: Opener | None = None,
    waits: tuple[int, ...] = RETRY_WAITS,
) -> dict[str, int]:
    """Save the picture of each product that has none yet (or all, with `refresh`), at most
    `limit` of them. Returns the counts: saved, already, failed, no_picture."""
    todo, counts = to_download(products, directory, refresh)
    if limit:
        todo = todo[:limit]
    logger.info(
        "%d products, %d pictures saved, %d to download",
        len(products),
        counts["already"],
        len(todo),
    )
    failed: dict[int, str] = {}
    try:
        for number, (product_id, url) in enumerate(todo, 1):
            if number > 1:
                time.sleep(delay)
            try:
                data, kind = download(url, opener, waits)
            except Missing as error:
                counts["failed"] += 1
                failed[product_id] = f"{url}: {error}"
                logger.error("  [%d/%d] %d: FAILED (%s)", number, len(todo), product_id, error)
                continue
            save(directory, product_id, url, data, kind)
            counts["saved"] += 1
            if number % 100 == 0 or number == len(todo):
                logger.info("  [%d/%d] saved, last %d", number, len(todo), product_id)
    finally:
        _remember(directory, failed, [p["id"] for p in products])
    return counts


def _remember(directory: Path, failed: dict[int, str], ids: list[int]) -> None:
    """failed.tsv: this run's failures, plus the earlier ones of products not downloaded since."""
    path = directory / FAILED_NAME
    earlier: dict[int, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines()[1:]:
            number, _, why = line.partition("\t")
            if number.isdigit() and int(number) in ids and int(number) not in failed:
                if not (directory / f"{number}.json").exists():
                    earlier[int(number)] = why
    write_failed(directory, {**earlier, **failed})
