# Food Risk Pipeline (Kenya)

[![ci](https://github.com/miriamkiarie/food-risk-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/miriamkiarie/food-risk-pipeline/actions/workflows/ci.yml)

**Question:** which counties may see staple food price rises next, given recent prices, rainfall and vegetation?

**The result in one line:** of 24 price series recent enough to judge, 4 are flagged, all in Turkana: sorghum, dry beans, milk and rice are
up 10% to 26% in three months after a September with 57.5% of its usual rain (WFP prices to October 2026).

**What it shows I can do:** bring four public sources into one star schema, stop the run when a check fails, handle a stream
without loading anything twice, and say clearly what is real and what is simulated.

```mermaid
flowchart LR
  A[WFP prices<br/>HDX rainfall and NDVI<br/>CHIRPS, NASA POWER] --> M[Fingerprint + freshness]
  M --> W[(Star schema<br/>in DuckDB)]
  W --> G{24 checks pass?}
  G -- no --> X[Stop. No risk table]
  G -- yes --> R[County price-risk table]
  D[SIMULATED price reports] --> Q[Queue] --> V{Valid?}
  V -- no --> QU[Quarantine + reason]
  V -- yes, new --> S[Stream table]
```

| Read this | To find out |
|---|---|
| [docs/adr/](docs/adr/) | Why DuckDB, why the run stops on a failed check, why a file queue before Kafka, why Dagster, why a simple rule before a model |
| [docs/architecture.md](docs/architecture.md) | How the parts fit together |
| [docs/failure_table.md](docs/failure_table.md) | What can break and what happens then |

## Run it
    make setup && make test && make batch && make stream     (details: docs/local_runbook.md)
    make ui                                                  (Dagster at http://localhost:3000)

## What is real and what is simulated
- Batch pipeline: **real** WFP prices, HDX rainfall and NDVI, CHIRPS anomalies (the files are not in git; WFP prices are CC BY-IGO on [HDX](https://data.humdata.org/dataset/wfp-food-prices-for-kenya)).
- Stream: **SIMULATED** price reports. Every row has `source = 'SIMULATED'`. They never feed the risk table.
- Risk table: a **rule baseline** with assumed thresholds, descriptive only. It is not a forecast and has not been validated.
- Cloud: code and stubbed tests exist; not yet run on AWS (`docs/cloud_runbook.md`).

## Checked (31 December 2026)
56 tests, ruff and bandit clean, hash-pinned lock files. Run on the real files: 24 of 24 integrity checks passed; risk table has 24 current series, 4 flagged (all Turkana: September rainfall 57.5 percent of average, prices up 10 to 26 percent over 3 months).

## How changes get shipped (CI/CD)

```mermaid
flowchart LR
  P[Push] --> C[Style, security scan,<br/>tests, known-vulnerability check]
  C -- all pass --> B[Build the image]
  B --> T[Start it and try it]
  T -- main branch only --> R[(Image store,<br/>tagged with the commit)]
  C -- any fail --> X[Stop]
  T -- fail --> X
```

The steps are in [.github/workflows/ci.yml](.github/workflows/ci.yml). The trial run processes 200 SIMULATED price reports inside the image, then calls the AWS Lambda handler and checks that it stops with a clear message, because no storage bucket is set.
The image that was tried is the one that gets published, as `ghcr.io/miriamkiarie/food-risk-pipeline`, tagged `latest` and `sha-` plus the first
12 characters of the commit. To go back to an older version, run the older tag. It has not been run on AWS.

This image is for AWS Lambda, which only reads from Amazon's own image store (ECR), so using it there needs one more copy step: [docs/cloud_runbook.md](docs/cloud_runbook.md).

## Known limits
- Freshness uses file modification time; a better check reads the newest data date.
- Some rainfall percentages look extreme (Garissa 470 percent): check the HDX file for preliminary values before relying on them.
- Market-to-county uses names and 10 unverified overrides until the boundary check is run.
- Single FileQueue consumer; no Redpanda adapter yet.
- The Dagster UI has not been run yet. The Lambda image is built and tried on GitHub, but has never run on AWS.
