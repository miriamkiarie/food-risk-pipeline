import duckdb

from foodrisk.serve.risk import build_risk_table


def make(rows):
    con = duckdb.connect(":memory:")
    con.execute("""CREATE TABLE mart_price_climate (county_name VARCHAR, commodity VARCHAR, unit VARCHAR,
        pricetype VARCHAR, month_start DATE, price DOUBLE, rain_pct_lag1 DOUBLE, ndvi_pct_lag1 DOUBLE)""")
    con.executemany("INSERT INTO mart_price_climate VALUES (?,?,?,?,?,?,?,?)", rows)
    return con


def test_hand_checked_rise_and_flag():
    con = make([
        ("Kwale", "Maize", "KG", "Retail", "2020-01-01", 50.0, 90.0, 95.0),
        ("Kwale", "Maize", "KG", "Retail", "2020-04-01", 60.0, 70.0, 95.0),   # +20%, dry rain -> flagged
        ("Garissa", "Maize", "KG", "Retail", "2020-01-01", 50.0, 90.0, 95.0),
        ("Garissa", "Maize", "KG", "Retail", "2020-04-01", 60.0, 100.0, 100.0),  # +20%, wet -> not flagged
        ("Isiolo", "Maize", "KG", "Retail", "2020-01-01", 50.0, 70.0, 70.0),
        ("Isiolo", "Maize", "KG", "Retail", "2020-04-01", 51.0, 70.0, 70.0),   # +2%, dry -> not flagged
    ])
    assert build_risk_table(con, min_obs=1) == 3
    got = {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT county_name, rise_pct, flagged FROM mart_county_price_risk").fetchall()}
    assert got["Kwale"] == (20.0, True)
    assert got["Garissa"] == (20.0, False)
    assert got["Isiolo"] == (2.0, False)


def test_county_without_history_is_excluded_not_invented():
    con = make([("Kwale", "Maize", "KG", "Retail", "2020-04-01", 60.0, 70.0, 70.0)])
    assert build_risk_table(con, min_obs=1) == 0


def test_wholesale_rows_ignored_and_missing_county_ignored():
    con = make([
        ("Kwale", "Maize", "KG", "Wholesale", "2020-01-01", 50.0, 70.0, 70.0),
        ("Kwale", "Maize", "KG", "Wholesale", "2020-04-01", 90.0, 70.0, 70.0),
        (None, "Maize", "KG", "Retail", "2020-01-01", 50.0, 70.0, 70.0),
        (None, "Maize", "KG", "Retail", "2020-04-01", 90.0, 70.0, 70.0),
    ])
    assert build_risk_table(con, min_obs=1) == 0


def test_stale_series_and_thin_series_are_excluded():
    rows = [
        ("Kwale", "Maize", "KG", "Retail", "2020-01-01", 50.0, 70.0, 70.0),
        ("Kwale", "Maize", "KG", "Retail", "2020-04-01", 60.0, 70.0, 70.0),
        ("Garissa", "Kale", "KG", "Retail", "2019-01-01", 50.0, 70.0, 70.0),  # last reported long ago
        ("Garissa", "Kale", "KG", "Retail", "2019-04-01", 90.0, 70.0, 70.0),
    ]
    con = make(rows)
    assert build_risk_table(con, min_obs=1) == 1  # Garissa Kale is stale: excluded
    assert con.execute("SELECT county_name FROM mart_county_price_risk").fetchall() == [("Kwale",)]
    assert build_risk_table(con, min_obs=2) == 0  # one observation in the latest month is too thin
