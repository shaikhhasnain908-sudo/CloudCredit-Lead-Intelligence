.PHONY: help setup migrate run-api run-web test docker-up docker-down

help:
	@echo "CloudCredit Lead Intelligence — Available Commands"
	@echo "  make setup       Create backend venv and install Python dependencies"
	@echo "  make migrate     Apply Alembic database migrations"
	@echo "  make run-api     Start FastAPI backend on http://localhost:8000"
	@echo "  make run-web     Start Next.js frontend placeholder on http://localhost:3000"
	@echo "  make test        Run backend pytest suite"
	@echo "  make docker-up   Start postgres, api, and web via Docker Compose"
	@echo "  make docker-down Stop Docker Compose services"

setup:
	cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt

migrate:
	cd backend && alembic upgrade head

run-api:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run-web:
	cd frontend && npm run dev

test:
	cd backend && pytest -v

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
