CREATE OR REPLACE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key,
       d AS full_date,
       year(d) AS year,
       month(d) AS month,
       CAST(date_trunc('month', d) AS DATE) AS month_start,
       CASE WHEN day(d) <= 10 THEN 1 WHEN day(d) <= 20 THEN 2 ELSE 3 END AS dekad,
       (month(d) - 1) * 3 + CASE WHEN day(d) <= 10 THEN 1 WHEN day(d) <= 20 THEN 2 ELSE 3 END AS dekad_of_year,
       CASE WHEN month(d) IN (3, 4, 5) THEN 'marmay'
            WHEN month(d) IN (10, 11, 12) THEN 'octdec' ELSE 'other' END AS season
FROM (SELECT CAST(unnest(generate_series(DATE '1981-01-01', DATE '2026-12-31', INTERVAL 1 DAY)) AS DATE) AS d);

CREATE OR REPLACE TABLE dim_county AS
SELECT DISTINCT ADM_PCODE AS county_pcode, ADM_REF AS county_name
FROM stg_anomaly
WHERE alpha_3 = 'KEN' AND ADM_LEVEL = 1;

CREATE OR REPLACE TABLE dim_adm_unit AS
SELECT unit_pcode, adm_level,
       CASE WHEN adm_level = 1 THEN unit_pcode ELSE substr(unit_pcode, 1, 5) END AS county_pcode
FROM (
  SELECT DISTINCT PCODE AS unit_pcode, adm_level FROM stg_rainfall
  UNION
  SELECT DISTINCT PCODE, adm_level FROM stg_ndvi
);

CREATE OR REPLACE TABLE dim_commodity AS
SELECT commodity_id, ANY_VALUE(commodity) AS commodity, ANY_VALUE(category) AS category
FROM stg_wfp GROUP BY commodity_id;

CREATE OR REPLACE TABLE dim_market AS
WITH m AS (
  SELECT market_id, ANY_VALUE(market) AS market, ANY_VALUE(admin1) AS admin1_wfp,
         ANY_VALUE(admin2) AS admin2_wfp, ANY_VALUE(latitude) AS latitude, ANY_VALUE(longitude) AS longitude
  FROM stg_wfp GROUP BY market_id
)
SELECT row_number() OVER (ORDER BY m.market_id) AS market_key,
       m.market_id, m.market, m.admin1_wfp, m.admin2_wfp, m.latitude, m.longitude,
       coalesce(c_mkt.county_pcode, c_exact.county_pcode, c_adm2.county_pcode) AS county_pcode,
       CASE WHEN c_mkt.county_pcode IS NOT NULL THEN 'manual_override_market'
            WHEN c_exact.county_pcode IS NOT NULL THEN 'exact_name'
            WHEN c_adm2.county_pcode IS NOT NULL THEN 'manual_override_district'
            ELSE 'unmatched' END AS county_match_method
FROM m
LEFT JOIN dim_county c_exact ON c_exact.county_name = m.admin2_wfp
LEFT JOIN stg_overrides o_mkt ON o_mkt.kind = 'market' AND o_mkt.key = m.market
LEFT JOIN dim_county c_mkt ON c_mkt.county_name = o_mkt.county_name
LEFT JOIN stg_overrides o_adm ON o_adm.kind = 'admin2' AND o_adm.key = m.admin2_wfp
LEFT JOIN dim_county c_adm2 ON c_adm2.county_name = o_adm.county_name;
