"""Operational tables: what ran, how many rows, what was rejected. Written by every step."""

from __future__ import annotations

import duckdb
import pandas as pd

DDL_LOG = """CREATE TABLE IF NOT EXISTS ops_run_log (
    run_at TIMESTAMP DEFAULT current_timestamp, step VARCHAR, rows_in BIGINT, rows_out BIGINT,
    rows_quarantined BIGINT, status VARCHAR, note VARCHAR)"""
DDL_Q = """CREATE TABLE IF NOT EXISTS ops_quarantine (
    quarantined_at TIMESTAMP DEFAULT current_timestamp, source VARCHAR, reason VARCHAR, payload VARCHAR)"""


def init(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(DDL_LOG)
    con.execute(DDL_Q)


def log_step(con, step: str, rows_in: int, rows_out: int, rows_quarantined: int = 0,
             status: str = "ok", note: str = "") -> None:
    init(con)
    con.execute(
        "INSERT INTO ops_run_log (step, rows_in, rows_out, rows_quarantined, status, note) "
        "VALUES (?,?,?,?,?,?)",
        [step, rows_in, rows_out, rows_quarantined, status, note],
    )


def quarantine(con, source: str, bad: pd.DataFrame) -> None:
    """Store rejected rows with the reason. Payload is JSON text, so nothing is lost."""
    init(con)
    for _, row in bad.iterrows():
        payload = row.drop("_reason").to_json(date_format="iso")
        con.execute("INSERT INTO ops_quarantine (source, reason, payload) VALUES (?,?,?)",
                    [source, row["_reason"], payload])
