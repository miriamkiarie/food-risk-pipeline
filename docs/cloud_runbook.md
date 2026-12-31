# Cloud runbook (AWS). Nothing here has been run on real AWS yet. Do it in this order.

**Goal:** raw files in S3 -> scheduled run -> serving tables (parquet) back in S3. Cost target: under a few dollars a month.

1. **Budget first.** AWS console, Billing, Budgets: create a monthly cost budget of 5 USD with an email alert at 80 percent. Do this before creating anything else.
2. **Protect the account.** Turn on MFA for the root user. Create an IAM user (or role) for the pipeline. Never use root keys. Never put keys in the repo.
3. **Bucket.** One S3 bucket, Block Public Access ON (default), versioning ON, name like `foodrisk-<random>`. Folders: `raw/`, `serve/`. Do NOT upload any data you may not host. Check each source's licence before storing or publishing anything.
4. **Least-privilege policy** for the pipeline: `s3:ListBucket` on the bucket, `s3:GetObject` on `raw/*`, `s3:PutObject` on `serve/*`. Nothing else.
5. **Practise locally first** with LocalStack or MinIO, or by running `tests/test_cloud.py` (uses a stub). If the stub passes, the logic is right; the AWS steps below are wiring.
6. **Package.** `docker build -t foodrisk .` (Dockerfile is for Lambda). Push to ECR, create a Lambda from the image: memory 2048 MB, timeout 10 min, ephemeral storage 2048 MB, env var `PIPELINE_BUCKET`.
7. **Schedule.** EventBridge Scheduler, weekly, target the Lambda (same cadence as `weekly_refresh` in Dagster).
8. **Verify.** Invoke once by hand. Check `serve/mart_county_price_risk.parquet` appears and `ops_run_log.parquet` shows `warehouse_build` ok. Read the CloudWatch log.
9. **Read results** from your laptop: DuckDB can `SELECT * FROM read_parquet('s3://bucket/serve/mart_county_price_risk.parquet')` after `INSTALL httpfs`.
10. **Write down** the monthly cost after one week, and screenshot the budget page for the README.

Known limits: the whole warehouse is rebuilt each run (fine at this size); Lambda has a 15 minute cap; the DuckDB file itself is not stored in S3, only the serving tables.
