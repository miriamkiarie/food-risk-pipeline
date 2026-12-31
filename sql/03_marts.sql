CREATE OR REPLACE TABLE mart_county_month AS
SELECT r.county_pcode, d.month_start,
       COUNT(*) AS n_dekads_rain,
       SUM(r.rfh) AS rain_mm, SUM(r.rfh_avg) AS rain_avg_mm,
       CASE WHEN SUM(r.rfh_avg) > 0 THEN SUM(r.rfh) / SUM(r.rfh_avg) * 100 END AS rain_pct_of_avg,
       COUNT(*) = 3 AS rain_complete
FROM fact_rainfall_county_dekad r JOIN dim_date d USING (date_key)
GROUP BY r.county_pcode, d.month_start;

CREATE OR REPLACE TABLE mart_county_month_ndvi AS
SELECT n.county_pcode, d.month_start, COUNT(*) AS n_dekads_ndvi,
       AVG(n.vim) AS ndvi, AVG(n.vim_avg) AS ndvi_avg,
       CASE WHEN AVG(n.vim_avg) > 0 THEN AVG(n.vim) / AVG(n.vim_avg) * 100 END AS ndvi_pct_of_avg,
       COUNT(*) = 3 AS ndvi_complete
FROM fact_ndvi_county_dekad n JOIN dim_date d USING (date_key)
GROUP BY n.county_pcode, d.month_start;

-- One row per price observation with climate for the same month and 1 to 3 months earlier.
-- Incomplete months (fewer than 3 dekads) are NULL, never partial sums.
CREATE OR REPLACE TABLE mart_price_climate AS
SELECT m.market, c.county_name, k.commodity, p.unit, p.pricetype, d.month_start,
       p.price, p.usdprice, m.county_match_method,
       CASE WHEN r0.rain_complete THEN r0.rain_pct_of_avg END AS rain_pct_m0,
       CASE WHEN r1.rain_complete THEN r1.rain_pct_of_avg END AS rain_pct_lag1,
       CASE WHEN r2.rain_complete THEN r2.rain_pct_of_avg END AS rain_pct_lag2,
       CASE WHEN r3.rain_complete THEN r3.rain_pct_of_avg END AS rain_pct_lag3,
       CASE WHEN n0.ndvi_complete THEN n0.ndvi_pct_of_avg END AS ndvi_pct_m0,
       CASE WHEN n1.ndvi_complete THEN n1.ndvi_pct_of_avg END AS ndvi_pct_lag1
FROM fact_price p
JOIN dim_date d USING (date_key)
JOIN dim_market m USING (market_key)
JOIN dim_commodity k USING (commodity_id)
LEFT JOIN dim_county c ON c.county_pcode = m.county_pcode
LEFT JOIN mart_county_month r0 ON r0.county_pcode = m.county_pcode AND r0.month_start = d.month_start
LEFT JOIN mart_county_month r1 ON r1.county_pcode = m.county_pcode AND r1.month_start = d.month_start - INTERVAL 1 MONTH
LEFT JOIN mart_county_month r2 ON r2.county_pcode = m.county_pcode AND r2.month_start = d.month_start - INTERVAL 2 MONTH
LEFT JOIN mart_county_month r3 ON r3.county_pcode = m.county_pcode AND r3.month_start = d.month_start - INTERVAL 3 MONTH
LEFT JOIN mart_county_month_ndvi n0 ON n0.county_pcode = m.county_pcode AND n0.month_start = d.month_start
LEFT JOIN mart_county_month_ndvi n1 ON n1.county_pcode = m.county_pcode AND n1.month_start = d.month_start - INTERVAL 1 MONTH;
