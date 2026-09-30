# Build from REPO ROOT:  docker build -t cgx-frequency-annotator -f services/frequency-annotator/Dockerfile .
FROM python:3.11-slim

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/frequency-annotator /app/services/frequency-annotator
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/frequency-annotator/requirements.txt

WORKDIR /app/services/frequency-annotator
EXPOSE 8206
CMD ["uvicorn", "frequency_annotator.main:app", "--host", "0.0.0.0", "--port", "8206"]
