"""The pipeline as plain functions. Dagster, the CLI and the tests all call these."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from agri.warehouse import build, run_checks
from foodrisk.quality import runlog
from foodrisk.quality.freshness import check_freshness
from foodrisk.serve.risk import build_risk_table
from foodrisk.stream.consumer import process_batch
from foodrisk.stream.queue import FileQueue
from foodrisk.stream.simulate import simulate_price_reports


class QualityGateError(RuntimeError):
    """Raised when integrity checks fail. Downstream tables are NOT built."""


def run_batch(cfg: dict, root: Path = Path(".")) -> dict:
    con = build(cfg, root)
    try:
        runlog.init(con)
        checks, coverage = run_checks(con)
        failed = [c for c in checks if not c["passed"]]
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall() if not r[0].startswith("ops_")]
        rows = sum(con.table(t).count("*").fetchall()[0][0] for t in tables)
        runlog.log_step(con, "warehouse_build", rows, rows, 0, "ok" if not failed else "failed",
                        f"{len(checks) - len(failed)}/{len(checks)} checks passed")
        if failed:
            raise QualityGateError("integrity checks failed: " + "; ".join(c["check"] for c in failed))
        n = build_risk_table(con)
        runlog.log_step(con, "risk_table", n, n)
        return {"tables": len(tables), "checks": len(checks), "risk_rows": n, "coverage": coverage}
    finally:
        con.close()


def run_stream(cfg: dict, root: Path, n_events: int = 200, seed: int = 20261217,
               bad_share: float = 0.05) -> dict:
    """SIMULATED events through the queue and consumer into the warehouse file."""
    markets = ["Mombasa", "Nairobi", "Kisumu", "Eldoret"]
    commodities = ["Maize", "Beans", "Rice"]
    q = FileQueue(root / "data" / "stream", "price_reports")
    q.publish(simulate_price_reports(markets, commodities, n_events, seed, bad_share=bad_share))
    path = root / cfg["warehouse_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    try:
        return process_batch(con, q)
    finally:
        con.close()


def freshness_report(cfg: dict, root: Path, max_age_hours: float = 24 * 35) -> list[dict]:
    """Age of each raw file by modification time. Monthly sources get a ~35 day limit by default."""
    out = []
    raw = root / cfg["raw_dir"]
    for name, rel in cfg["files"].items():
        f = raw / rel
        last = datetime.fromtimestamp(f.stat().st_mtime, UTC) if f.exists() else None
        out.append({"source": name, **check_freshness(last, timedelta(hours=max_age_hours))})
    return out
