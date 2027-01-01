FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt requirements-local.txt ./
RUN pip install --upgrade pip && pip install -r requirements-local.txt

COPY app ./app
COPY data ./data
COPY frontend ./frontend
COPY scripts/build_index.py ./scripts/build_index.py

# Ensure startup auto-builds vector index cleanly inside container
RUN rm -rf ./data/chroma_db

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
