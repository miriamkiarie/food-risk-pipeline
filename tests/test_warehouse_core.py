import json
from pathlib import Path

import pandas as pd
import pytest

from agri.geo_check import check_markets, norm
from agri.warehouse import build, run_checks

SEEDS = Path(__file__).resolve().parents[1] / "seeds"
WFP_COLS = [
    "date",
    "admin1",
    "admin2",
    "market",
    "market_id",
    "latitude",
    "longitude",
    "category",
    "commodity",
    "commodity_id",
    "unit",
    "priceflag",
    "pricetype",
    "currency",
    "price",
    "usdprice",
]


def wfp_row(date, admin2, market, mid, price=50.0, lat=-4.0, lon=39.0):
    return [
        date,
        "X",
        admin2,
        market,
        mid,
        lat,
        lon,
        "cereals",
        "Maize",
        10,
        "KG",
        "actual",
        "Retail",
        "KES",
        price,
        price / 100,
    ]


def dekads(pcode, adm_level, month, rfh, avg, n, version="final"):
    return [
        [
            f"2020-{month:02d}-{d:02d}",
            adm_level,
            1,
            pcode,
            n,
            rfh,
            avg,
            rfh,
            avg,
            rfh,
            avg,
            100,
            100,
            100,
            version,
        ]
        for d in (1, 11, 21)
    ]


RAIN_COLS = [
    "date",
    "adm_level",
    "adm_id",
    "PCODE",
    "n_pixels",
    "rfh",
    "rfh_avg",
    "r1h",
    "r1h_avg",
    "r3h",
    "r3h_avg",
    "rfq",
    "r1q",
    "r3q",
    "version",
]


@pytest.fixture
def cfg_root(tmp_path):
    raw = tmp_path / "data/raw"
    for d in ("wfp", "hdx", "chirps"):
        (raw / d).mkdir(parents=True)
    pd.DataFrame(
        [
            wfp_row("2020-02-15", "Kwale", "MktA", 1),
            wfp_row("2020-03-15", "Kwale", "MktA", 1, 55.0),
            wfp_row("2020-02-15", "Ijara", "MktB", 2),
            wfp_row("2020-02-15", None, "Hola (Tana River)", 3, lat=None, lon=None),
            wfp_row("2020-02-15", "Atlantis", "MktD", 4),
        ],
        columns=WFP_COLS,
    ).to_csv(raw / "wfp/wfp.csv", index=False)
    rain = (
        dekads("KE002010", 2, 1, 5.0, 5.0, 100)
        + dekads("KE002011", 2, 1, 5.0, 5.0, 300)
        + dekads("KE002010", 2, 2, 10.0, 8.0, 100)
        + dekads("KE002011", 2, 2, 20.0, 16.0, 300)
        + dekads("KE004", 1, 2, 7.0, 7.0, 50)
        + dekads("KE002010", 2, 3, 10.0, 8.0, 100)[:2]
        + dekads("KE002011", 2, 3, 20.0, 16.0, 300)[:2]
    )
    rain.append(["2020-02-01", 2, 1, "KE002010", 100, 999.0, 8.0, 0, 0, 0, 0, 0, 0, 0, "prelim"])
    pd.DataFrame(rain, columns=RAIN_COLS).to_csv(raw / "hdx/rain.csv", index=False)
    ndvi = [
        [f"2020-02-{d:02d}", 2, 1, p, n, v, 0.4, 100]
        for d in (1, 11, 21)
        for p, n, v in (("KE002010", 100, 0.5), ("KE002011", 300, 0.3))
    ]
    pd.DataFrame(
        ndvi, columns=["date", "adm_level", "adm_id", "PCODE", "n_pixels", "vim", "vim_avg", "viq"]
    ).to_csv(raw / "hdx/ndvi.csv", index=False)
    pd.DataFrame(
        [
            ["KEN", 1, "KE002", "Kwale", "marmay", 10.0, -5.0, 30.0],
            ["KEN", 1, "KE007", "Garissa", "marmay", 1.0, 0.0, 2.0],
            ["KEN", 1, "KE004", "Tana River", "marmay", 2.0, 0.0, 3.0],
            ["ETH", 1, "ET01", "Tigray", "marmay", 9.0, 0.0, 9.0],
        ],
        columns=[
            "alpha_3",
            "ADM_LEVEL",
            "ADM_PCODE",
            "ADM_REF",
            "Season",
            "CHIRPS_mean",
            "CHIRPS_min",
            "CHIRPS_max",
        ],
    ).to_csv(raw / "chirps/anom.csv", index=False)
    (tmp_path / "seeds").mkdir()
    for f in ("market_county_overrides.csv", "chirps_seasons.csv"):
        (tmp_path / "seeds" / f).write_text((SEEDS / f).read_text())
    cfg = {
        "raw_dir": "data/raw",
        "warehouse_path": "x.duckdb",
        "reports_dir": "reports",
        "files": {
            "wfp_prices": "wfp/wfp.csv",
            "rainfall": "hdx/rain.csv",
            "ndvi": "hdx/ndvi.csv",
            "county_anomaly": "chirps/anom.csv",
        },
        "seeds": {
            "overrides": "seeds/market_county_overrides.csv",
            "seasons": "seeds/chirps_seasons.csv",
        },
    }
    return cfg, tmp_path


