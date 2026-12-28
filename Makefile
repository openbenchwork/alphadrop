.PHONY: sync lint test evidence gate gate-check build verify clean

sync:
	uv sync --extra dev

lint:
	uv run ruff check .

test:
	uv run pytest -q

evidence:
	uv run python experiments/run_evidence.py

gate-check:
	uv run python experiments/check_gate.py --check

gate: evidence
	uv run python experiments/check_gate.py

build:
	uv build

verify: lint test gate-check build

clean:
	rm -rf dist build .pytest_cache .ruff_cache src/*.egg-info
