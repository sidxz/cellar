# ============================================================================
# Cellar Development Makefile
# ============================================================================
# Quick reference:
#   make up        — start Postgres + Valkey, run migrations
#   make dev       — install deps, start backend + frontend in background
#   make stop      — stop backend + frontend dev servers
#   make test      — run all backend unit tests + import-linter
#   make nuke      — destroy everything (volumes, containers) and start fresh
#   make restart   — nuke + up + dev
#
# Secrets are read from .env (gitignored). Copy .env.example to .env and fill in.
# ============================================================================

# Load .env into Make variables (if the file exists)
ifneq (,$(wildcard ./.env))
  include .env
  export
endif

BACKEND  := cd backend
FRONTEND := cd frontend
LOGDIR   := .logs
# WeasyPrint (PDF export) loads Pango and GObject with dlopen. On macOS, uv's Python does not
# search Homebrew's lib dir, and SIP strips DYLD_* from make and /bin/sh, so the path rides on
# each command that can render a PDF. Needs `brew install pango`.
ifeq ($(shell uname -s),Darwin)
  UV := DYLD_FALLBACK_LIBRARY_PATH=$(shell brew --prefix 2>/dev/null)/lib:/usr/local/lib:/usr/lib uv
else
  UV := uv
endif
COMPOSE_INFRA := docker compose -f docker-compose.infra.yml
COMPOSE_PROD  := docker compose -f docker-compose.infra.yml -f docker-compose.prod.yml $(if $(CLASSIFIER),-f docker-compose.classifier.yml)
# Compose names built images <project>-<service>, reading COMPOSE_PROJECT_NAME from
# .env, which can differ from the directory name. Mirror that so the scan targets the
# image compose actually built; fall back to the directory name.
IMAGE_PREFIX := $(shell sed -n 's/^COMPOSE_PROJECT_NAME=//p' .env 2>/dev/null)
IMAGE_PREFIX := $(if $(IMAGE_PREFIX),$(IMAGE_PREFIX),$(notdir $(CURDIR)))

.PHONY: help up down install dev dev-be dev-fe dev-worker stop migrate test test-api test-all lint security-scan nuke restart status logs logs-dev prod-up prod-down prod-logs prod-pull export-data import-data

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

# ── Infrastructure ─────────────────────────────────────────────

up: ## Start infra (Postgres + Valkey + Infisical + Temporal), run migrations, bootstrap secrets
	$(COMPOSE_INFRA) up -d
	@echo "Waiting for Postgres to be healthy..."
	@until $(COMPOSE_INFRA) exec postgres pg_isready -U cellar -q 2>/dev/null; do sleep 1; done
	@echo "Postgres ready"
	$(BACKEND) && uv run alembic upgrade head
	@echo "Migrations applied"
	@./scripts/bootstrap-infisical.sh

down: ## Stop all containers (keep data)
	$(COMPOSE_INFRA) down

status: ## Show container status
	$(COMPOSE_INFRA) ps

logs: ## Tail container logs
	$(COMPOSE_INFRA) logs -f postgres valkey infisical temporal

# ── Dependencies ──────────────────────────────────────────────

install: ## Install all dependencies (backend + frontend)
	$(BACKEND) && uv sync
	$(FRONTEND) && pnpm install

# ── Development Servers ────────────────────────────────────────

