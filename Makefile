.PHONY: setup test lint security batch stream fresh ui all
setup:       ## create the environment from the hashed lock file
	uv venv --python 3.12 && uv pip install --require-hashes --no-deps -r requirements-dev.lock
test:
	pytest -q
lint:
	ruff check .
security:
	bandit -q -r src orchestration scripts && pip-audit -r requirements-dev.lock --require-hashes --disable-pip
batch:
	python scripts/run_pipeline.py batch
stream:
	python scripts/run_pipeline.py stream
fresh:
	python scripts/run_pipeline.py fresh
ui:          ## open the Dagster UI at http://localhost:3000
	dagster dev -m definitions -d orchestration
all: lint test batch stream
