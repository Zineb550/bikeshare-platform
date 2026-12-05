# One image for the Python services (collector, scheduler, dashboard); the
# command differs per service in docker-compose.yml.
FROM python:3.12.10-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY common/ common/
COPY collector/ collector/
COPY loaders/ loaders/
COPY scheduler/ scheduler/
COPY dbt/ dbt/
COPY app/ app/

# Parse the dbt project once at build time so a broken project fails the build.
RUN cd dbt && WAREHOUSE_PATH=/tmp/parse.duckdb dbt parse --profiles-dir . && rm -rf /tmp/parse.duckdb logs
