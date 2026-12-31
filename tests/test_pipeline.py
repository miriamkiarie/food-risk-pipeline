import dagster as dg
import duckdb
import pytest
from definitions import ProjectConfig, defs

from foodrisk import pipeline


def test_batch_runs_end_to_end_and_logs(cfg_root):
    cfg, root = cfg_root
    r = pipeline.run_batch(cfg, root)
    assert r["checks"] > 10
    con = duckdb.connect(str(root / cfg["warehouse_path"]))
    steps = [x[0] for x in con.execute("SELECT step FROM ops_run_log ORDER BY run_at").fetchall()]
    assert steps == ["warehouse_build", "risk_table"]


def test_quality_gate_stops_downstream(cfg_root, monkeypatch):
    cfg, root = cfg_root
    import foodrisk.pipeline as p
    monkeypatch.setattr(p, "run_checks", lambda con: ([{"check": "forced", "violations": 1, "passed": False}], []))
    with pytest.raises(pipeline.QualityGateError):
        p.run_batch(cfg, root)
    con = duckdb.connect(str(root / cfg["warehouse_path"]))
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    assert "mart_county_price_risk" not in tables  # gate worked: risk table never built
    assert con.execute("SELECT status FROM ops_run_log").fetchone()[0] == "failed"


def test_stream_after_batch_shares_one_warehouse(cfg_root):
    cfg, root = cfg_root
    pipeline.run_batch(cfg, root)
    r = pipeline.run_stream(cfg, root, n_events=100, bad_share=0.1)
    assert r["loaded"] + r["quarantined"] == 100
    con = duckdb.connect(str(root / cfg["warehouse_path"]))
    assert con.execute("SELECT count(DISTINCT source) FROM stream_price_events").fetchone()[0] == 1
    assert con.execute("SELECT DISTINCT source FROM stream_price_events").fetchone()[0] == "SIMULATED"


def test_freshness_report_flags_missing_files(cfg_root):
    cfg, root = cfg_root
    rep = {r["source"]: r["status"] for r in pipeline.freshness_report(cfg, root)}
    assert rep["wfp_prices"] == "fresh"
    cfg2 = {**cfg, "files": {**cfg["files"], "ghost": "nope.csv"}}
    assert {r["source"]: r["status"] for r in pipeline.freshness_report(cfg2, root)}["ghost"] == "unknown"


def test_dagster_assets_materialize(cfg_root, tmp_path):
    cfg, root = cfg_root
    import yaml
    (root / "configs").mkdir(exist_ok=True)
    (root / "configs/warehouse.yaml").write_text(yaml.safe_dump(cfg))
    res = dg.materialize(list(defs.assets), resources={"project": ProjectConfig(root=str(root))})
    assert res.success
