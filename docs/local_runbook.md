# Local runbook: VS Code on your machine

1. Install: Python 3.12, `uv` (https://docs.astral.sh/uv/), VS Code, Docker Desktop (only for Redpanda or the Lambda image).
2. Unzip, then File > Open Folder on `food-risk-pipeline`. VS Code offers the recommended extensions: accept.
3. Terminal: `make setup` (creates `.venv` from the hash-locked file). Pick the `.venv` interpreter (bottom right).
4. Put your real files here (git-ignored, never commit):
   - `data/raw/wfp/wfp_food_prices_ken.csv`
   - `data/raw/hdx/ken-rainfall-subnat-full.csv` and `data/raw/hdx/ken-ndvi-subnat-full.csv`
   - `data/raw/chirps/subnational_anomaly_statistics.csv`
   - `data/raw/power/POWER_Regional_...csv` (optional)
5. Run: `make test`, then `make batch`, then `make stream`.
6. Dagster UI: `make ui`, open http://localhost:3000, click Materialize all.
7. Debug: Run and Debug panel, "Debug: batch pipeline", set a breakpoint in `pipeline.py`.
8. Ctrl+Shift+B runs the batch task. Ctrl+Shift+P, "Tasks: Run Task" lists the rest.

If git will not install, you can still do all of the above. Git is only needed to publish. Keep a backup copy of the folder meanwhile.
