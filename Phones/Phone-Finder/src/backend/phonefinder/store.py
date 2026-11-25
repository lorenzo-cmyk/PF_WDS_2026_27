"""The read-only query store the assistant works on: DuckDB, in memory, built from the dataset.

Tables:
  phones      one flat row per phone, the same facts the catalogue's filters use (so the assistant
              and the filter panel agree on every definition)
  datasheets  the full parsed records, nested (structs and lists), as in schema/datasheet.schema.json
  combos      network capabilities of the phones in the combos list
  skus        every idealo.it product of a phone, with its GSMArena memory configuration and its own lowest price
  amazon_skus every Amazon.it listing of a phone (an extra, for a few phones), likewise

The assistant may run any single SELECT. Read-only is enforced here, not in the prompt: one
statement of type SELECT, no file or network access (switched off and locked after loading), a
memory cap, a timeout and a row cap. A different database later means a different Store: only
`schema()` and `query()` are used.
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import duckdb

from . import format as fmt
from .catalogue import Catalogue

logger = logging.getLogger(__name__)

MAX_ROWS = 100
TIMEOUT_S = 5.0
GRACE_S = 1.0  # extra wait for a stopped query to unwind before the caller gets its error
MAX_QUERIES = 2  # running at once: a slow query takes one slot, not the whole store

PHONES_DOC = """\
phones: one row per phone (the catalogue). Prefer it for anything on the list below.
  slug VARCHAR         key; also the datasheets.slug and combos.slug
  brand, name          name includes the brand ("Motorola Edge 60 Fusion"); brand is spelled as GSMArena does, and
                       "vivo" is lowercase: match brands with lower(brand) = 'vivo'
  year INTEGER         year announced
  announced DATE, released DATE   release date may be NULL; month-only dates fall on the 1st
  status VARCHAR       NULL when available; else coming_soon, discontinued, cancelled, rumored
  price_eur DOUBLE     the lowest price on idealo.it in EUR (the cheapest offer of any version of the phone, seen on one
                       day), NULL when idealo has no offer for the phone; there is no list price (MSRP) here
  idealo_offers INTEGER  offers idealo lists for the cheapest version (not necessarily as many shops); NULL with price_eur
                       (the price of each version is in skus)
  screen_in DOUBLE     diagonal in inches
  weight_g DOUBLE
  battery_mah INTEGER  first battery listed
  refresh_hz INTEGER   highest refresh rate listed
  charging_w DOUBLE    wired charging, watts
  ram_gb, storage_gb   the largest configuration the phone comes in, not the one a price is for (skus has each
                       product's)
  has_5g, nfc, esim, wireless_charging, headphone_jack, card_slot, ip68, oled  BOOLEAN (oled: any OLED display)
  chipset VARCHAR      vendor and name
  os VARCHAR
NULL always means "not listed in our data": never treat it as zero or "no".
"""

SKUS_DOC = """\
skus: one row per idealo.it product of a phone (a memory configuration in a colour or an edition), seen on the same
day as phones.price_eur, which is the lowest skus.price_eur of the phone.
  slug VARCHAR         the phone (phones.slug); a phone has one or more rows
  name VARCHAR         idealo's product name as written ("Apple iPhone 17 256GB Sage")
  ram_gb, storage_gb DOUBLE  which of the phone's memory configurations on GSMArena (datasheets.memory.internal) the
                       product is (1 TB is 1024; ram_gb NULL where GSMArena gives no RAM); both NULL when that could
                       not be told (idealo's listing of the model as a whole, idealo's sizes contradicting each other
                       or GSMArena's): never guess it from the name. So a configuration with no row may still be sold
                       on idealo, among the rows with NULLs.
  price_eur DOUBLE     the lowest price of this product on idealo.it, EUR
  idealo_offers INTEGER  offers idealo lists for this product
"""

AMAZON_DOC = """\
amazon_skus: one row per Amazon.it listing of a phone, an extra beside idealo's: only some phones have any, so a phone
with no row may well be sold there, and a listing's price is never phones.price_eur or skus.price_eur (those are idealo's
alone: say which shop a price is from). Prices change daily and each row says its day.
  slug VARCHAR         the phone (phones.slug); a phone has none, one or more rows
  name VARCHAR         the listing's title as the seller wrote it ("Apple iPhone 17 256 GB: display 6,3" con ProMotion ...")
  ram_gb, storage_gb DOUBLE  which of the phone's memory configurations on GSMArena the listing is, as in skus (both NULL
                       when that could not be told)
  price_eur DOUBLE     the listing's price on Amazon.it, EUR; there is no number of offers or seller
  seen DATE            the day the listing was scraped
  url VARCHAR          its page on amazon.it
