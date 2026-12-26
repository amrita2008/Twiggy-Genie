# Twiggy Genie developer commands.
# Run "make help" for the target list.

SHELL := /bin/sh
.DEFAULT_GOAL := help

UV ?= uv
COMPOSE := docker compose --env-file .env --project-directory . -f deploy/docker-compose.yml

.PHONY: help up down logs migrate seed test lint format typecheck audit check backup smoke

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

.env:
	@cp .env.example .env
	@echo "Created .env from .env.example. Edit it before any non-local use."

up: .env ## Start PostgreSQL and the API with Docker Compose (builds the image)
	$(COMPOSE) up -d --build

down: ## Stop the Compose stack (keeps the database volume)
	$(COMPOSE) down

logs: ## Follow logs from all Compose services
	$(COMPOSE) logs -f --tail=200

migrate: .env ## Apply Alembic migrations inside the running API container
	$(COMPOSE) exec -T api alembic upgrade head

seed: .env ## Load the dataset into the database using the API image
	$(COMPOSE) run --rm -v ./data:/app/data:ro api python -m scripts.seed

test: ## Run the pytest suite
	$(UV) run --frozen pytest

lint: ## Run ruff lint checks
	$(UV) run --frozen ruff check .

evals: ## Run all evaluation layers (A deterministic; live B/C when configured)
	$(UV) run --frozen python -m evals.run_evals --layer all --verbose

evals-layer-a: ## Run Layer A deterministic tests only
	$(UV) run --frozen python -m evals.run_evals --layer A --verbose

evals-layer-b: ## Run Layer B AI evaluation (requires GEMINI_API_KEY)
	$(UV) run --frozen python -m evals.run_evals --layer B --verbose

evals-layer-c: ## Run Layer C adversarial evaluation
	$(UV) run --frozen python -m evals.run_evals --layer C --verbose

format: ## Format code and apply safe lint fixes with ruff
	$(UV) run --frozen ruff format .
	$(UV) run --frozen ruff check --fix .

typecheck: ## Run mypy over the application and tests
	$(UV) run --frozen mypy app tests

audit: ## Audit Python dependencies with pip-audit
	$(UV) run --frozen pip-audit

check: lint typecheck test ## Run lint, typecheck and tests in sequence

backup: .env ## Create a timestamped database backup
	./deploy/backup.sh

smoke: .env ## Run the production smoke test (set BASE_URL and SMOKE_TOKEN)
	BASE_URL=$${BASE_URL:-http://127.0.0.1} ./deploy/smoke.sh

evals-all: evals ## Alias for the full evaluation run
