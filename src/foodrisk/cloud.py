"""Cloud entry point: pull raw files from S3, run the batch pipeline, push the serving tables back.

The S3 client is passed in, so tests use a stub and no network. Not yet run on real AWS.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import duckdb
import yaml

from foodrisk import pipeline

BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{2,62}$")
SERVE_TABLES = ("mart_county_price_risk", "ops_run_log", "ops_quarantine")


def _safe_key(key: str) -> str:
    if key.startswith("/") or ".." in Path(key).parts:
        raise ValueError(f"unsafe key: {key}")
    return key


def sync_down(s3, bucket: str, prefix: str, dest: Path) -> list[str]:
    got = []
    for key in s3.list_keys(bucket, prefix):
        rel = _safe_key(key[len(prefix):].lstrip("/"))
        if not rel:
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        s3.download(bucket, key, str(target))
        got.append(rel)
    return got


def run_cloud_batch(s3, bucket: str, work: Path, repo_root: Path, raw_prefix: str = "raw/",
                    serve_prefix: str = "serve/", cfg: dict | None = None) -> dict:
    if not BUCKET_RE.match(bucket):
        raise ValueError("invalid bucket name")
    if cfg is None:
        cfg = yaml.safe_load((repo_root / "configs/warehouse.yaml").read_text(encoding="utf-8"))
    (work / "data").mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo_root / "seeds", work / "seeds", dirs_exist_ok=True)
    got = sync_down(s3, bucket, raw_prefix, work / cfg["raw_dir"])
    if not got:
        raise RuntimeError("no raw files found in bucket; refusing to build an empty warehouse")
    result = pipeline.run_batch(cfg, work)  # raises QualityGateError, so nothing is uploaded on failure
    con = duckdb.connect(str(work / cfg["warehouse_path"]), read_only=True)
    try:
        for t in SERVE_TABLES:
            out = work / f"{t}.parquet"
            if t in {r[0] for r in con.execute("SHOW TABLES").fetchall()}:
                con.table(t).write_parquet(str(out))
                s3.upload(str(out), bucket, f"{serve_prefix}{t}.parquet")
    finally:
        con.close()
    return {**result, "raw_files": len(got)}


class Boto3Adapter:
    """Thin wrapper so the rest of the code never imports boto3 directly."""

    def __init__(self):
        import boto3  # imported lazily: only the cloud run needs it

        self.c = boto3.client("s3")

    def list_keys(self, bucket, prefix):
        for page in self.c.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                yield o["Key"]

    def download(self, bucket, key, path):
        self.c.download_file(bucket, key, path)

    def upload(self, path, bucket, key):
        self.c.upload_file(path, bucket, key)


def handler(event, context):  # AWS Lambda entry point
    bucket = os.environ["PIPELINE_BUCKET"]
    return run_cloud_batch(Boto3Adapter(), bucket, Path("/tmp/work"), Path(__file__).resolve().parents[2])  # noqa: S108  # nosec B108 - Lambda's only writable path
