import shutil
from pathlib import Path

import duckdb
import pytest

from foodrisk import pipeline
from foodrisk.cloud import run_cloud_batch, sync_down

REPO = Path(__file__).resolve().parents[1]


class StubS3:
    def __init__(self, files=None):
        self.files = files or {}
        self.uploaded = {}

    def list_keys(self, bucket, prefix):
        return [k for k in self.files if k.startswith(prefix)]

    def download(self, bucket, key, path):
        Path(path).write_bytes(self.files[key])

    def upload(self, path, bucket, key):
        self.uploaded[key] = Path(path).read_bytes()


def stub_from_fixture(cfg, root):
    raw = root / cfg["raw_dir"]
    return StubS3({"raw/" + str(p.relative_to(raw)): p.read_bytes() for p in raw.rglob("*") if p.is_file()})


def test_cloud_run_uploads_serving_tables(cfg_root, tmp_path):
    cfg, root = cfg_root
    s3 = stub_from_fixture(cfg, root)
    work = tmp_path / "work"
    r = run_cloud_batch(s3, "my-bucket", work, REPO, cfg=cfg)
    assert r["raw_files"] == 4
    assert {"serve/mart_county_price_risk.parquet", "serve/ops_run_log.parquet"} <= set(s3.uploaded)
    pq = tmp_path / "x.parquet"
    pq.write_bytes(s3.uploaded["serve/ops_run_log.parquet"])
    assert duckdb.connect().execute("SELECT count(*) FROM read_parquet(?)", [str(pq)]).fetchone()[0] == 2


def test_empty_bucket_refuses_to_build(tmp_path):
    with pytest.raises(RuntimeError):
        run_cloud_batch(StubS3(), "my-bucket", tmp_path / "w", REPO)


def test_bad_bucket_name_and_unsafe_keys(tmp_path):
    with pytest.raises(ValueError):
        run_cloud_batch(StubS3(), "Bad_Bucket!", tmp_path / "w", REPO)
    with pytest.raises(ValueError):
        sync_down(StubS3({"raw/../../etc/passwd": b"x"}), "b", "raw/", tmp_path)


def test_quality_failure_uploads_nothing(cfg_root, tmp_path, monkeypatch):
    cfg, root = cfg_root
    s3 = stub_from_fixture(cfg, root)
    monkeypatch.setattr(pipeline, "run_checks", lambda con: ([{"check": "x", "violations": 1, "passed": False}], []))
    with pytest.raises(pipeline.QualityGateError):
        run_cloud_batch(s3, "my-bucket", tmp_path / "w", REPO, cfg=cfg)
    assert s3.uploaded == {}
    shutil.rmtree(tmp_path / "w", ignore_errors=True)
