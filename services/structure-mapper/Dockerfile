# Build from REPO ROOT:  docker build -t cgx-structure-mapper -f services/structure-mapper/Dockerfile .
FROM python:3.11-slim

RUN pip install --no-cache-dir numpy scipy

WORKDIR /app
COPY packages/cgen-core /app/packages/cgen-core
COPY services/structure-mapper /app/services/structure-mapper
COPY data /app/data

RUN pip install --no-cache-dir -e /app/packages/cgen-core \
    -r /app/services/structure-mapper/requirements.txt

WORKDIR /app/services/structure-mapper
EXPOSE 8204
CMD ["uvicorn", "structure_mapper.main:app", "--host", "0.0.0.0", "--port", "8204"]
