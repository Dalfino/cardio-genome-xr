# Build from REPO ROOT:  docker build -t cgx-report-builder -f services/report-builder/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/report-builder /app/services/report-builder
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/report-builder/requirements.txt

WORKDIR /app/services/report-builder
EXPOSE 8208
CMD ["uvicorn", "report_builder.main:app", "--host", "0.0.0.0", "--port", "8208"]
