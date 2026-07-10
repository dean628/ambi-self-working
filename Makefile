PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python; fi)

.PHONY: help install dev-install run check test lint mypy format clean

help:
	@echo "Ambi Self-working - Available Commands:"
	@echo ""
	@echo "  注意：本仓库不代为创建 venv。请先在外面激活好你的环境："
	@echo "    python3 -m venv .venv && source .venv/bin/activate"
	@echo ""
	@echo "  make install        - Install production dependencies"
	@echo "  make dev-install    - Install development dependencies"
	@echo "  make run            - Run development server (uvicorn --reload, 默认 :8120)"
	@echo "  make check          - Definition of Done: lint + test"
	@echo "  make test           - Run all tests"
	@echo "  make lint           - Run ruff"
	@echo "  make mypy           - Run mypy"
	@echo "  make format         - Format code with ruff"
	@echo "  make clean          - Clean build artifacts and caches"

install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"

run:
	$(PYTHON) -m app.main

# 完工自检（Definition of Done）：任何改动完成前必须跑并全绿
check:
	$(MAKE) lint
	$(MAKE) test

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check app tests

mypy:
	$(PYTHON) -m mypy app

format:
	$(PYTHON) -m ruff format app tests
	$(PYTHON) -m ruff check --fix app tests

clean:
	rm -rf build/ dist/ *.egg-info .pytest_cache/ .mypy_cache/ .ruff_cache/
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete
