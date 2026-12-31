"""NASA POWER daily regional downloader: tiles x years, resumable, polite, validated.

Facts this code is built on (from the POWER documentation, checked 2026-11-20):
- endpoint: /api/temporal/daily/regional with latitude-min/max, longitude-min/max, parameters,
  community, start, end (YYYYMMDD) and format=CSV
- regional requests take ONE parameter per request
- data is on its native grid (0.5 x 0.625 degrees for MERRA-2); the docs warn that an application
  that keeps requesting the same location may be blocked, so finished chunks are never re-requested
- the largest allowed box is not stated on the daily page; third-party clients use 4.5 x 4.5
  degrees, so that is the default tile. Use `--probe` to test what the API accepts for you.
"""

from __future__ import annotations

import io
import json
import math
import random
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

BASE_URL = "https://power.larc.nasa.gov/api/temporal/daily/regional"
ALLOWED_HOST = "power.larc.nasa.gov"
FILL_VALUE = -999


class PowerError(RuntimeError):
    """The API returned something that is not a valid POWER CSV."""


class CircuitOpenError(RuntimeError):
    """Too many consecutive failures. Stop so we do not hammer the server."""


@dataclass(frozen=True)
class Tile:
    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    @property
    def key(self) -> str:
        return (
            f"lat{self.lat_min:+07.2f}_{self.lat_max:+07.2f}"
            f"_lon{self.lon_min:+07.2f}_{self.lon_max:+07.2f}"
        )


def plan_tiles(
    lat_min: float, lat_max: float, lon_min: float, lon_max: float, max_deg: float = 4.5
) -> list[Tile]:
    """Split a box into the fewest equal tiles no larger than max_deg in each direction."""
    if lat_max <= lat_min or lon_max <= lon_min or max_deg <= 0:
        raise ValueError("invalid bounding box or tile size")
    n_lat = math.ceil((lat_max - lat_min) / max_deg - 1e-9)
    n_lon = math.ceil((lon_max - lon_min) / max_deg - 1e-9)
    la = [round(lat_min + (lat_max - lat_min) * i / n_lat, 3) for i in range(n_lat + 1)]
    lo = [round(lon_min + (lon_max - lon_min) * i / n_lon, 3) for i in range(n_lon + 1)]
    return [Tile(la[i], la[i + 1], lo[j], lo[j + 1]) for i in range(n_lat) for j in range(n_lon)]


