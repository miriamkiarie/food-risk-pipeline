# Downloading NASA POWER daily data for every year (one command, resumable)

Endpoint: `https://power.larc.nasa.gov/api/temporal/daily/regional`. No API key is needed.

## What the loop does

1. Splits your Kenya box (lat -4.7 to 5.0, lon 33.9 to 41.9) into tiles no larger than `tile_degrees`.
2. Splits the dates into calendar years.
3. Requests one tile-year at a time (regional requests take ONE parameter each), waits between requests, retries with backoff on 429 and 5xx, honours `Retry-After`, and stops if 4 requests in a row fail.
4. Checks every chunk (right number of days, no duplicate rows, inside the box, not all missing) before saving it. Saves atomically, so a crash never leaves a half file.
5. On rerun, valid chunks are skipped and never requested again. NASA's docs warn that apps which keep re-requesting the same location may be blocked.
6. `--build` combines chunks, drops duplicate grid points where tiles touch, turns -999 into missing values, and writes Parquet plus a checksum manifest.

## Live check (not run yet; do these in order)

    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python --require-hashes -r requirements-dev.lock
    .venv/bin/python -m pytest -q                                   # uses a simulated server
    .venv/bin/python scripts/fetch_power.py --config configs/power.yaml          # plan only
    .venv/bin/python scripts/fetch_power.py --config configs/power.yaml --probe  # 3 requests
    .venv/bin/python scripts/fetch_power.py --config configs/power.yaml --go --limit 1   # one real chunk
    .venv/bin/python scripts/fetch_power.py --config configs/power.yaml --go     # everything
    .venv/bin/python scripts/fetch_power.py --config configs/power.yaml --build

On Windows use `.venv\Scripts\python.exe` instead of `.venv/bin/python`.

## Choosing the tile size

`--probe` asks for one day at 4.5, 6.0 and 9.7 degrees and prints which sizes the API accepts. The first download covered 9.7 by 8.0 degrees (through NASA's web viewer), so the API may accept a larger box. If 9.7 is accepted, set `tile_degrees: 10` and the plan drops from 276 requests to 46. If the API rejects it, keep 4.5.

## Adding more variables

Edit `parameters` in `configs/power.yaml`, for example `[PRECTOTCORR, T2M]`. Each parameter multiplies the requests, so check the plan first. Parameter names must be valid POWER names for the AG community.

## If something fails

- `FAILED` lines name the tile and year; rerun and only failed chunks are retried. Details are in `data/raw/power/journal.jsonl`.
- "stopping politely" means 4 failures in a row. Wait, then rerun.
- Never delete the raw folder to "start fresh"; that forces needless repeat requests.

## Data hygiene

Chunks are raw and read-only in spirit: do not edit them. After `--build`, check the missing-value count, and look at extreme values before trusting them. For example, the file you already downloaded has a maximum of about 406 mm/day in one grid cell: check whether it is a real extreme event for that place and date before you use it.
