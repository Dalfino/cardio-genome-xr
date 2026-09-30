# Build from REPO ROOT:  docker build -t cgx-splice-scorer -f services/splice-scorer/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/splice-scorer /app/services/splice-scorer
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/splice-scorer/requirements.txt

WORKDIR /app/services/splice-scorer
EXPOSE 8205
CMD ["uvicorn", "splice_scorer.main:app", "--host", "0.0.0.0", "--port", "8205"]
