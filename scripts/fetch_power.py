"""Download NASA POWER daily regional data in tiles and years, then optionally compile it.

  python scripts/fetch_power.py --config configs/power.yaml             plan only
  python scripts/fetch_power.py --config configs/power.yaml --probe     test box sizes (3 requests)
  python scripts/fetch_power.py --config configs/power.yaml --go --limit 1   one real chunk
  python scripts/fetch_power.py --config configs/power.yaml --go        everything missing
  python scripts/fetch_power.py --config configs/power.yaml --build     compile to Parquet

Safe to stop and rerun: finished chunks are validated and skipped, never requested again.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agri.manifest import build_manifest, write_manifest  # noqa: E402
from agri.power import (  # noqa: E402
    PowerClient,
    compile_table,
    fetch_all,
    plan_requests,
    probe_tile_sizes,
    resolve_end,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--config", default="configs/power.yaml")
    ap.add_argument("--go", action="store_true", help="actually download (default is plan only)")
    ap.add_argument("--limit", type=int, help="stop after this many NEW chunks (trial run)")
    ap.add_argument("--probe", action="store_true", help="test which box sizes the API accepts")
    ap.add_argument("--build", action="store_true", help="compile downloaded chunks to Parquet")
    args = ap.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    root = Path(cfg["raw_dir"])

    client = PowerClient(
        delay=cfg["request_delay_seconds"],
        max_retries=cfg["max_retries"],
        timeout=cfg["timeout_seconds"],
        breaker=cfg["stop_after_consecutive_failures"],
    )

    if args.probe:
        for size, result in probe_tile_sizes(
            client, cfg["bbox"], [4.5, 6.0, 9.7], date(2020, 1, 1)
        ).items():
            print(f"{size:>4} degrees: {result}")
        print("Set tile_degrees in the config to the largest size that was accepted.")
        return 0

    if args.build:
        out = Path(cfg["interim_dir"])
        out.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect()
        for param in cfg["parameters"]:
            df = compile_table(root, param)
            con.register("t", df)
            con.table("t").write_parquet(str(out / f"power_{param}.parquet"))
            miss = int(df[param].isna().sum())
            pts = df[["LAT", "LON"]].drop_duplicates().shape[0]
            span = f"{df['date'].min().date()} to {df['date'].max().date()}"
            print(f"{param}: {len(df):,} rows, {span}, {miss:,} missing values, {pts} grid points")
            con.unregister("t")
        write_manifest(build_manifest(root), Path(cfg["interim_dir"]) / "MANIFEST_power.sha256")
        print("wrote Parquet files and a checksum manifest")
        return 0

    todo = plan_requests(cfg)
    end = resolve_end(cfg["end"])
    est = len(todo) * (cfg["request_delay_seconds"] + 3) / 60
    print(
        f"plan: {len(todo)} requests ({len(cfg['parameters'])} parameter(s)), "
        f"{cfg['start']} to {end}, about {est:.0f} minutes at the configured pace"
    )
    if not args.go:
        print("nothing downloaded. Add --go to download, or --go --limit 1 for a one-chunk trial.")
        return 0
    stats = fetch_all(cfg, client, root, limit=args.limit)
    print(stats)
    return 1 if stats["failed"] or stats["stopped_early"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
