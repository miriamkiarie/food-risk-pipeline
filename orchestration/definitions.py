"""Dagster definitions: thin wrappers around foodrisk.pipeline. Start the UI with `make ui`."""

from __future__ import annotations

from pathlib import Path

import dagster as dg
import yaml

from foodrisk import pipeline


class ProjectConfig(dg.ConfigurableResource):
    root: str = "."
    config_file: str = "configs/warehouse.yaml"

    def load(self) -> tuple[dict, Path]:
        root = Path(self.root)
        return yaml.safe_load((root / self.config_file).read_text(encoding="utf-8")), root


@dg.asset(description="Raw files checked for age; stale sources are reported, not hidden.")
def source_freshness(project: ProjectConfig) -> dg.MaterializeResult:
    cfg, root = project.load()
    rep = pipeline.freshness_report(cfg, root)
    stale = [r["source"] for r in rep if r["status"] != "fresh"]
    return dg.MaterializeResult(metadata={"stale_or_unknown": str(stale), "sources": len(rep)})


@dg.asset(deps=[source_freshness], description="Star schema built and checked; fails if any check fails.")
def warehouse_and_risk(project: ProjectConfig) -> dg.MaterializeResult:
    cfg, root = project.load()
    r = pipeline.run_batch(cfg, root)
    return dg.MaterializeResult(metadata={"tables": r["tables"], "checks_passed": r["checks"],
                                          "risk_rows": r["risk_rows"]})


@dg.asset(deps=[warehouse_and_risk], description="SIMULATED price events through queue and validator.")
def simulated_stream(project: ProjectConfig) -> dg.MaterializeResult:
    cfg, root = project.load()
    r = pipeline.run_stream(cfg, root)
    return dg.MaterializeResult(metadata={k: v for k, v in r.items()})


defs = dg.Definitions(
    assets=[source_freshness, warehouse_and_risk, simulated_stream],
    resources={"project": ProjectConfig()},
    schedules=[dg.ScheduleDefinition(name="weekly_refresh", cron_schedule="0 5 * * 1",
                                     target=dg.AssetSelection.all(), execution_timezone="Africa/Nairobi")],
)
