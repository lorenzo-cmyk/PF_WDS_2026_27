import pytest


def test_phones_matches_catalogue(store, catalogue):
    r = store.query("select count(*) from phones").to_json()
    assert r["rows"] == [[len(catalogue.phones)]]
    # the flat facts are the ones the filters use
    ph = next(p for p in catalogue.phones if p.facts["price"] and p.facts["battery"])
    row = store.query(f"select price_eur, battery_mah from phones where slug = '{ph.rec['slug']}'").to_json()["rows"][0]
    assert row == [ph.facts["price"], ph.facts["battery"]] or row[1] == ph.facts["battery"]


def test_nested_datasheets_query(store):
    r = store.query("select count(*) from datasheets where battery.type[1].mah >= 6000").to_json()
    assert r["rows"][0][0] > 0


def test_combos(store, catalogue):
    r = store.query("select count(*) from combos").to_json()
    assert r["rows"][0][0] == len(catalogue.combos)


@pytest.mark.parametrize(
    "sql",
    [
        "drop table phones",
        "delete from phones",
        "insert into phones select * from phones",
        "update phones set name='x'",
        "create table t as select 1",
        "copy phones to '/tmp/x.csv'",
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
    r = store.query("select * from phones", max_rows=5)
    assert len(r.rows) == 5 and r.truncated and r.total == len(catalogue.phones)
    assert "Only the first 5 rows" in r.to_json()["truncated"]
    assert not store.query("select * from phones").truncated


def test_timeout(store, monkeypatch):
    from phonefinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    r = store.query("select count(*) from range(3000000) a, range(3000000) b")
    assert r.error and "stopped" in r.error


def test_skus_are_every_version_and_their_minimum_is_the_phones_price(store, catalogue):
    r = store.query("select count(*) from skus").to_json()
    assert r["rows"][0][0] == sum(len(p.price.skus) for p in catalogue.phones)
    r = store.query(
        "select count(*) from phones p join (select slug, min(price_eur) m from skus group by slug) k using (slug) "
        "where p.price_eur = k.m"
    ).to_json()
    assert r["rows"][0][0] == len(catalogue.phones)
    known = sum(1 for p in catalogue.phones for k in p.price.skus if k.memory)
    r = store.query("select count(*), count(ram_gb), count(storage_gb) from skus").to_json()["rows"][0]
    assert r[1] == r[2] == known and 0 < known < r[0]


def test_schema(store):
    assert "price_eur" in store.schema() and "skus:" in store.schema()
    assert "skus.price_eur" in store.schema()  # a product's price counts too, not only the phone's lowest
    assert store.schema("skus").startswith("skus:") and store.schema("phones").startswith("phones:")
    assert "STRUCT" in store.schema("display")


def test_a_trailing_comment_does_not_break_the_total(store, catalogue):
    r = store.query("select * from phones -- everything", max_rows=5)
    assert r.truncated and r.total == len(catalogue.phones)


def test_a_stuck_query_does_not_hold_up_the_caller_or_the_others(store, monkeypatch):
    import threading
    import time

    from phonefinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    monkeypatch.setattr(S, "GRACE_S", 0.2)
    slow = "select count(*) from range(3000000) a, range(3000000) b"
    out = {}
    t = threading.Thread(target=lambda: out.update(r=store.query(slow)))
    t0 = time.monotonic()
    t.start()
    time.sleep(0.05)
    quick = store.query("select count(*) from phones")  # runs on its own cursor, at the same time
    assert not quick.error and time.monotonic() - t0 < 0.3
    t.join(5)
    assert out["r"].error and "stopped" in out["r"].error and time.monotonic() - t0 < 1.5


def test_all_slots_busy_is_an_error_not_a_wait_forever(store, monkeypatch):
    # pylint: disable=protected-access
    from phonefinder import store as S

    monkeypatch.setattr(S, "TIMEOUT_S", 0.2)
    held = [store._slots.acquire() for _ in range(S.MAX_QUERIES)]
    try:
        r = store.query("select 1")
        assert r.error and "busy" in r.error
    finally:
        for _ in held:
            store._slots.release()
    assert not store.query("select 1").error


def test_idealo_offers_come_with_the_price(store, catalogue):
    priced = [p for p in catalogue.phones if p.price]
    row = store.query(
        "select count(price_eur), count(idealo_offers) from phones where (idealo_offers is null) = (price_eur is null)"
    ).to_json()["rows"][0]
    assert row == [len(priced), len(priced)]
    ph = priced[0]
    got = store.query(f"select price_eur, idealo_offers from phones where slug = '{ph.rec['slug']}'").to_json()["rows"][
        0
    ]
    assert got == [ph.price.amount, ph.price.offers]


def test_the_datasheets_table_holds_only_the_catalogues_phones(store, catalogue):
    assert store.query("select count(*) from datasheets").to_json()["rows"][0] == [len(catalogue.phones)]
    assert store.query("select count(*) from phones").to_json()["rows"][0] == [len(catalogue.phones)]


def test_amazon_listings_are_a_table_of_their_own(amazon_store, amazon_catalogue):
    rows = amazon_store.query(
        "select slug, name, ram_gb, storage_gb, price_eur, seen, url from amazon_skus order by price_eur"
    ).to_json()["rows"]
    assert [r[0] for r in rows] == ["acme_one-101"] * 2
    assert rows[0][1:] == ["Acme One Nero", None, None, 899, "2026-11-24", "https://www.amazon.it/dp/B000000002"]
    assert rows[1][2:5] == [8, 256, 949] or rows[1][2:5] == [8, 256, 949.0]
    # the phone's price, and every sku's, stay idealo's: Amazon.it's 899 is in neither
    low = amazon_store.query("select price_eur from phones where slug = 'acme_one-101'").rows[0][0]
    assert low == amazon_catalogue.by_slug["acme_one-101"].price.amount != 899
    assert (
        amazon_store.query("select count(*) from skus where slug = 'acme_one-101' and price_eur in (899, 949)").rows[0][
            0
        ]
        == 0
    )


def test_the_schema_tells_the_assistant_about_amazon(store):
    whole = store.schema()
    assert "amazon_skus" in whole and "an extra beside idealo's" in whole
    one = store.schema("amazon_skus")
    assert "never phones.price_eur or skus.price_eur" in one and "seen DATE" in one and "no number of offers" in one


def test_without_the_extra_the_table_is_there_and_empty(store):
    assert store.query("select count(*) from amazon_skus").rows == [[0]]
