PY := venv/bin/python
MANAGE := $(PY) manage.py

.PHONY: help infra infra-down migrate web worker runner processor pipeline frontend test

help:
	@echo "make infra      start Postgres, Redis, Redpanda (docker compose)"
	@echo "make migrate    apply database migrations"
	@echo "make web        API + WebSockets on :8000"
	@echo "make worker     Celery worker (AI briefings)"
	@echo "make runner     session runner (FastF1 -> Kafka)"
	@echo "make processor  stream processor (Kafka -> decisions)"
	@echo "make frontend   React pit wall on :5173"
	@echo "make test       run the test suite"

infra:
	docker compose up -d

infra-down:
	docker compose down

migrate:
	$(MANAGE) migrate

web:
	$(MANAGE) runserver 8000

worker:
	venv/bin/celery -A core worker -l info

runner:
	$(MANAGE) run_runner

processor:
	$(MANAGE) run_processor

# runner + processor in one process (still through Kafka); add ARGS=--memory to skip Kafka
pipeline:
	$(MANAGE) run_pipeline $(ARGS)

frontend:
	cd frontend && npm run dev

test:
	$(MANAGE) test engine domains ingestion --noinput
