.PHONY: dev test lint format run install

install:
	python3 -m venv .venv
	.venv/bin/pip install -e ".[dev]"

run:
	.venv/bin/uvicorn agent_kanban.api.app:create_app --factory --host 127.0.0.1 --port 8765 --reload

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests

format:
	.venv/bin/ruff format src tests

dev: format lint test
