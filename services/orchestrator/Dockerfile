# Build from REPO ROOT:  docker build -t cgx-orchestrator -f services/orchestrator/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services /app/services
COPY scripts /app/scripts
COPY data /app/data
COPY eval /app/eval

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/orchestrator/requirements.txt \
    -r /app/services/esm-scorer/requirements.txt \
    -r /app/services/structure-mapper/requirements.txt \
    -r /app/services/splice-scorer/requirements.txt \
    -r /app/services/variant-ingest/requirements.txt \
    -r /app/services/acmg-aggregator/requirements.txt \
    -r /app/services/report-builder/requirements.txt

WORKDIR /app/services/orchestrator
EXPOSE 8280
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8280"]
