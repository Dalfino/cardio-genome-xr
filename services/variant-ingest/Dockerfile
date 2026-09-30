# Build from REPO ROOT:  docker build -t cgx-variant-ingest -f services/variant-ingest/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/variant-ingest /app/services/variant-ingest
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/variant-ingest/requirements.txt

WORKDIR /app/services/variant-ingest
EXPOSE 8201
CMD ["uvicorn", "variant_ingest.main:app", "--host", "0.0.0.0", "--port", "8201"]