def year_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Calendar-year pieces of [start, end], inclusive."""
    if end < start:
        raise ValueError("end before start")
    out, cur = [], start
    while cur <= end:
        stop = min(date(cur.year, 12, 31), end)
        out.append((cur, stop))
        cur = stop + timedelta(days=1)
    return out


def build_params(tile: Tile, parameter: str, start: date, end: date, community: str = "AG") -> dict:
    return {
        "latitude-min": tile.lat_min,
        "latitude-max": tile.lat_max,
        "longitude-min": tile.lon_min,
        "longitude-max": tile.lon_max,
        "parameters": parameter,
        "community": community,
        "start": start.strftime("%Y%m%d"),
        "end": end.strftime("%Y%m%d"),
        "format": "CSV",
    }


def parse_power_csv(text: str) -> pd.DataFrame:
    """POWER CSV: a text header ending in -END HEADER-, then LAT,LON,YEAR,DOY,<PARAM>."""
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            msg = json.loads(stripped)
        except json.JSONDecodeError:
            msg = None
        if msg is not None:
            raise PowerError(f"API returned an error: {str(msg)[:300]}")
    if "-END HEADER-" not in text:
        raise PowerError("response has no -END HEADER- marker; not a POWER CSV")
    body = text.split("-END HEADER-", 1)[1].lstrip("\r\n")
    df = pd.read_csv(io.StringIO(body))
    if list(df.columns[:4]) != ["LAT", "LON", "YEAR", "DOY"] or df.shape[1] != 5:
        raise PowerError(f"unexpected columns: {list(df.columns)}")
    param = df.columns[4]
    df[param] = df[param].where(df[param] != FILL_VALUE)
    return df


def validate_chunk(df: pd.DataFrame, tile: Tile, start: date, end: date) -> list[str]:
    """Return problems; an empty list means the chunk is usable."""
    if df.empty:
        return ["no rows"]
    problems = []
    days = (end - start).days + 1
    got = df.groupby(["YEAR", "DOY"]).ngroups
    if got != days:
        problems.append(f"expected {days} days, found {got}")
    if df.duplicated(["LAT", "LON", "YEAR", "DOY"]).any():
        problems.append("duplicate grid-day rows")
    eps = 1.0  # grid points sit near the box edges, so allow one degree of slack
    if df["LAT"].min() < tile.lat_min - eps or df["LAT"].max() > tile.lat_max + eps:
        problems.append("latitudes outside the requested box")
    if df["LON"].min() < tile.lon_min - eps or df["LON"].max() > tile.lon_max + eps:
        problems.append("longitudes outside the requested box")
    if df.iloc[:, 4].isna().all():
        problems.append("every value is missing")
    return problems


class PowerClient:
    """Polite HTTP client: fixed delay, jitter, retries with backoff, circuit breaker."""

    def __init__(
        self,
        delay: float = 3.0,
        max_retries: int = 5,
        timeout: float = 120.0,
        breaker: int = 4,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ):
        self.delay, self.max_retries, self.breaker = delay, max_retries, breaker
        self.sleep = sleep
        self.failures = 0
        self.requests_made = 0
        self.http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={"User-Agent": "agri-pipeline-learning-project/0.1"},
        )

    def fetch(self, params: dict) -> str:
        url = httpx.URL(BASE_URL, params=params)
        if url.scheme != "https" or url.host != ALLOWED_HOST:
            raise ValueError("refusing to contact any host except the POWER API over https")
        last = ""
        for attempt in range(self.max_retries + 1):
            if self.failures >= self.breaker:
                raise CircuitOpenError(f"{self.failures} consecutive failures; stopping politely")
            self.requests_made += 1
            wait = None
            try:
                resp = self.http.get(url)
            except httpx.HTTPError as err:
                last = f"network error: {err.__class__.__name__}"
            else:
                if resp.status_code == 200:
                    self.failures = 0
                    self.sleep(self.delay + random.uniform(0, 0.5))  # noqa: S311  # nosec B311
                    return resp.text
                last = f"HTTP {resp.status_code}"
                retry_after = resp.headers.get("Retry-After")
                wait = float(retry_after) if retry_after and retry_after.isdigit() else None
                if resp.status_code not in (429, 500, 502, 503, 504):
                    self.failures += 1
                    raise PowerError(f"{last}: {resp.text[:200]}")
            self.failures += 1
            if attempt < self.max_retries:
                self.sleep(wait if wait is not None else min(2**attempt * 5, 120))
        raise PowerError(f"gave up after {self.max_retries + 1} attempts ({last})")


def chunk_path(root: Path, parameter: str, tile: Tile, year_start: date) -> Path:
    return root / parameter / tile.key / f"{year_start.year}.csv"


def resolve_end(value, today: date | None = None) -> date:
    """'auto' means the last day of the previous month (data is complete up to there)."""
    if str(value) != "auto":
        return date.fromisoformat(str(value))
    today = today or date.today()
    return today.replace(day=1) - timedelta(days=1)


def plan_requests(cfg: dict, today: date | None = None) -> list[tuple[str, Tile, date, date]]:
    b = cfg["bbox"]
    tiles = plan_tiles(b["lat_min"], b["lat_max"], b["lon_min"], b["lon_max"], cfg["tile_degrees"])
    start = date.fromisoformat(str(cfg["start"]))
    end = resolve_end(cfg["end"], today)
    return [
        (param, tile, s, e)
        for param in cfg["parameters"]
        for tile in tiles
        for s, e in year_chunks(start, end)
    ]


def _journal(path: Path, param, tile, s, e, status, note) -> None:
    rec = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "parameter": param,
        "tile": tile.key,
        "start": s.isoformat(),
        "end": e.isoformat(),
        "status": status,
        "note": note,
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def fetch_all(
    cfg: dict,
    client: PowerClient,
    root: Path,
    today: date | None = None,
    log=print,
    limit: int | None = None,
) -> dict:
    """Download every missing chunk. Finished chunks are validated, skipped, never re-requested."""
    root.mkdir(parents=True, exist_ok=True)
    journal = root / "journal.jsonl"
    todo = plan_requests(cfg, today)
    stats = {
        "planned": len(todo),
        "skipped": 0,
        "downloaded": 0,
        "failed": 0,
        "stopped_early": False,
    }
    for param, tile, s, e in todo:
        if limit is not None and stats["downloaded"] >= limit:
            break  # a deliberate small trial run
        path = chunk_path(root, param, tile, s)
        if path.exists():
            try:
                if not validate_chunk(parse_power_csv(path.read_text()), tile, s, e):
                    stats["skipped"] += 1
                    continue
            except PowerError:
                pass  # corrupt or partial file: fetch it again
            log(f"re-fetching invalid chunk {path.name} in {tile.key}")
        try:
            text = client.fetch(build_params(tile, param, s, e, cfg.get("community", "AG")))
            problems = validate_chunk(parse_power_csv(text), tile, s, e)
            if problems:
                raise PowerError("; ".join(problems))
        except CircuitOpenError as err:
            log(str(err))
            stats["stopped_early"] = True
            break
        except (PowerError, ValueError) as err:
            stats["failed"] += 1
            _journal(journal, param, tile, s, e, "failed", str(err))
            log(f"FAILED {param} {tile.key} {s.year}: {err}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)  # atomic: a crash never leaves a half-written .csv
        stats["downloaded"] += 1
        _journal(journal, param, tile, s, e, "ok", "")
        n_new, n_skip = stats["downloaded"], stats["skipped"]
        log(f"ok {param} {tile.key} {s.year} ({n_new} new, {n_skip} skipped)")
    return stats


def compile_table(root: Path, parameter: str) -> pd.DataFrame:
    """Combine all chunks of one parameter. Tile edges can overlap, so duplicates are dropped."""
    frames = [parse_power_csv(p.read_text()) for p in sorted((root / parameter).rglob("*.csv"))]
    if not frames:
        raise PowerError(f"no chunks found for {parameter}")
    df = pd.concat(frames, ignore_index=True).drop_duplicates(["LAT", "LON", "YEAR", "DOY"])
    stamp = (df["YEAR"] * 1000 + df["DOY"]).astype(str)
    df["date"] = pd.to_datetime(stamp, format="%Y%j")
    return df.sort_values(["date", "LAT", "LON"]).reset_index(drop=True)


def probe_tile_sizes(
    client: PowerClient,
    bbox: dict,
    sizes: list[float],
    day: date,
    parameter: str = "PRECTOTCORR",
    community: str = "AG",
) -> dict[float, str]:
    """Ask for ONE day at several box sizes to learn what the API accepts. One request each."""
    out = {}
    for size in sizes:
        tile = Tile(
            bbox["lat_min"], bbox["lat_min"] + size, bbox["lon_min"], bbox["lon_min"] + size
        )
        try:
            text = client.fetch(build_params(tile, parameter, day, day, community))
            rows = len(parse_power_csv(text))
            out[size] = f"accepted ({rows} grid rows)"
        except (PowerError, CircuitOpenError, ValueError) as err:
            out[size] = f"rejected: {err}"
    return out
