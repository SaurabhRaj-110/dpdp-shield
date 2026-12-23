PYTHON ?= python3
PY = .venv/bin/python
.PHONY: setup demo test eval lint
setup: .venv/ready
.venv/ready: pyproject.toml
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q -e '.[dev]'
	touch $@
demo: setup
	$(PY) -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-server-header
test: setup
	$(PY) -m pytest -q
eval: setup
	$(PY) -m eval.run_eval
	$(PY) scripts/render_readme.py
lint: setup
	.venv/bin/ruff check app eval tests scripts
	.venv/bin/ruff format --check app eval tests scripts
