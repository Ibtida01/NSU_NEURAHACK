# Build context: repo root (needs model/ and docs/ next to code/backend/)
FROM python:3.12-slim
WORKDIR /app
COPY code/backend/requirements.txt code/backend/requirements.txt
RUN pip install --no-cache-dir -r code/backend/requirements.txt
COPY code/backend code/backend
COPY model model
COPY engine/nrw_engine engine/nrw_engine
COPY docs docs
WORKDIR /app/code/backend
ENV DATA_DIR=/data DB_PATH=/state/app.db PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
