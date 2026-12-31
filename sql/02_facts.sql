CREATE OR REPLACE TABLE fact_price AS
SELECT CAST(strftime(CAST(p."date" AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
       m.market_key, p.commodity_id, p.unit, p.pricetype, p.priceflag, p.currency,
       p.price, p.usdprice
FROM stg_wfp p JOIN dim_market m ON m.market_id = p.market_id;

CREATE OR REPLACE TABLE fact_rainfall_unit_dekad AS
SELECT * EXCLUDE (rn) FROM (
  SELECT CAST(strftime(CAST("date" AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
         PCODE AS unit_pcode, adm_level, n_pixels, rfh, rfh_avg, r1h, r1h_avg, r3h, r3h_avg,
         rfq, r1q, r3q, version,
         row_number() OVER (PARTITION BY PCODE, "date"
                            ORDER BY CASE version WHEN 'final' THEN 0 ELSE 1 END) AS rn
  FROM stg_rainfall
) WHERE rn = 1;

CREATE OR REPLACE TABLE fact_ndvi_unit_dekad AS
SELECT CAST(strftime(CAST("date" AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
       PCODE AS unit_pcode, adm_level, n_pixels, vim, vim_avg, viq
FROM stg_ndvi;

-- County rainfall: pixel-weighted mean of the units inside each county. Ratios are recomputed
-- from the weighted sums; percentages are never averaged.
CREATE OR REPLACE TABLE fact_rainfall_county_dekad AS
SELECT u.county_pcode, f.date_key,
       SUM(f.rfh * f.n_pixels) / SUM(f.n_pixels) AS rfh,
       SUM(f.rfh_avg * f.n_pixels) / SUM(f.n_pixels) AS rfh_avg,
       SUM(f.n_pixels) AS n_pixels, COUNT(*) AS n_units
FROM fact_rainfall_unit_dekad f JOIN dim_adm_unit u ON u.unit_pcode = f.unit_pcode
WHERE f.rfh IS NOT NULL AND f.rfh_avg IS NOT NULL AND f.n_pixels > 0
GROUP BY u.county_pcode, f.date_key;

CREATE OR REPLACE TABLE fact_ndvi_county_dekad AS
SELECT u.county_pcode, f.date_key,
       SUM(f.vim * f.n_pixels) / SUM(f.n_pixels) AS vim,
       SUM(f.vim_avg * f.n_pixels) / SUM(f.n_pixels) AS vim_avg,
       SUM(f.n_pixels) AS n_pixels, COUNT(*) AS n_units
FROM fact_ndvi_unit_dekad f JOIN dim_adm_unit u ON u.unit_pcode = f.unit_pcode
WHERE f.vim IS NOT NULL AND f.vim_avg IS NOT NULL AND f.n_pixels > 0
GROUP BY u.county_pcode, f.date_key;

CREATE OR REPLACE TABLE fact_county_season_anomaly AS
SELECT a.ADM_PCODE AS county_pcode, a.Season AS season, s.season_year, s.source_file,
       a.CHIRPS_mean AS anomaly_mean, a.CHIRPS_min AS anomaly_min, a.CHIRPS_max AS anomaly_max
FROM stg_anomaly a LEFT JOIN stg_seasons s ON s.season = a.Season
WHERE a.alpha_3 = 'KEN' AND a.ADM_LEVEL = 1;
