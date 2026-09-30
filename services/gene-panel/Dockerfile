# Build from REPO ROOT:  docker build -t cgx-gene-panel -f services/gene-panel/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/gene-panel /app/services/gene-panel
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/gene-panel/requirements.txt

WORKDIR /app/services/gene-panel
EXPOSE 8202
CMD ["uvicorn", "gene_panel.main:app", "--host", "0.0.0.0", "--port", "8202"]
