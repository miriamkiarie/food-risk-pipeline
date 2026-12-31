"""Check market-to-county assignments against real county boundaries (GeoJSON you download).

The warehouse assigns markets to counties by name because no boundary file was available.
This check tests every market point against the polygons and lists disagreements.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
from shapely.geometry import Point, shape


def norm(name: str) -> str:
    """Lowercase letters and digits only, so Murang'a / Muranga and Tharaka-Nithi / Tharaka Nithi match."""  # noqa: E501
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def load_polygons(geojson_path: Path, name_property: str) -> list[tuple[str, object]]:
    data = json.loads(Path(geojson_path).read_text(encoding="utf-8"))
    out = []
    for feat in data["features"]:
        props = feat.get("properties", {})
        if name_property not in props:
            raise KeyError(f"property '{name_property}' not found; available: {sorted(props)}")
        out.append((props[name_property], shape(feat["geometry"])))
    return out


def check_markets(markets: pd.DataFrame, polygons: list[tuple[str, object]]) -> pd.DataFrame:
    """markets needs market, county_name, latitude, longitude. Returns one row per market.

    status: agree, disagree (assigned county differs from the polygon containing the point),
    no_coordinates, outside_all_polygons.
    """
    rows = []
    for r in markets.itertuples(index=False):
        if pd.isna(r.latitude) or pd.isna(r.longitude):
            rows.append((r.market, r.county_name, None, "no_coordinates"))
            continue
        pt = Point(float(r.longitude), float(r.latitude))
        hit = next((name for name, geom in polygons if geom.contains(pt)), None)
        if hit is None:
            status = "outside_all_polygons"
        else:
            status = "agree" if norm(hit) == norm(r.county_name) else "disagree"
        rows.append((r.market, r.county_name, hit, status))
    return pd.DataFrame(rows, columns=["market", "assigned_county", "polygon_county", "status"])
