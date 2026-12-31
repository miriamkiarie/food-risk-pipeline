# Use DuckDB as the warehouse

Status: accepted (2026-12-16)

One analyst, data under a few GB, no server to run, reads S3 directly, SQL is portable. Rejected: Postgres (a server to operate for no gain at this size), BigQuery or Redshift (cost and setup). Consequence: single-writer; move to Postgres or a cloud warehouse if several processes must write.
