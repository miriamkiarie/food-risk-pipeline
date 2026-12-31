# Use Dagster assets for orchestration

Status: accepted (2026-12-16)

Assets describe tables, not just tasks, which matches warehouse thinking; has a local UI; materialize works in tests. Rejected: cron plus scripts (no visibility), Airflow (heavier setup). Consequence: Dagster is a large dependency; the logic stays in plain functions so it can be swapped.
