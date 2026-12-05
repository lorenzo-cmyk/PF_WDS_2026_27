"""The read-only query store the assistant works on: DuckDB, in memory, built from the dataset.

Tables:
  laptops     one flat row per laptop, the same facts the catalogue's filters use (so the assistant
              and the filter panel agree on every definition)
  skus        every idealo.it product of a laptop, with its own price and offers
  datasheets  the full dataset records, nested (structs and lists), as laptopfinder/build.py writes them

The assistant may run any single SELECT. Read-only is enforced here, not in the prompt: one
statement of type SELECT, no file or network access (switched off and locked after loading), a
memory cap, a timeout and a row cap. A different database later means a different Store: only
`schema()` and `query()` are used.
"""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import math
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import duckdb

from . import format as fmt
from .catalogue import Catalogue, g_rows

logger = logging.getLogger(__name__)

MAX_ROWS = 100
TIMEOUT_S = 5.0
GRACE_S = 1.0  # extra wait for a stopped query to unwind before the caller gets its error
MAX_QUERIES = 2  # running at once: a slow query takes one slot, not the whole store

CARD_READER_RE = re.compile(r"Card Reader:\s*([^,]+)", re.IGNORECASE)


def card_reader_kind(rec: dict) -> str | None:
    """The card reader the datasheet's Connections row names ("Card Reader: microSD", "SDXC (UHS-II)", "SD Express
    7.0"): microSD, SD for any full-size one, None when it names none."""
    for row in g_rows(rec):
        if row["label"] == "Connections" and (m := CARD_READER_RE.search(row["text"])):
            kind = m.group(1).lower()
            return "microSD" if "micro" in kind else "SD" if "sd" in kind else None
    return None


LAPTOPS_DOC = """\
laptops: one row per laptop (the catalogue): a Notebookcheck datasheet with the idealo.it products matched to it. Every
technical fact is the datasheet's (the unit Notebookcheck tested); idealo gives prices. Prefer it for anything on the list below.
  slug VARCHAR         key; also datasheets.slug and skus.slug
  brand, name          name is the model without the brand ("ROG Strix G16 G614"); brand as Notebookcheck writes it
                       ("ASUS", "HP", "GIGABYTE"): match brands with lower(brand) = 'asus'
  price_eur DOUBLE     the lowest price on idealo.it in EUR: the cheapest of the laptop's products (skus) that the
                       matching is sure of (high confidence; a medium one only when there is no other), seen on one
                       day, never NULL; there is no list price (MSRP) here
  idealo_offers INTEGER  offers idealo lists for that product; sku_count INTEGER the laptop's products on idealo
  score_pct INTEGER    Notebookcheck's review score in percent, NULL when the page has none
  cpu VARCHAR, cpu_maker VARCHAR (Intel, AMD, Apple, Qualcomm, MediaTek, NVIDIA), cpu_class INTEGER
                       1 Basic, 2 Mainstream, 3 Performance, 4 Top: a coarse class read off the model name
                       (Core Ultra 5 and Ryzen 5 are 2, 7 are 3, 9 and HX are 4): there are no benchmark scores in
                       our data, so never rank two processors of one class
  gpu VARCHAR, gpu_type VARCHAR (dedicated | integrated), gpu_class INTEGER
                       1 Integrated, 2 Entry dedicated, 3 Mid dedicated, 4 High-end dedicated; vram_gb DOUBLE (dedicated)
  perf INTEGER         cpu_class + gpu_class (1 when the graphics class is unknown): one number to sort by, coarse
  ram_gb, storage_gb   DOUBLE: the most the laptop is known to come with, as the catalogue filters read them: the
                       datasheet's value, else the largest of its products' (skus; an SSD, never an HDD alone) (1 TB is
                       1000); storage_kind VARCHAR (SSD, HDD, eMMC) is the datasheet's. NULL when neither says: the
                       datasheet often lists just "M.2 PCIe"
  screen_in DOUBLE     diagonal in inches; resolution VARCHAR ("1920 × 1200"); panel VARCHAR (IPS, OLED...); refresh_hz INTEGER
  weight_kg DOUBLE; battery_wh DOUBLE
  os VARCHAR (as written), os_family VARCHAR (Windows, macOS, ChromeOS, Linux, None; the products' when the datasheet
                       names none; a real system before "None" when the products differ), os_families VARCHAR[] (all of
                       them: list_contains(os_families, 'Windows') is the catalogue's own system filter)
  use VARCHAR[]        what it suits: gaming, creator, ultraportable, office, 2in1, chromebook (a laptop can suit
                       several: list_contains(use, 'gaming'))
  dgpu, oled, usb4, hdmi, card_reader, wifi7  BOOLEAN. dgpu is a dedicated GPU; the others are read from the
                       datasheet's ports and networking text: FALSE can mean "not listed"
  card_reader_kind VARCHAR  SD (a full-size SD, SDHC, SDXC or SD Express card, as cameras use) or microSD; NULL when
                       the datasheet names no card reader. card_reader is TRUE for both
NULL always means "not listed in our data": never treat it as zero or "no".
"""

