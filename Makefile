.PHONY: sync test format lint typecheck check doctor

sync:
	uv sync

test:
	uv run pytest

format:
	uv run ruff format .

lint:
	uv run ruff check .

typecheck:
	uv run mypy src

check: test lint typecheck
	uv run ruff format --check .

doctor:
	uv run skillpulse doctor
