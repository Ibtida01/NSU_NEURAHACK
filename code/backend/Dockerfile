# Build context: repo root (needs model/ and docs/ next to code/backend/)
FROM python:3.12-slim
WORKDIR /app
COPY code/backend/requirements.txt code/backend/requirements.txt
RUN pip install --no-cache-dir -r code/backend/requirements.txt
COPY code/backend code/backend
COPY model model
COPY intelligence intelligence
RUN python intelligence/verify_engine.py intelligence
COPY docs docs
# Data_Pack baked in for hosts without volumes (Render); docker compose still mounts it over /data.
COPY intelligence/Data_Pack /data
RUN mkdir -p /state
WORKDIR /app/code/backend
ENV DATA_DIR=/data DB_PATH=/state/app-v41.db PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.getenv(\"PORT\", \"8000\")}/health')"
# Render sets $PORT; local Docker keeps 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