SKUS_DOC = """\
skus: one row per idealo.it product of a laptop (a configuration, a colour, an edition), seen on the same day as
laptops.price_eur, which is the lowest skus.price_eur of the laptop. idealo gives names, prices and offers only: a
product is a configuration of the datasheet's model: its RAM, storage and system are what idealo states for it
(NULL when it does not say) and may differ from the datasheet's tested unit, so never say a price is for the
datasheet's RAM, storage or processor. To apply the recommendation floors to what the user would buy, use these
columns; laptops.ram_gb and the like are the most any of them (or the datasheet) gives. Show the products with
show_versions.
  slug VARCHAR         the laptop (laptops.slug); a laptop has one or more rows
  idealo_id BIGINT     idealo's product id
  name VARCHAR         idealo's product name as written
  price_eur DOUBLE     the lowest price of this product on idealo.it, EUR
  idealo_offers INTEGER  offers idealo lists for this product (not sellers)
  ram_gb DOUBLE, storage_gb DOUBLE (the SSD's size, or the HDD's when there is no SSD; 1 TB is 1000)
  storage_kind VARCHAR  SSD | HDD | SSD + HDD;  os VARCHAR (as idealo writes it);  os_family VARCHAR (Windows,
                       macOS, ChromeOS, Linux, None: FreeDOS and no system); all idealo's, NULL when not stated
  match_confidence VARCHAR  how sure the matching was that the product is this datasheet's model: high | medium;
                       NULL for a hand-made match
"""

DATASHEETS_DOC = """\
datasheets: the full record per laptop, nested. Use it for anything laptops lacks, e.g.
  datasheets.specs.cpu.cores, datasheets.specs.display.ppi, datasheets.specs.dimensions.height_mm,
  datasheets.notebookcheck.rows (label/text rows: Connections, Networking, Camera...), datasheets.notebookcheck.score.
Prices: price_eur is idealo.it's lowest, in euros. There is no list price.
DuckDB lists are 1-indexed; use unnest(), list_filter(), len(), struct.field notation.
describe_schema("<column>") shows the full type of one column, e.g. "specs" or "notebookcheck".
"""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    total: int | None  # row count of the whole result, when it could be counted
    truncated: bool
    error: str | None = None

    def to_json(self) -> dict:
        if self.error:
            return {"error": self.error}
        out: dict[str, Any] = {"columns": self.columns, "rows": self.rows, "row_count": self.total}
        if self.truncated:
            out["truncated"] = f"Only the first {len(self.rows)} rows are shown; narrow the query or aggregate."
        return out


class Store(Protocol):
    catalogue: Catalogue

    def schema(self, table: str | None = None) -> str: ...
    def query(self, sql: str, max_rows: int = MAX_ROWS) -> QueryResult: ...


def _jsonable(v: Any) -> Any:
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, float) and not math.isfinite(v):  # NaN and infinity are not JSON
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, bytes):
        return v.hex()
    return v


