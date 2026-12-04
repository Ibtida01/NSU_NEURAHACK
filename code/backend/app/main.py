"""FastAPI entry point: `uvicorn app.main:app` from code/backend."""
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import config, db, engine_adapter, ingest, pipeline
from .api import cases, data, ops, queue
from .obs import LATENCY, REQUESTS, event


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.connect()
    if not db.get_records("dma_master"):
        try:
            ingest.load_starter()
        except FileNotFoundError as exc:  # app still starts; System Health shows 0 rows, upload via /ingest
            event("starter_data_missing", error=str(exc), data_dir=str(config.DATA_DIR))
    if config.ENGINE == "nrw" and not config.USE_MOCK:
        if engine_adapter.start():
            engine_adapter.catch_up()  # restart with a persisted DB: bring the fresh engine to the same state
        else:
            event("engine_unavailable", fallback=config.MODEL_PACKAGE)  # plug-in/mock path keeps the app usable
    pipeline.run("startup")
    event("startup", model_package=config.MODEL_PACKAGE, roles=config.ROLES)
    yield


app = FastAPI(title="Water Loss & Leak Prioritization API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
for module in (queue, cases, data, ops):
    app.include_router(module.router)


@app.get("/metrics", include_in_schema=False)
def metrics_endpoint():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.middleware("http")
async def metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")  # route template keeps label cardinality low
    REQUESTS.labels(request.method, path, response.status_code).inc()
    LATENCY.labels(path).observe(time.perf_counter() - start)
    return response


@app.exception_handler(db.DBUnavailable)
async def db_down(_: Request, exc: db.DBUnavailable):
    event("db_unavailable", error=str(exc))
    return JSONResponse(status_code=503, content={"detail": "Database unavailable. Read-only mode: queue snapshot still served."})
