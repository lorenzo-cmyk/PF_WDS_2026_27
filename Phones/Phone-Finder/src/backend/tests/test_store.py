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


@pytest.mark.parametrize("sql", [
    "drop table phones", "delete from phones", "insert into phones select * from phones", "update phones set name='x'",
    "create table t as select 1", "copy phones to '/tmp/x.csv'", "attach '/tmp/x.db'", "set enable_external_access=true",
    "pragma version", "install httpfs", "select 1; select 2", "",
])
def test_not_read_only_is_refused(store, sql):
    assert store.query(sql).error


@pytest.mark.parametrize("sql", [
    "select * from read_text('/etc/passwd')", "select * from read_json('/etc/hostname')",
    "select * from read_csv('/etc/hostname')", "select * from glob('/*')",
])
def test_no_file_access(store, sql):
    assert store.query(sql).error


def test_row_cap_and_total(store, catalogue):
    r = store.query("select * from phones")
    assert len(r.rows) == 100 and r.truncated and r.total == len(catalogue.phones)


def test_timeout(store, monkeypatch):
    from phonefinder import store as S
    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    r = store.query("select count(*) from range(3000000) a, range(3000000) b")
    assert r.error and "stopped" in r.error


def test_schema(store):
    assert "price_eur" in store.schema()
    assert "STRUCT" in store.schema("display")