class DuckStore:
    def __init__(self, catalogue: Catalogue, data_dir: Path):
        self.catalogue = catalogue
        con = duckdb.connect(":memory:")
        con.execute(
            "CREATE TABLE datasheets AS SELECT * FROM read_json(?, format='newline_delimited', "
            "sample_size=-1, maximum_object_size=33554432)",
            [str(data_dir / "laptops.jsonl")],
        )
        self._build_laptops(con)
        # From here on nothing can reach files or the network, and settings cannot be changed back.
        con.execute("SET enable_external_access=false")
        con.execute("SET memory_limit='512MB'")
        con.execute("SET threads=2")
        con.execute("SET lock_configuration=true")
        self._con = con
        logger.info("query store built: %d laptops, read-only, external access off", len(catalogue.laptops))
        self._lock = threading.Lock()  # only around cursor creation: queries run on their own cursor
        self._slots = threading.BoundedSemaphore(MAX_QUERIES)

    def _build_laptops(self, con: duckdb.DuckDBPyConnection) -> None:
        con.execute("""CREATE TABLE laptops (
            slug VARCHAR, brand VARCHAR, name VARCHAR, price_eur DOUBLE, idealo_offers INTEGER, sku_count INTEGER,
            score_pct INTEGER, cpu VARCHAR, cpu_maker VARCHAR, cpu_class INTEGER, gpu VARCHAR, gpu_type VARCHAR,
            gpu_class INTEGER, vram_gb DOUBLE, perf INTEGER, ram_gb DOUBLE, storage_gb DOUBLE, storage_kind VARCHAR,
            screen_in DOUBLE, resolution VARCHAR, panel VARCHAR, refresh_hz INTEGER, weight_kg DOUBLE,
            battery_wh DOUBLE, os VARCHAR, os_family VARCHAR, os_families VARCHAR[], use VARCHAR[],
            dgpu BOOLEAN, oled BOOLEAN, usb4 BOOLEAN, hdmi BOOLEAN, card_reader BOOLEAN, wifi7 BOOLEAN,
            card_reader_kind VARCHAR)""")
        con.execute(
            "CREATE TABLE skus (slug VARCHAR, idealo_id BIGINT, name VARCHAR, price_eur DOUBLE, "
            "idealo_offers INTEGER, ram_gb DOUBLE, storage_gb DOUBLE, storage_kind VARCHAR, os VARCHAR, "
            "os_family VARCHAR, match_confidence VARCHAR)"
        )
        rows, skus = [], []
        for lp in self.catalogue.laptops:
            r, f, g = lp.rec, lp.facts, fmt.g
            s = r["specs"]
            rows.append(
                (
                    r["slug"], f["brand"], r["name"], f["price"], f["offers"], len(r["skus"]),
                    g(r, "notebookcheck", "score", "average_percent"), g(s, "cpu", "name"), f["vendor"], f["cpu"],
                    g(s, "gpu", "name"), g(s, "gpu", "kind"), f["gpu"], g(s, "gpu", "vram_gb"), f["perf"], f["ram_any"],
                    f["storage_any"], g(s, "storage", "kind"), f["screen"], fmt.resolution(r), g(s, "display", "panel"),
                    f["refresh"], f["weight"], f["battery"], s.get("os"),
                    min(f["os_any"], key=lambda o: (o == "None", o), default=None), sorted(f["os_any"]),
                    sorted(f["use"]), f["dgpu"], f["oled"], f["usb4"], f["hdmi"], f["card"], f["wifi7"],
                    card_reader_kind(r),
                )
            )  # fmt: skip
            for k in r["skus"]:
                c = k.get("config") or {}
                skus.append(
                    (r["slug"], k["id"], k["name"], k["price"], k["offers"], c.get("ram_gb"), c.get("storage_gb"),
                     c.get("storage_kind"), c.get("os"), c.get("os_family"), k.get("confidence"))
                )  # fmt: skip
        con.executemany("INSERT INTO laptops VALUES (" + ",".join("?" * 35) + ")", rows)
        con.executemany("INSERT INTO skus VALUES (" + ",".join("?" * 11) + ")", skus)

    # ------------------------------------------------------------------ schema

    def schema(self, table: str | None = None) -> str:
        if not table:
            cols = self._run("SELECT column_name, column_type FROM (DESCRIBE datasheets)")
            top = "\n".join(f"  {n}: {t if len(t) < 90 else t[:87] + '...'}" for n, t in cols)
            return f"{LAPTOPS_DOC}\n{SKUS_DOC}\n{DATASHEETS_DOC}\nTop-level columns of datasheets:\n{top}"
        name = table.removeprefix("datasheets.")
        docs = {"laptops": LAPTOPS_DOC, "skus": SKUS_DOC}
        if name in docs:
            return docs[name]
        rows = self._run("SELECT column_name, column_type FROM (DESCRIBE datasheets) WHERE column_name = ?", [name])
        if not rows:
            return f"No column {name!r} in datasheets."
        return f"datasheets.{name}: {rows[0][1]}"

    def _cursor(self) -> duckdb.DuckDBPyConnection:
        with self._lock:
            return self._con.cursor()

    def _run(self, sql: str, params: list | None = None) -> list:
        cur = self._cursor()
        try:
            return cur.execute(sql, params or []).fetchall()
        finally:
            cur.close()

    # ------------------------------------------------------------------ query

    def query(self, sql: str, max_rows: int = MAX_ROWS) -> QueryResult:
        sql = sql.strip().rstrip(";").strip()
        try:
            stmts = duckdb.extract_statements(sql)
        except duckdb.Error as e:
            return QueryResult([], [], None, False, f"Syntax error: {_clean(e)}")
        if len(stmts) != 1:
            return QueryResult([], [], None, False, "Send exactly one statement.")
        if stmts[0].type != duckdb.StatementType.SELECT:
            return QueryResult([], [], None, False, "Read-only: only SELECT (or WITH ... SELECT) is allowed.")
        if not self._slots.acquire(timeout=TIMEOUT_S):  # pylint: disable=consider-using-with  # the worker releases it
            logger.warning("query refused: all %d query slots busy for %g s", MAX_QUERIES, TIMEOUT_S)
            return QueryResult([], [], None, False, "The database is busy with other queries. Try again.")
        try:
            cur = self._cursor()
        except BaseException:
            self._slots.release()
            raise
        done = threading.Event()
        box: dict[str, QueryResult] = {}

        def work() -> None:
            try:
                box["r"] = self._execute(cur, sql, max_rows)
            finally:
                cur.close()
                self._slots.release()
                done.set()

        threading.Thread(target=work, daemon=True, name="laptopfinder-sql").start()
        # The limit is on the caller, not on the engine: some operations (a huge allocation) take a
        # while to notice an interrupt, and must not hold up the assistant meanwhile.
        if not done.wait(TIMEOUT_S):
            logger.warning("query still running after %g s: interrupting it", TIMEOUT_S)
            cur.interrupt()
            done.wait(GRACE_S)
        return box.get("r") or QueryResult(
            [], [], None, False, f"The query took longer than {TIMEOUT_S:g} s and was stopped."
        )

    @staticmethod
    def _execute(cur: duckdb.DuckDBPyConnection, sql: str, max_rows: int) -> QueryResult:
        try:
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            fetched = cur.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            rows = [[_jsonable(v) for v in r] for r in fetched[:max_rows]]
            total = len(rows)
            logger.debug("query returned %d rows (truncated=%s)", len(rows), truncated)
            if truncated:
                try:
                    total = cur.execute(f"SELECT count(*) FROM (\n{sql}\n)").fetchone()[0]
                except duckdb.Error:
                    total = None
            return QueryResult(cols, rows, total, truncated)
        except duckdb.InterruptException:
            return QueryResult([], [], None, False, f"The query took longer than {TIMEOUT_S:g} s and was stopped.")
        except duckdb.Error as e:
            return QueryResult([], [], None, False, _clean(e))


def _clean(e: Exception) -> str:
    return str(e).split("\n\n", maxsplit=1)[0][:600]
