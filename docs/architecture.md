# Architecture

Question the pipeline serves: **which Kenyan counties may see staple food price rises next, given recent prices, rainfall and vegetation?**

```mermaid
flowchart LR
  subgraph Sources
    A[WFP prices CSV]:::real
    B[CHIRPS rainfall and NDVI CSV]:::real
    C[NASA POWER API]:::real
    D[Market price reports]:::sim
  end
  A & B & C --> M[Manifest: SHA-256 of each raw file]
  M --> F[Freshness check]
  F --> W[Stage and build star schema in DuckDB]
  W --> G{Integrity checks pass?}
  G -- no --> X[STOP: run log status failed, no risk table]
  G -- yes --> R[mart_county_price_risk]
  D --> Q[(FileQueue: append-only log + offset)]
  Q --> V[Validate with contract]
  V -- bad --> QU[ops_quarantine with reason]
  V -- good, new event_id --> S[stream_price_events]
  R --> DASH[Dashboard / table for readers]
  S --> DASH
  W & V --> LOG[ops_run_log]
  classDef real fill:#e6f2f4,stroke:#0F4C5C;
  classDef sim fill:#fdebdc,stroke:#C2410C,stroke-dasharray: 4 3;
```
Dashed orange = SIMULATED. It is labelled `source = 'SIMULATED'` in every row and must never appear as real on a dashboard.

## Layers
| Layer | Code | Tables |
|---|---|---|
| Raw | `data/raw/` (read-only, hashed) | none (files) |
| Staging | `agri.warehouse.stage` | `stg_*` views |
| Warehouse (star) | `sql/01_dimensions.sql`, `02_facts.sql` | `dim_*`, `fact_*` |
| Marts | `sql/03_marts.sql`, `foodrisk/serve/risk.py` | `mart_*` |
| Stream | `foodrisk/stream/` | `stream_price_events` |
| Operations | `foodrisk/quality/runlog.py` | `ops_run_log`, `ops_quarantine` |

## Where each skill lives
ETL: `pipeline.run_batch`. Warehouse design: `sql/` and `docs/02_schema.md`. Streaming: `stream/`. Data quality: `quality/` and the integrity checks. Cloud: `docs/cloud_runbook.md`.
