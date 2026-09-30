# Build from REPO ROOT:  docker build -t cgx-acmg-aggregator -f services/acmg-aggregator/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/acmg-aggregator /app/services/acmg-aggregator
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/acmg-aggregator/requirements.txt

WORKDIR /app/services/acmg-aggregator
EXPOSE 8207
CMD ["uvicorn", "acmg_aggregator.main:app", "--host", "0.0.0.0", "--port", "8207"]
