# ============================================================
# Email Wake-Up Agent — developer commands
# ============================================================

.PHONY: help build up down logs ps migrate revision seed test fmt lint shell \
        api-shell worker-shell db-shell psql redis-cli clean prod-up prod-down

help:
	@echo "Email Wake-Up Agent — common commands"
	@echo ""
	@echo "  make build         Build all docker images"
	@echo "  make up            Start the full stack (postgres, redis, api, worker, frontend)"
	@echo "  make down          Stop the stack"
	@echo "  make logs          Tail logs from all services"
	@echo "  make ps            Show service status"
	@echo "  make migrate       Run alembic upgrade head"
	@echo "  make revision m=.. Generate a new alembic revision (m='message')"
	@echo "  make seed          Populate demo prospects/threads"
	@echo "  make test          Run backend tests"
	@echo "  make fmt           Format code (ruff + prettier)"
	@echo "  make lint          Lint code"
	@echo "  make api-shell     Shell into api container"
	@echo "  make worker-shell  Shell into worker container"
	@echo "  make psql          Open psql to the dev database"
	@echo "  make redis-cli     Open redis-cli to the dev redis"
	@echo "  make clean         Remove containers + volumes (DESTRUCTIVE)"
	@echo "  make prod-up       Run production-shape stack locally"
	@echo "  make prod-down     Stop production-shape stack"

# ---------------- Dev stack ----------------

build:
	docker compose build

up:
	docker compose up -d
	@echo "API:      http://localhost:8000"
	@echo "Frontend: http://localhost:5173"
	@echo "Docs:     http://localhost:8000/docs"

down:
	docker compose down

logs:
	docker compose logs -f --tail=200

ps:
	docker compose ps

# ---------------- DB ----------------

migrate:
	docker compose run --rm api alembic upgrade head

revision:
	@if [ -z "$(m)" ]; then echo "Usage: make revision m='your message'"; exit 1; fi
	docker compose run --rm api alembic revision --autogenerate -m "$(m)"

seed:
	docker compose run --rm api python -m scripts.seed_demo

# ---------------- Quality ----------------

test:
	docker compose run --rm api pytest -v

fmt:
	docker compose run --rm api ruff format .
	docker compose run --rm api ruff check --fix .
	cd frontend && npm run fmt 2>/dev/null || true

lint:
	docker compose run --rm api ruff check .
	docker compose run --rm api mypy app

# ---------------- Shells ----------------

api-shell:
	docker compose exec api bash

worker-shell:
	docker compose exec worker bash

psql:
	docker compose exec postgres psql -U app -d autoemail

redis-cli:
	docker compose exec redis redis-cli

# ---------------- Cleanup ----------------

clean:
	docker compose down -v
	@echo "Removed containers + volumes."

# ---------------- Production parity (local) ----------------

prod-up:
	docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

prod-down:
	docker compose -f docker-compose.yml -f docker-compose.prod.yml down