@pytest.fixture
def con(cfg_root):
    cfg, root = cfg_root
    c = build(cfg, root, memory=True)
    yield c
    c.close()


def q(con, sql):
    return con.execute(sql).fetchall()


def test_only_kenya_counties_in_dimension(con):
    assert sorted(r[0] for r in q(con, "SELECT county_name FROM dim_county")) == [
        "Garissa",
        "Kwale",
        "Tana River",
    ]


def test_market_crosswalk_methods(con):
    got = {
        r[0]: (r[1], r[2])
        for r in q(con, "SELECT market, county_pcode, county_match_method FROM dim_market")
    }
    assert got["MktA"] == ("KE002", "exact_name")
    assert got["MktB"] == ("KE007", "manual_override_district")
    assert got["Hola (Tana River)"] == ("KE004", "manual_override_market")
    assert got["MktD"] == (None, "unmatched")


def test_county_rainfall_is_pixel_weighted_and_final_beats_prelim(con):
    rfh, avg, n_units = q(
        con,
        "SELECT rfh, rfh_avg, n_units FROM fact_rainfall_county_dekad "
        "WHERE county_pcode='KE002' AND date_key=20200201",
    )[0]
    assert (
        rfh == pytest.approx((10 * 100 + 20 * 300) / 400)
        and avg == pytest.approx(14.0)
        and n_units == 2
    )


def test_month_totals_ratio_and_completeness(con):
    feb = q(
        con,
        "SELECT rain_mm, rain_pct_of_avg, rain_complete FROM mart_county_month "
        "WHERE county_pcode='KE002' AND month_start='2020-02-01'",
    )[0]
    assert feb[0] == pytest.approx(52.5) and feb[1] == pytest.approx(125.0) and feb[2] is True
    mar = q(
        con,
        "SELECT n_dekads_rain, rain_complete FROM mart_county_month "
        "WHERE county_pcode='KE002' AND month_start='2020-03-01'",
    )[0]
    assert mar == (2, False)


def test_price_climate_mart_lags_and_incomplete_months_are_null(con):
    rows = {
        (r[0], str(r[1])): r[2:]
        for r in q(
            con,
            "SELECT market, month_start, rain_pct_m0, rain_pct_lag1, ndvi_pct_m0 "
            "FROM mart_price_climate",
        )
    }
    feb = rows[("MktA", "2020-02-01")]
    assert feb[0] == pytest.approx(125.0) and feb[1] == pytest.approx(
        100.0
    )  # January is the lag-1 month  # noqa: E501
    assert feb[2] == pytest.approx((0.5 * 100 + 0.3 * 300) / 400 / 0.4 * 100)
    mar = rows[("MktA", "2020-03-01")]
    assert mar[0] is None and mar[1] == pytest.approx(
        125.0
    )  # March incomplete, February is its lag


def test_every_price_row_survives_even_without_a_county(con):
    assert (
        q(con, "SELECT COUNT(*) FROM mart_price_climate")[0][0]
        == q(con, "SELECT COUNT(*) FROM fact_price")[0][0]
        == 5
    )
    m = q(con, "SELECT county_name, rain_pct_m0 FROM mart_price_climate WHERE market='MktD'")[0]
    assert m == (None, None)


def test_season_anomaly_gets_its_year_from_the_seed(con):
    assert q(con, "SELECT DISTINCT season_year FROM fact_county_season_anomaly") == [(2024,)]


def test_all_integrity_checks_pass_on_clean_data(con):
    checks, _ = run_checks(con)
    assert [c["check"] for c in checks if not c["passed"]] == []


def test_checks_catch_duplicates_and_orphans(con):
    con.execute("INSERT INTO fact_price SELECT * FROM fact_price LIMIT 1")
    con.execute("DELETE FROM dim_market WHERE market_key = 2")
    failed = {c["check"] for c in run_checks(con)[0] if not c["passed"]}
    assert "fact_price grain unique" in failed and "FK fact_price.market_key" in failed


def square(x0, x1):
    return {"type": "Polygon", "coordinates": [[[x0, 0], [x1, 0], [x1, 1], [x0, 1], [x0, 0]]]}


def test_geo_check_flags_a_market_in_the_wrong_county(tmp_path):
    gj = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"NAME": "Murang'a"}, "geometry": square(0, 1)},
            {"type": "Feature", "properties": {"NAME": "Kwale"}, "geometry": square(1, 2)},
        ],
    }
    p = tmp_path / "c.geojson"
    p.write_text(json.dumps(gj))
    from agri.geo_check import load_polygons

    polys = load_polygons(p, "NAME")
    mk = pd.DataFrame(
        {
            "market": ["a", "b", "c", "d"],
            "county_name": ["Muranga", "Muranga", "Kwale", "Kwale"],
            "latitude": [0.5, 0.5, None, 5.0],
            "longitude": [0.5, 1.5, None, 5.0],
        }
    )
    out = check_markets(mk, polys).set_index("market")["status"].to_dict()
    assert out == {
        "a": "agree",
        "b": "disagree",
        "c": "no_coordinates",
        "d": "outside_all_polygons",
    }
    assert norm("Tharaka-Nithi") == norm("Tharaka Nithi")
    with pytest.raises(KeyError):
        load_polygons(p, "WRONG")
