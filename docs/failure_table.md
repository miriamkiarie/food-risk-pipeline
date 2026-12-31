# Failure table: what breaks, what the pipeline does, what you do

| Failure | Detected by | Pipeline behaviour | Your action |
|---|---|---|---|
| A raw file changed after registration | manifest hash mismatch | `verify` reports the file | Find out why; re-register only if the change is intended |
| A source is late | `freshness_report` (limit 35 days default) | status stale or unknown, shown in Dagster | Re-download; note the gap in the report |
| NASA POWER blocks or rate-limits | HTTP 429 or repeated failures | Backoff, then circuit breaker stops after 4 failures; finished chunks kept | Wait, rerun; it skips finished chunks |
| Price file changes units or columns | contract or integrity check | Batch stops at the quality gate; risk table is not built | Fix the mapping, rerun |
| Duplicate or orphan rows in the warehouse | 24 integrity checks | Gate stops; `ops_run_log` status `failed` | Read the failed check name; fix the source rule |
| Market has no county match | coverage metric | Row kept, county empty, reported as a number | Add a verified override or check boundary file |
| Bad event (negative price, bad date) | stream contract | Quarantined with reason; others continue | Inspect `ops_quarantine` |
| Same event delivered twice | primary key on `event_id` | Skipped, counted as duplicate | None |
| Consumer crashes mid-batch | offset not committed | Batch is redelivered; duplicates skipped | Restart |
| Corrupt line in queue | JSON parse | Quarantined, rest of batch loads | Find the producer bug |
| Risk rule is wrong or stale | none automatic yet | Table says "rule baseline, not validated" | Backtest against held-out months before trusting it |
| Cloud job fails | scheduler status | No new tables; old tables stay | Read the run log; rerun |
| Cloud bill grows | AWS budget alert | Email at threshold | Stop the schedule; check storage |

Not covered yet: partial writes to S3 (use write-temp-then-rename), schema drift detection beyond named columns, alert delivery (email or Slack).