dev: install stop migrate ## Install deps, stop old instances, run migrations, start backend + worker + frontend
	@mkdir -p $(LOGDIR)
	@pkill -f "cellar.infrastructure.temporal.worker" 2>/dev/null || true
	@lsof -ti:8000 | xargs kill 2>/dev/null || true
	@lsof -ti:3000 | xargs kill 2>/dev/null || true
	@sleep 1
	@echo "Starting backend on :8000..."
	@nohup sh -c 'eval "$$(scripts/build-info.sh backend | sed s/^/export\ APP_/)" && $(BACKEND) && $(UV) run uvicorn cellar.interface.app:app --reload --port 8000' \
		> $(LOGDIR)/backend.log 2>&1 & echo "$$!" > $(LOGDIR)/backend.pid
	@echo "Starting Temporal worker..."
	@nohup sh -c '$(BACKEND) && $(UV) run python -m cellar.infrastructure.temporal.worker' \
		> $(LOGDIR)/worker.log 2>&1 & echo "$$!" > $(LOGDIR)/worker.pid
	@echo "Starting frontend on :3000..."
	@nohup sh -c 'eval "$$(scripts/build-info.sh frontend | sed s/^/export\ APP_/)" && $(FRONTEND) && pnpm dev' \
		> $(LOGDIR)/frontend.log 2>&1 & echo "$$!" > $(LOGDIR)/frontend.pid
	@sleep 1
	@echo ""
	@echo "  Backend:  http://localhost:8000  (PID $$(cat $(LOGDIR)/backend.pid))"
	@echo "  Worker:   Temporal worker        (PID $$(cat $(LOGDIR)/worker.pid))"
	@echo "  Frontend: http://localhost:3000  (PID $$(cat $(LOGDIR)/frontend.pid))"
	@echo ""
	@echo "  make logs-dev  — tail server output"
	@echo "  make stop      — stop all servers"

dev-be: ## Start backend only
	@mkdir -p $(LOGDIR)
	@nohup sh -c 'eval "$$(scripts/build-info.sh backend | sed s/^/export\ APP_/)" && $(BACKEND) && $(UV) run uvicorn cellar.interface.app:app --reload --port 8000' \
		> $(LOGDIR)/backend.log 2>&1 & echo "$$!" > $(LOGDIR)/backend.pid
	@echo "Backend started on :8000 (PID $$(cat $(LOGDIR)/backend.pid))"

dev-fe: ## Start frontend only
	@mkdir -p $(LOGDIR)
	@nohup sh -c 'eval "$$(scripts/build-info.sh frontend | sed s/^/export\ APP_/)" && $(FRONTEND) && pnpm dev' \
		> $(LOGDIR)/frontend.log 2>&1 & echo "$$!" > $(LOGDIR)/frontend.pid
	@echo "Frontend started on :3000 (PID $$(cat $(LOGDIR)/frontend.pid))"

dev-worker: ## Start Temporal worker only (kills existing first)
	@pkill -f "cellar.infrastructure.temporal.worker" 2>/dev/null || true
	@sleep 1
	@mkdir -p $(LOGDIR)
	@nohup sh -c '$(BACKEND) && $(UV) run python -m cellar.infrastructure.temporal.worker' \
		> $(LOGDIR)/worker.log 2>&1 & echo "$$!" > $(LOGDIR)/worker.pid
	@echo "Temporal worker started (PID $$(cat $(LOGDIR)/worker.pid))"

stop: ## Stop backend + worker + frontend dev servers
	@if [ -f $(LOGDIR)/backend.pid ] && kill -0 $$(cat $(LOGDIR)/backend.pid) 2>/dev/null; then \
		kill $$(cat $(LOGDIR)/backend.pid) 2>/dev/null; \
		echo "Backend stopped (PID $$(cat $(LOGDIR)/backend.pid))"; \
	fi
	@if [ -f $(LOGDIR)/worker.pid ] && kill -0 $$(cat $(LOGDIR)/worker.pid) 2>/dev/null; then \
		kill $$(cat $(LOGDIR)/worker.pid) 2>/dev/null; \
		echo "Worker stopped (PID $$(cat $(LOGDIR)/worker.pid))"; \
	fi
	@if [ -f $(LOGDIR)/frontend.pid ] && kill -0 $$(cat $(LOGDIR)/frontend.pid) 2>/dev/null; then \
		kill $$(cat $(LOGDIR)/frontend.pid) 2>/dev/null; \
		echo "Frontend stopped (PID $$(cat $(LOGDIR)/frontend.pid))"; \
	fi
	@rm -f $(LOGDIR)/backend.pid $(LOGDIR)/frontend.pid $(LOGDIR)/worker.pid
	@lsof -ti:8000 | xargs kill 2>/dev/null || true
	@lsof -ti:3000 | xargs kill 2>/dev/null || true

