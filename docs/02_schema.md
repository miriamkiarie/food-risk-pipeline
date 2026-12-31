# Schema: how the files fit together

Built and checked on the real files (counts below are from that run). Rebuild any time with
`python scripts/run_pipeline.py batch`.

## The problem the schema solves

The files use three different geographic systems and two time grains, so they cannot be joined directly.

| Source | Place key | Time grain | Rows |
|---|---|---|---|
| WFP food prices | market (227), with old province and district names | monthly (mid-month) | 29,298 |
| HDX rainfall and NDVI | PCODE: 8 county-level units + 73 sub-county units (81) | dekad (10-day) | 133,731 and 71,037 |
| County season anomaly (CHIRPS) | county PCODE, 47 counties | one value per county per season | 94 (Kenya) |
| NASA POWER | grid point (0.5 by 0.625 degrees), 260 points | daily | 95,160 (one year so far) |
| World Bank RTFP | only the metadata file was supplied | monthly | not loaded |

## Conformed dimensions (shared by every fact)

- `dim_date`: one row per day 1981 to 2026, with month_start, dekad, dekad_of_year, season (marmay, octdec, other).
- `dim_county`: 47 counties with PCODE and name, taken from the anomaly file. This is the hub that joins prices to climate.
- `dim_adm_unit`: the 81 rainfall and NDVI units. Rule: a county-level unit is its own county; a sub-county unit belongs to the county named by the first 5 characters of its PCODE. The foreign-key check confirms all 81 units resolve to one of the 47 counties.
- `dim_market`: 227 markets, each with a county and the method used to find it: `exact_name`, `manual_override_district`, `manual_override_market` or `unmatched`.
- `dim_commodity`, `dim_grid`, `dim_source` (every raw file with its SHA-256).

## Facts and their grain

| Table | One row per | Key |
|---|---|---|
| fact_price | market, commodity, unit, price type, month | date_key, market_key, commodity_id, unit, pricetype |
| fact_rainfall_unit_dekad | rainfall unit and dekad (final beats prelim) | unit_pcode, date_key |
| fact_ndvi_unit_dekad | NDVI unit and dekad | unit_pcode, date_key |
| fact_rainfall_county_dekad | county and dekad: pixel-weighted mean of its units | county_pcode, date_key |
| fact_ndvi_county_dekad | county and dekad, same method | county_pcode, date_key |
| fact_county_season_anomaly | county and season | county_pcode, season |
| fact_power_daily | grid point and day | grid_key, date_key |

County aggregation uses pixel counts as weights and recomputes ratios from weighted sums. Percentages are never averaged.

## Marts (what you analyse)

- `mart_county_month`: monthly rainfall per county. A month counts only if all 3 dekads exist (`rain_complete`), otherwise the value is NULL, never a partial sum.
- `mart_price_climate`: one row per price, joined to its market's county, with rainfall percent of average for the same month and 1, 2 and 3 months earlier, and NDVI percent of average for the same month and 1 month earlier.

## Integration steps, in order

1. Choose the grain of each source, and write it down.
2. Choose the hub: counties. Everything else must reach a county.
3. Build crosswalks: PCODE prefix rule (rainfall units to counties) and market to county (by name, with a seed file of overrides).
4. Load facts at their native grain; make duplicates impossible (grain checks) and precedence explicit (final over prelim).
5. Aggregate to the grain of the question (county-month), with completeness rules.
6. Join prices to climate, keeping every price row even when there is no match.
7. Run the checks; read the coverage table.

## Known weak points (read these)

1. **Market to county is by name, not by location.** 95.6 percent matched exactly on the WFP district name; 10 markets use manual overrides in `seeds/market_county_overrides.csv` that are marked unverified. Download county boundaries as GeoJSON (HDX COD-AB or geoBoundaries), then use `agri.geo_check.check_markets` to list every market whose coordinates fall in a different county. Fix the seed and rebuild.
2. **Partial-county rainfall.** If the rainfall file holds only some sub-counties of a county, its county mean covers only those. The file does not say.
3. **Season year inferred.** The two CHIRPS rasters' periods (March to May 2024, October to December 2023) are inferred from their file names (`202430`, `202372`, read as year plus pentad). Confirm from the source page. The anomaly units (probably millimetres) are also unconfirmed.
4. **POWER is not yet linked to counties.** It is stored at grid level; assigning grid points to counties needs the same boundary file.
5. **RTFP is metadata only.** Download its CSV to add a second price source; it would become its own fact table, not be merged into fact_price.
6. **Association is not cause.** The mart supports lag analysis; it does not prove rainfall causes price changes.
