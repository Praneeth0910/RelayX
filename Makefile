PYTHON ?= python
PIP ?= $(PYTHON) -m pip
RUFF ?= ruff
ALEMBIC ?= alembic

.PHONY: backend-install backend-test backend-lint backend-format-check db-up db-migrate api-run compose-up compose-down

backend-install:
	$(PIP) install -e "backend[dev]"

backend-test:
	$(PYTHON) -m pytest -c backend/pyproject.toml backend/tests

backend-lint:
	$(RUFF) check --config backend/pyproject.toml backend

backend-format-check:
	$(RUFF) format --check --config backend/pyproject.toml backend

db-up:
	docker compose up -d db

db-migrate:
	$(ALEMBIC) -c backend/alembic.ini upgrade head

api-run:
	PYTHONPATH=backend uvicorn app.main:app --reload

compose-up:
	docker compose up --build

compose-down:
	docker compose down
