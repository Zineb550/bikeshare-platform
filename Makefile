# Shortcuts for the commands in the README. Needs GNU make (Linux, macOS, or Windows with make installed).

.PHONY: up down logs test format lint dbt-build dbt-docs

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f scheduler

test:
	docker compose run --rm --no-deps -v "$(CURDIR):/src" -w /src scheduler python -m pytest -p no:cacheprovider

format:
	ruff format .

lint:
	ruff check .

dbt-build:
	docker compose exec scheduler sh -c "cd dbt && dbt build --profiles-dir ."

dbt-docs:
	docker compose exec scheduler sh -c "cd dbt && dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0 --no-browser"
