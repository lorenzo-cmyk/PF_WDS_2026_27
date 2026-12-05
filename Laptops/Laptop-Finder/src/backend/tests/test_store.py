import pytest

from laptopfinder.store import card_reader_kind


def test_laptops_matches_catalogue(store, catalogue):
    r = store.query("select count(*) from laptops").to_json()
    assert r["rows"] == [[len(catalogue.laptops)]]
    lp = catalogue.by_slug["acme-blaze-16-b16-101"]
    row = store.query(
        "select price_eur, idealo_offers, sku_count, score_pct, battery_wh, cpu_class, gpu_class, perf, "
        "list_contains(use, 'gaming'), cpu_maker, gpu_type from laptops where slug = 'acme-blaze-16-b16-101'"
    ).to_json()["rows"][0]
    assert row == [1499, 12, 3, 84, 90, 4, 3, 7, True, "Intel", "dedicated"]
    assert row[0] == lp.facts["price"] and row[7] == lp.facts["perf"]


def test_every_flat_fact_is_the_catalogues(store, catalogue):
    rows = store.query(
        "select slug, price_eur, idealo_offers, ram_gb, storage_gb, screen_in, refresh_hz, weight_kg, dgpu, oled "
        "from laptops"
    ).rows
    assert len(rows) == len(catalogue.laptops)
    for slug, price, offers, ram, sto, screen, hz, kg, dgpu, oled in rows:
        f = catalogue.by_slug[slug].facts
        assert (price, offers, ram, sto, screen, hz, kg, dgpu, oled) == (
            f["price"], f["offers"], f["ram_any"], f["storage_any"], f["screen"], f["refresh"], f["weight"],
            f["dgpu"], f["oled"],
        )  # fmt: skip


def test_the_skus_table_is_every_product_of_every_laptop(store, catalogue):
    n = sum(len(lp.rec["skus"]) for lp in catalogue.laptops)
    assert store.query("select count(*) from skus").rows == [[n]] and n == 14
    rows = store.query(
        "select idealo_id, name, price_eur, idealo_offers, match_confidence "
        "from skus where slug = 'acme-blaze-16-b16-101' order by price_eur"
    ).rows
    assert rows[0] == [17, "Acme Blaze 16 B16 Lite", 1199, 4, "medium"]
    assert rows[1][0] == 1 and rows[1][-1] == "high" and rows[2][0] == 18
    columns = store.query("select * from skus limit 1").columns
    assert columns == [
        *("slug", "idealo_id", "name", "price_eur", "idealo_offers", "ram_gb", "storage_gb"),
        *("storage_kind", "os", "os_family", "match_confidence"),
    ]  # the configuration idealo states
    assert store.query("select match_confidence from skus where idealo_id = 5").rows == [[None]]  # by hand
    # a laptop's price is its cheapest product's that is not a medium match (any, when all of them are)
    assert store.query(
        "select count(*) from laptops l where price_eur = coalesce("
        "(select min(price_eur) from skus s where s.slug = l.slug and coalesce(match_confidence, 'high') <> 'medium'), "
        "(select min(price_eur) from skus s where s.slug = l.slug))"
    ).rows == [[len(catalogue.laptops)]]


def test_nested_datasheets_query(store):
    r = store.query("select count(*) from datasheets where specs.battery.wh >= 80").to_json()
    assert r["rows"][0][0] == 3
    r = store.query("select count(*) from datasheets where len(notebookcheck.rows) > 0").to_json()
    assert r["rows"][0][0] == 11
    r = store.query("select sum(len(skus)) from datasheets").to_json()
    assert r["rows"][0][0] == 14


@pytest.mark.parametrize(
    "sql",
    [
        "drop table laptops",
        "delete from laptops",
        "insert into laptops select * from laptops",
        "update laptops set name='x'",
        "create table t as select 1",
        "copy laptops to '/tmp/x.csv'",
        "attach '/tmp/x.db'",
        "set enable_external_access=true",
        "pragma version",
        "install httpfs",
        "select 1; select 2",
        "",
    ],
)
def test_not_read_only_is_refused(store, sql):
    assert store.query(sql).error


@pytest.mark.parametrize(
    "sql",
    [
        "select * from read_text('/etc/passwd')",
        "select * from read_json('/etc/hostname')",
        "select * from read_csv('/etc/hostname')",
        "select * from glob('/*')",
    ],
)
def test_no_file_access(store, sql):
    assert store.query(sql).error


