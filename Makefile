# Postgres connection used by the ETL, dbt and the dashboard.
export PGHOST ?= localhost
export PGPORT ?= 5432
export PGUSER ?= analytics
export PGPASSWORD ?= analytics
export PGDATABASE ?= detention
DATABASE_URL ?= postgresql://$(PGUSER):$(PGPASSWORD)@$(PGHOST):$(PGPORT)/$(PGDATABASE)

DRIVERS ?= 25
DAYS ?= 60

.PHONY: install db data etl dbt pipeline dashboard test lint docs clean

install:
	pip install -r requirements-dev.txt

db:
	docker compose up -d db

data:          ## generate synthetic raw data
	python generator/generate.py --drivers $(DRIVERS) --days $(DAYS) --out data/raw

etl:           ## clean pings, detect visits, load Postgres
	python -m etl.pipeline --raw data/raw --out data/processed --database-url $(DATABASE_URL)

dbt:           ## build + test the warehouse
	cd dbt && dbt seed --profiles-dir . && dbt build --profiles-dir .

pipeline: data etl dbt

dashboard:
	streamlit run dashboard/app.py

test:
	pytest --cov --cov-report=term-missing

lint:
	ruff check .
	cd dbt && dbt parse --profiles-dir .

docs:          ## browse model lineage at http://localhost:8080
	cd dbt && dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir . --port 8080

clean:
	rm -rf data/raw data/processed dbt/target dbt/logs