"""

COMBOS_DOC = """\
combos: network capabilities (carrier aggregation, EN-DC) of the phones in the combos list.
  slug VARCHAR, lte_ca_max INTEGER (most LTE carriers aggregated, a lower bound),
  nr_nsa VARCHAR (yes|partial), nr_bands INTEGER[], nr_ca_intra BOOLEAN, nr_ca_inter BOOLEAN,
  endc_combos JSON (list of {nr: [bands], lte_cc})
Only supported features are listed: a missing value means "not listed", not "unsupported".
"""

DATASHEETS_DOC = """\
datasheets: the full record per phone, nested. Use it for anything phones lacks, e.g.
  datasheets.battery.type[1].mah, datasheets.display.protection, datasheets.main_camera.modules,
  datasheets.platform.chipset[1].process_nm, datasheets.comms.*
Prices: the euro prices from idealo.it, phones.price_eur (a phone's lowest) and skus.price_eur (each of its products),
are the phone's price; amazon_skus.price_eur is another shop's, for the phones that have any. The datasheet's own price
(misc.price) is a list price in whatever currency GSMArena shows and is not used.
DuckDB lists are 1-indexed; use unnest(), list_filter(), len(), struct.field notation.
describe_schema("<column>") shows the full type of one column, e.g. "display" or "main_camera".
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
            [str(data_dir / "parsed" / "datasheets.jsonl")],
        )
        # Only the phones of the catalogue (those with an idealo price): the rest of the file is left out.
        con.execute("DELETE FROM datasheets WHERE slug NOT IN (SELECT unnest(?))", [list(catalogue.by_slug)])
        self._build_phones(con)
        self._build_skus(con)
        self._build_amazon_skus(con)
        self._build_combos(con)
        # From here on nothing can reach files or the network, and settings cannot be changed back.
        con.execute("SET enable_external_access=false")
        con.execute("SET memory_limit='512MB'")
        con.execute("SET threads=2")
        con.execute("SET lock_configuration=true")
        self._con = con
        logger.info("query store built: %d phones, read-only, external access off", len(catalogue.phones))
        self._lock = threading.Lock()  # only around cursor creation: queries run on their own cursor
        self._slots = threading.BoundedSemaphore(MAX_QUERIES)

    def _build_phones(self, con: duckdb.DuckDBPyConnection) -> None:
        con.execute("""CREATE TABLE phones (
            slug VARCHAR, brand VARCHAR, name VARCHAR, year INTEGER, announced DATE, released DATE,
            status VARCHAR, price_eur DOUBLE, idealo_offers INTEGER, screen_in DOUBLE, weight_g DOUBLE, battery_mah INTEGER,
            refresh_hz INTEGER, charging_w DOUBLE, ram_gb INTEGER, storage_gb INTEGER,
            has_5g BOOLEAN, nfc BOOLEAN, esim BOOLEAN, wireless_charging BOOLEAN,
            headphone_jack BOOLEAN, card_slot BOOLEAN, ip68 BOOLEAN, oled BOOLEAN, chipset VARCHAR, os VARCHAR)""")
        rows = []
        for ph in self.catalogue.phones:
            r, f = ph.rec, ph.facts
            st = fmt.g(r, "launch", "status", "state")
            chip = fmt.chipset_short(fmt.g(r, "platform", "chipset", 0))
            os_ = fmt.g(r, "platform", "os")
            rows.append(
                (
                    r["slug"],
                    f["brand"],
                    r["name"],
                    f["year"],
                    fmt.as_date(fmt.g(r, "launch", "announced", "date")),
                    fmt.as_date(fmt.g(r, "launch", "status", "released")),
                    None if st in (None, "available") else st,
                    f["price"],
                    ph.price.offers if ph.price else None,
                    f["screen"],
                    f["weight"],
                    f["battery"],
                    f["refresh"],
                    f["charging"],
                    f["ram"],
                    f["storage"],
                    f["5g"],
                    f["nfc"],
                    f["esim"],
                    f["wireless"],
                    f["jack"],
                    f["card"],
                    f["ip68"],
                    f["oled"],
                    chip,
                    " ".join(x for x in (os_.get("name"), os_.get("version")) if x) if os_ else None,
                )
            )
        con.executemany("INSERT INTO phones VALUES (" + ",".join("?" * 26) + ")", rows)

    def _build_skus(self, con: duckdb.DuckDBPyConnection) -> None:
        con.execute(
            "CREATE TABLE skus (slug VARCHAR, name VARCHAR, ram_gb DOUBLE, storage_gb DOUBLE, price_eur DOUBLE, "
            "idealo_offers INTEGER)"
        )
        rows = [
            (ph.rec["slug"], k.name, *(k.memory or (None, None)), k.amount, k.offers)
            for ph in self.catalogue.phones
            if ph.price
            for k in ph.price.skus
        ]
        if rows:
            con.executemany("INSERT INTO skus VALUES (?,?,?,?,?,?)", rows)

    def _build_amazon_skus(self, con: duckdb.DuckDBPyConnection) -> None:
        con.execute(
            "CREATE TABLE amazon_skus (slug VARCHAR, name VARCHAR, ram_gb DOUBLE, storage_gb DOUBLE, price_eur DOUBLE, "
            "seen DATE, url VARCHAR)"
        )
        rows = [
            (ph.rec["slug"], a.title, *(a.memory or (None, None)), a.amount, a.seen, a.url)
            for ph in self.catalogue.phones
            for a in ph.amazon
        ]
        if rows:
            con.executemany("INSERT INTO amazon_skus VALUES (?,?,?,?,?,?,?)", rows)

    def _build_combos(self, con: duckdb.DuckDBPyConnection) -> None:
        con.execute("""CREATE TABLE combos (slug VARCHAR, lte_ca_max INTEGER, nr_nsa VARCHAR, nr_bands INTEGER[],
            nr_ca_intra BOOLEAN, nr_ca_inter BOOLEAN, endc_combos JSON)""")
        rows = [
            (
                slug,
                c.get("lte_ca_max"),
                c.get("nr_nsa"),
                c.get("nr_bands"),
                c.get("nr_ca_intra"),
                c.get("nr_ca_inter"),
                json.dumps(c.get("endc_combos")) if c.get("endc_combos") else None,
            )
            for slug, c in self.catalogue.combos.items()
        ]
        if rows:
            con.executemany("INSERT INTO combos VALUES (?,?,?,?,?,?,?)", rows)

    # ------------------------------------------------------------------ schema

    def schema(self, table: str | None = None) -> str:
        if not table:
            cols = self._run("SELECT column_name, column_type FROM (DESCRIBE datasheets)")
            top = "\n".join(f"  {n}: {t if len(t) < 90 else t[:87] + '...'}" for n, t in cols)
            return (
                f"{PHONES_DOC}\n{SKUS_DOC}\n{AMAZON_DOC}\n{COMBOS_DOC}\n{DATASHEETS_DOC}\n"
                f"Top-level columns of datasheets:\n{top}"
            )
        name = table.removeprefix("datasheets.")
        docs = {"phones": PHONES_DOC, "skus": SKUS_DOC, "amazon_skus": AMAZON_DOC, "combos": COMBOS_DOC}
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

        threading.Thread(target=work, daemon=True, name="phonefinder-sql").start()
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
