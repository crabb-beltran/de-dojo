# Shortcuts for the demo (run from orchestration/ in WSL2/Linux/macOS).
.PHONY: up down logs break-late break-corrupt fix reset trigger test

up:            ## start Airflow on http://localhost:8080
	@test -f .env || (cp .env.example .env && echo "created .env from .env.example")
	@sed -i "s/^AIRFLOW_UID=.*/AIRFLOW_UID=$$(id -u)/" .env
	docker compose up -d
	@echo "Airflow UI -> http://localhost:8080 (admin/admin unless changed in .env)"

down:          ## stop everything (keeps the metadata volume)
	docker compose down

logs:
	docker compose logs -f airflow-scheduler

break-late:    ## incident 1: payments export never arrives
	./scripts/break.sh late
break-corrupt: ## incident 2: export arrives malformed
	./scripts/break.sh corrupt
fix:           ## the valid export arrives
	./scripts/fix.sh
reset:         ## put the test user back on 'pending approval'
	./scripts/reset_test_user.sh

trigger:       ## run the DAG now (unpauses it first)
	docker compose exec airflow-scheduler airflow dags unpause approve_paid_users
	docker compose exec airflow-scheduler airflow dags trigger approve_paid_users

test:          ## unit tests for the DAG logic (no Airflow needed)
	python -m pytest -q tests