logs-dev: ## Tail dev server logs
	@tail -f $(LOGDIR)/backend.log $(LOGDIR)/worker.log $(LOGDIR)/frontend.log 2>/dev/null || \
		echo "No logs found. Run 'make dev' first."

logs-worker: ## Tail Temporal worker logs
	@tail -f $(LOGDIR)/worker.log 2>/dev/null || echo "No worker log. Run 'make dev-worker' first."

migrate: ## Run Alembic migrations
	$(BACKEND) && uv run alembic upgrade head

import-demo-data: ## Load demo data (requires `make up`). Optional: WORKSPACE_ID=<uuid>
	cd backend && WORKSPACE_ID=$(WORKSPACE_ID) uv run python ../demo-data/load.py

export-data: ## Export this machine's real data to a bundle (see REPLICATION.md). Optional: BUNDLE=<path>
	@mkdir -p snapshots
	$(BACKEND) && uv run python scripts/replicate.py export "$(abspath $(or $(BUNDLE),snapshots/cellar-$(shell date +%Y-%m-%d).tar.gz))"

import-data: ## Import a bundle into this machine. Required: BUNDLE=<path>. Optional: ARGS="--truncate"
	@test -n "$(BUNDLE)" || { echo "usage: make import-data BUNDLE=path/to/bundle.tar.gz"; exit 1; }
	$(BACKEND) && uv run python scripts/replicate.py import "$(abspath $(BUNDLE))" $(ARGS)

# ── Testing ────────────────────────────────────────────────────

test: ## Run unit tests + import-linter
	$(BACKEND) && $(UV) run pytest tests/unit/ -v --tb=short && uv run lint-imports

test-api: ## Run API tests (requires `make up`)
	$(BACKEND) && $(UV) run pytest tests/api/ -v --tb=short

test-all: ## Run all tests
	$(BACKEND) && $(UV) run pytest -v --tb=short && uv run lint-imports

lint: ## Run import-linter only
	$(BACKEND) && uv run lint-imports

security-scan: ## Trivy gate before a release: repo lockfiles + secrets, then both images; fails on fixable HIGH/CRITICAL
	@command -v trivy >/dev/null || { echo "trivy is not installed: brew install trivy"; exit 1; }
	trivy fs --scanners vuln,secret --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 \
	  --skip-dirs node_modules,.venv,.next,.claude,snapshots,backend/data,.logs .
	$(COMPOSE_INFRA) -f docker-compose.yml build --pull backend frontend
	trivy image --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 $(IMAGE_PREFIX)-backend
	trivy image --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 $(IMAGE_PREFIX)-frontend

# ── Cleanup ────────────────────────────────────────────────────

nuke: stop ## Destroy containers, volumes, and all data
	$(COMPOSE_INFRA) down -v --remove-orphans
	rm -rf $(LOGDIR)
	rm -f .infisical-bootstrapped
	@sed -i '' '/^INFISICAL_/d' .env 2>/dev/null || true
	@echo "All containers and volumes removed"

restart: nuke up dev ## Nuke + start fresh + dev servers

# ── Production (GHCR images) ───────────────────────────────────

prod-pull: ## Pull the prod images from GHCR (CELLAR_TAG=<tag>, default latest)
	$(COMPOSE_PROD) pull

prod-up: ## Start the prod stack from GHCR images (runs migrations first; CLASSIFIER=1 adds the assay classifier)
	$(COMPOSE_PROD) up -d
	@echo "Prod stack up. Backend :8000  Frontend :3000  (tag: $${CELLAR_TAG:-latest})"

prod-down: ## Stop the prod stack (keep data)
	$(COMPOSE_PROD) down

prod-logs: ## Tail prod app logs
	$(COMPOSE_PROD) logs -f migrate backend temporal-worker frontend
