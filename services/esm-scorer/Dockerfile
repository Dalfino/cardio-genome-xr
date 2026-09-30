# Build from REPO ROOT:  docker build -t cgx-esm-scorer -f services/esm-scorer/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/esm-scorer /app/services/esm-scorer
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/esm-scorer/requirements.txt

WORKDIR /app/services/esm-scorer
EXPOSE 8203
CMD ["uvicorn", "esm_scorer.main:app", "--host", "0.0.0.0", "--port", "8203"]
