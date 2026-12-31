"""County price-risk table. This is a transparent RULE BASELINE, not a trained or validated model.

For each county, commodity and unit, compare the latest monthly mean retail price with the mean 3 months
earlier. A county is flagged when the rise is at least `rise_pct` AND last month's rainfall or vegetation
was below `dry_pct` of average. Series not reported in the last `max_stale_months` months, or with fewer
than `min_obs` price observations in the latest month, are excluded (one price is noise).
Thresholds are assumptions. A trained model must beat this baseline on held-out later months first.
"""

from __future__ import annotations

import duckdb

SQL = """
WITH monthly AS (
  SELECT county_name, commodity, unit, month_start, avg(price) AS price, count(*) AS n_obs,
         avg(rain_pct_lag1) AS rain_lag1, avg(ndvi_pct_lag1) AS ndvi_lag1
  FROM mart_price_climate
  WHERE county_name IS NOT NULL AND pricetype = 'Retail'
  GROUP BY ALL
), latest AS (
  SELECT *, max(month_start) OVER (PARTITION BY county_name, commodity, unit) AS last_month
  FROM monthly
), cur AS (
  -- only series that are still being reported: latest month within ? months of the newest month overall
  SELECT * FROM latest
  WHERE month_start = last_month
    AND month_start >= (SELECT max(month_start) FROM monthly) - to_months(CAST(? AS INTEGER))
    AND n_obs >= ?
)
SELECT c.county_name, c.commodity, c.unit, c.month_start AS latest_month,
       c.price AS latest_price, p.price AS price_3m_earlier,
       round(100.0 * (c.price - p.price) / p.price, 1) AS rise_pct,
       c.n_obs AS n_obs_latest, round(c.rain_lag1, 1) AS rain_pct_lag1, round(c.ndvi_lag1, 1) AS ndvi_pct_lag1,
       (100.0 * (c.price - p.price) / p.price >= ?) AND (coalesce(c.rain_lag1, 100) < ? OR coalesce(c.ndvi_lag1, 100) < ?) AS flagged
FROM cur c JOIN monthly p
  ON p.county_name = c.county_name AND p.commodity = c.commodity AND p.unit = c.unit
 AND p.month_start = c.month_start - INTERVAL 3 MONTH
WHERE p.price > 0
ORDER BY rise_pct DESC
"""  # noqa: E501


def build_risk_table(con: duckdb.DuckDBPyConnection, rise_pct: float = 10.0, dry_pct: float = 80.0,
                     max_stale_months: int = 2, min_obs: int = 2) -> int:
    """Create table mart_county_price_risk. Thresholds are bound parameters, never pasted into SQL."""
    rel = con.execute(SQL, [max_stale_months, min_obs, rise_pct, dry_pct, dry_pct]).fetch_df()
    con.register("_risk_df", rel)
    con.execute("CREATE OR REPLACE TABLE mart_county_price_risk AS SELECT * FROM _risk_df")
    con.unregister("_risk_df")
    return len(rel)
