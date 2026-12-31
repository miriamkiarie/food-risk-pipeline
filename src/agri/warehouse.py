"""Build the star schema in DuckDB from the source files, then check it.

Order: stage the raw files as views, run sql/*.sql (dimensions, facts, marts), run the checks.
Only the relation API and bound parameters are used to read files: no file path is ever pasted
into SQL text.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from agri.manifest import build_manifest
from agri.power import parse_power_csv

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def stage(con: duckdb.DuckDBPyConnection, cfg: dict, root: Path) -> dict[str, bool]:
    """Create stg_* views. Returns which optional sources were present."""
    raw = root / cfg["raw_dir"]
    views = {
        "stg_wfp": raw / cfg["files"]["wfp_prices"],
        "stg_rainfall": raw / cfg["files"]["rainfall"],
        "stg_ndvi": raw / cfg["files"]["ndvi"],
        "stg_anomaly": raw / cfg["files"]["county_anomaly"],
        "stg_overrides": root / cfg["seeds"]["overrides"],
        "stg_seasons": root / cfg["seeds"]["seasons"],
    }
    for name, path in views.items():
        if not path.exists():
            raise FileNotFoundError(f"missing source for {name}: {path}")
        con.read_csv(str(path), header=True).create_view(name, replace=True)
    present = {"power": False}
    power = cfg["files"].get("power_csv")
    if power and (raw / power).exists():
        df = parse_power_csv((raw / power).read_text(encoding="utf-8"))
        con.register("stg_power", df)
        present["power"] = True
    return present


def run_sql_files(con: duckdb.DuckDBPyConnection, power_present: bool) -> None:
    for path in sorted(SQL_DIR.glob("*.sql")):
        for statement in path.read_text(encoding="utf-8").split(";\n"):
            if statement.strip():
                con.execute(statement)
    if power_present:
        con.execute(
            """CREATE OR REPLACE TABLE dim_grid AS
               SELECT row_number() OVER (ORDER BY LAT, LON) AS grid_key, LAT AS lat, LON AS lon
               FROM (SELECT DISTINCT LAT, LON FROM stg_power)"""
        )
        con.execute(
            """CREATE OR REPLACE TABLE fact_power_daily AS
               SELECT g.grid_key,
                      CAST(strftime(strptime(CAST(p.YEAR * 1000 + p.DOY AS VARCHAR), '%Y%j'), '%Y%m%d') AS INTEGER) AS date_key,
                      p.PRECTOTCORR AS precip_mm_day
               FROM stg_power p JOIN dim_grid g ON g.lat = p.LAT AND g.lon = p.LON"""  # noqa: E501
        )


def load_provenance(con: duckdb.DuckDBPyConnection, cfg: dict, root: Path) -> None:
    """dim_source: every raw file with its checksum, so any number can be traced to a file."""
    manifest = build_manifest(root / cfg["raw_dir"])
    rows = [(name, digest, size) for name, (digest, size) in sorted(manifest.items())]
    con.execute("CREATE OR REPLACE TABLE dim_source (file VARCHAR, sha256 VARCHAR, bytes BIGINT)")
    if rows:
        con.executemany("INSERT INTO dim_source VALUES (?, ?, ?)", rows)


def build(cfg: dict, root: Path = Path("."), memory: bool = False) -> duckdb.DuckDBPyConnection:
    path = ":memory:" if memory else str(root / cfg["warehouse_path"])
    if not memory:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(path)
    present = stage(con, cfg, root)
    run_sql_files(con, present["power"])
    load_provenance(con, cfg, root)
    return con


def _one(con, sql: str):
    return con.execute(sql).fetchone()[0]


def _dups(table: str, cols: str) -> str:
    # table and column names are constants defined in this file, never user input
    return f"SELECT COUNT(*) FROM (SELECT {cols} FROM {table} GROUP BY {cols} HAVING COUNT(*) > 1)"  # noqa: S608  # nosec B608


def _orphans(child: str, col: str, parent: str, pcol: str) -> str:
    return (
        f"SELECT COUNT(*) FROM {child} c WHERE c.{col} IS NOT NULL "  # noqa: S608  # nosec B608
        f"AND c.{col} NOT IN (SELECT {pcol} FROM {parent})"
    )


KEY_CHECKS = [
    ("dim_date key unique", _dups("dim_date", "date_key")),
    ("dim_county key unique", _dups("dim_county", "county_pcode")),
    ("dim_adm_unit key unique", _dups("dim_adm_unit", "unit_pcode")),
    ("dim_commodity key unique", _dups("dim_commodity", "commodity_id")),
    ("dim_market key unique", _dups("dim_market", "market_key")),
    ("dim_market natural key unique", _dups("dim_market", "market_id")),
    (
        "fact_price grain unique",
        _dups("fact_price", "date_key, market_key, commodity_id, unit, pricetype"),
    ),
    (
        "fact_rainfall_unit_dekad grain unique",
        _dups("fact_rainfall_unit_dekad", "unit_pcode, date_key"),
    ),
    ("fact_ndvi_unit_dekad grain unique", _dups("fact_ndvi_unit_dekad", "unit_pcode, date_key")),
    (
        "fact_rainfall_county_dekad grain unique",
        _dups("fact_rainfall_county_dekad", "county_pcode, date_key"),
    ),
    (
        "fact_county_season_anomaly grain unique",
        _dups("fact_county_season_anomaly", "county_pcode, season"),
    ),
    ("FK fact_price.date_key", _orphans("fact_price", "date_key", "dim_date", "date_key")),
    ("FK fact_price.market_key", _orphans("fact_price", "market_key", "dim_market", "market_key")),
    (
        "FK fact_price.commodity_id",
        _orphans("fact_price", "commodity_id", "dim_commodity", "commodity_id"),
    ),
    (
        "FK dim_market.county_pcode",
        _orphans("dim_market", "county_pcode", "dim_county", "county_pcode"),
    ),
    (
        "FK dim_adm_unit.county_pcode",
        _orphans("dim_adm_unit", "county_pcode", "dim_county", "county_pcode"),
    ),
    (
        "FK rainfall unit",
        _orphans("fact_rainfall_unit_dekad", "unit_pcode", "dim_adm_unit", "unit_pcode"),
    ),
    ("FK ndvi unit", _orphans("fact_ndvi_unit_dekad", "unit_pcode", "dim_adm_unit", "unit_pcode")),
    ("FK rainfall date", _orphans("fact_rainfall_unit_dekad", "date_key", "dim_date", "date_key")),
    (
        "FK anomaly county",
        _orphans("fact_county_season_anomaly", "county_pcode", "dim_county", "county_pcode"),
    ),
    ("prices are positive", "SELECT COUNT(*) FROM fact_price WHERE price <= 0 OR usdprice <= 0"),
    (
        "county rainfall within unit range",
        "SELECT COUNT(*) FROM fact_rainfall_county_dekad c JOIN (SELECT u.county_pcode, f.date_key, "  # noqa: E501
        "MIN(f.rfh) lo, MAX(f.rfh) hi FROM fact_rainfall_unit_dekad f JOIN dim_adm_unit u "
        "ON u.unit_pcode = f.unit_pcode GROUP BY 1, 2) r USING (county_pcode, date_key) "
        "WHERE c.rfh < r.lo - 1e-9 OR c.rfh > r.hi + 1e-9",
    ),
    (
        "at most 3 dekads per county-month",
        "SELECT COUNT(*) FROM mart_county_month WHERE n_dekads_rain > 3",
    ),
    (
        "mart keeps one row per price",
        "SELECT (SELECT COUNT(*) FROM mart_price_climate) - (SELECT COUNT(*) FROM fact_price)",
    ),
]

COVERAGE = [
    (
        "markets matched to a county",
        "SELECT round(100.0 * COUNT(county_pcode) / COUNT(*), 1) FROM dim_market",
    ),
    (
        "markets matched by exact name",
        "SELECT round(100.0 * COUNT(*) FILTER (WHERE county_match_method = 'exact_name') / COUNT(*), 1) FROM dim_market",  # noqa: E501
    ),
    (
        "markets using an UNVERIFIED manual override",
        "SELECT COUNT(*) FROM dim_market WHERE county_match_method LIKE 'manual%'",
    ),
    (
        "counties with any rainfall data",
        "SELECT COUNT(DISTINCT county_pcode) FROM fact_rainfall_county_dekad",
    ),
    (
        "counties with any NDVI data",
        "SELECT COUNT(DISTINCT county_pcode) FROM fact_ndvi_county_dekad",
    ),
    ("counties in the dimension", "SELECT COUNT(*) FROM dim_county"),
    (
        "price rows with same-month rainfall (%)",
        "SELECT round(100.0 * COUNT(rain_pct_m0) / COUNT(*), 1) FROM mart_price_climate",
    ),
    (
        "price rows with rainfall lag 3 (%)",
        "SELECT round(100.0 * COUNT(rain_pct_lag3) / COUNT(*), 1) FROM mart_price_climate",
    ),
    (
        "price rows with same-month NDVI (%)",
        "SELECT round(100.0 * COUNT(ndvi_pct_m0) / COUNT(*), 1) FROM mart_price_climate",
    ),
    (
        "price rows with no county at all (%)",
        "SELECT round(100.0 * COUNT(*) FILTER (WHERE county_name IS NULL) / COUNT(*), 1) FROM mart_price_climate",  # noqa: E501
    ),
]


def run_checks(con: duckdb.DuckDBPyConnection) -> tuple[list[dict], list[dict]]:
    """Returns (errors-must-be-zero checks, coverage numbers to read)."""
    checks = []
    for name, sql in KEY_CHECKS:
        v = _one(con, sql)
        checks.append({"check": name, "violations": int(v), "passed": int(v) == 0})
    coverage = [{"metric": name, "value": _one(con, sql)} for name, sql in COVERAGE]
    return checks, coverage
