"""Consume events: validate, drop duplicates, load, quarantine the rest. Safe to run twice."""

from __future__ import annotations

import pandas as pd

from foodrisk.quality import runlog
from foodrisk.quality.contracts import Column, Contract, validate

EVENT_CONTRACT = Contract(
    name="price_event",
    columns=(
        Column("event_id", "str"), Column("market", "str"), Column("commodity", "str"),
        Column("price_kes", "float", min=0.01, max=1_000_000),
        Column("reported_at", "datetime"), Column("source", "str", allowed=("SIMULATED", "FIELD")),
    ),
    unique=("event_id",),
)

DDL = """CREATE TABLE IF NOT EXISTS stream_price_events (
    event_id VARCHAR PRIMARY KEY, market VARCHAR, commodity VARCHAR, price_kes DOUBLE,
    reported_at TIMESTAMPTZ, source VARCHAR)"""


def process_batch(con, queue, max_events: int = 1000) -> dict:
    """At-least-once delivery plus a primary key on event_id gives effectively-once results."""
    con.execute(DDL)
    runlog.init(con)
    events, new_offset = queue.poll(max_events)
    if not events:
        return {"read": 0, "loaded": 0, "quarantined": 0, "duplicates": 0}
    df = pd.DataFrame(events)
    for col in EVENT_CONTRACT.columns:
        if col.name not in df.columns:
            df[col.name] = None
    v = validate(df, EVENT_CONTRACT)
    good = v.good
    existing = {r[0] for r in con.execute("SELECT event_id FROM stream_price_events").fetchall()}
    fresh = good[~good["event_id"].isin(existing)]
    dups = len(good) - len(fresh)
    if len(fresh):
        rows = [(r.event_id, r.market, r.commodity, float(r.price_kes), r.reported_at, r.source)
                for r in fresh.itertuples()]
        con.executemany("INSERT INTO stream_price_events VALUES (?,?,?,?,?,?)", rows)
    if v.n_bad:
        runlog.quarantine(con, "stream_price_events", v.quarantined.astype(object))
    runlog.log_step(con, "stream_consume", len(df), len(fresh), v.n_bad, note=f"{dups} duplicates skipped")
    queue.commit(new_offset)  # only after the data is safely stored
    return {"read": len(df), "loaded": len(fresh), "quarantined": v.n_bad, "duplicates": dups}
