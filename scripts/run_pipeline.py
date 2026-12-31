"""Run the pipeline without Dagster.

  python scripts/run_pipeline.py batch     build warehouse, run checks, build the risk table
  python scripts/run_pipeline.py stream    publish SIMULATED events and consume them
  python scripts/run_pipeline.py fresh     show how old each raw file is
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from foodrisk import pipeline  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["batch", "stream", "fresh"])
    ap.add_argument("--config", default="configs/warehouse.yaml")
    ap.add_argument("--events", type=int, default=200)
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text(encoding="utf-8"))
    try:
        if a.step == "batch":
            out = pipeline.run_batch(cfg, ROOT)
        elif a.step == "stream":
            out = pipeline.run_stream(cfg, ROOT, n_events=a.events)
        else:
            out = pipeline.freshness_report(cfg, ROOT)
    except pipeline.QualityGateError as e:
        print(f"STOPPED by quality gate: {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
