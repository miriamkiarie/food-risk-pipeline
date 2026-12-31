# Stop the pipeline when integrity checks fail

Status: accepted (2026-12-16)

A wrong table that looks fine is worse than no table. The batch raises QualityGateError, writes a failed row to ops_run_log and builds nothing downstream. Rejected: warn and continue (bad numbers reach readers). Consequence: a failing check blocks everything, so checks must be precise.