def test_row_cap_and_total(store, catalogue):
    r = store.query("select * from laptops", max_rows=5)
    assert len(r.rows) == 5 and r.truncated and r.total == len(catalogue.laptops)
    assert "Only the first 5 rows" in r.to_json()["truncated"]
    assert not store.query("select * from laptops").truncated


def test_timeout(store, monkeypatch):
    from laptopfinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    r = store.query("select count(*) from range(3000000) a, range(3000000) b")
    assert r.error and "stopped" in r.error


def test_schema(store):
    whole = store.schema()
    assert "price_eur" in whole and "cpu_class" in whole and "datasheets:" in whole and "skus:" in whole
    assert "amazon" not in whole and "combos" not in whole
    assert store.schema("laptops").startswith("laptops:") and store.schema("skus").startswith("skus:")
    assert "STRUCT" in store.schema("specs")
    assert store.schema("datasheets.specs").startswith("datasheets.specs:")
    assert "No column" in store.schema("nope")


def test_a_trailing_comment_does_not_break_the_total(store, catalogue):
    r = store.query("select * from laptops -- everything", max_rows=5)
    assert r.truncated and r.total == len(catalogue.laptops)


def test_a_stuck_query_does_not_hold_up_the_caller_or_the_others(store, monkeypatch):
    import threading
    import time

    from laptopfinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    monkeypatch.setattr(S, "GRACE_S", 0.2)
    slow = "select count(*) from range(3000000) a, range(3000000) b"
    out = {}
    t = threading.Thread(target=lambda: out.update(r=store.query(slow)))
    t0 = time.monotonic()
    t.start()
    time.sleep(0.05)
    quick = store.query("select count(*) from laptops")  # runs on its own cursor, at the same time
    assert not quick.error and time.monotonic() - t0 < 0.3
    t.join(5)
    assert out["r"].error and "stopped" in out["r"].error and time.monotonic() - t0 < 1.5


def test_all_slots_busy_is_an_error_not_a_wait_forever(store, monkeypatch):
    # pylint: disable=protected-access
    from laptopfinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.2)
    held = [store._slots.acquire() for _ in range(S.MAX_QUERIES)]
    try:
        r = store.query("select 1")
        assert r.error and "busy" in r.error
    finally:
        for _ in held:
            store._slots.release()
    assert not store.query("select 1").error


def test_the_datasheets_table_holds_every_laptop(store, catalogue):
    assert store.query("select count(*) from datasheets").to_json()["rows"][0] == [len(catalogue.laptops)]
    assert store.query("select count(*) from laptops").to_json()["rows"][0] == [len(catalogue.laptops)]


def test_jsonable_turns_non_finite_numbers_into_null():
    from laptopfinder import store as S

    got = S._jsonable({"a": float("nan"), "b": [float("inf"), 2.0, 1.5]})  # pylint: disable=protected-access
    assert got == {"a": None, "b": [None, 2, 1.5]}


def test_the_systems_in_sql_are_the_filters(store, catalogue):
    rows = store.query("select slug, os_family, os_families from laptops").rows
    assert len(rows) == len(catalogue.laptops)
    for slug, family, families in rows:
        systems = catalogue.by_slug[slug].facts["os_any"]
        assert sorted(families) == sorted(systems) and (family in systems if systems else family is None)
        assert family != "None" or systems == {"None"}  # a real system comes before "None"


@pytest.mark.parametrize(
    "text, kind",
    [
        ("1 HDMI, Audio Connections: 3.5mm, Card Reader: SD", "SD"),
        ("Card Reader: SDXC (UHS-II), 2 USB-C", "SD"),
        ("Card Reader: SD Express 7.0", "SD"),
        ("Card Reader: microSD 802.11 a/b/g/n/ac/ax", "microSD"),
        ("Card Reader: MicroSD", "microSD"),
        ("Card Reader: microsSD", "microSD"),
        ("1 HDMI, Audio Connections: 3.5mm", None),
    ],
)
def test_the_card_reader_kind_is_read_from_the_connections_row(text, kind):
    rec = {
        "notebookcheck": {
            "rows": [{"label": "Networking", "text": "Card Reader: SD"}, {"label": "Connections", "text": text}]
        }
    }
    assert card_reader_kind(rec) == kind


def test_a_laptop_with_no_rows_has_no_card_reader_kind():
    assert card_reader_kind({}) is None
