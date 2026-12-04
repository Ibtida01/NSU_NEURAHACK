"""FastAPI entry point: `uvicorn app.main:app` from code/backend."""
import time
import asyncio
import hmac
import os
from fastapi.concurrency import run_in_threadpool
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
    db.simulate_failure=False
    db.connect()
    pipeline.latest=None; pipeline.clock_override=None
    if not config.USE_MOCK:
        engine_adapter.start()
        engine_adapter.catch_up()
        engine_adapter.project()
        pipeline.disabled_roles = {"reports" if x=="citizen" else x for x in engine_adapter.engine.health()["disabled_roles"]}
        pipeline.force_fusion_failure = len(pipeline.disabled_roles)==4
    elif not db.get_records("dma_master"):
        ingest.load_starter()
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


_write_lock=asyncio.Lock()

@app.middleware("http")
async def consistent_state(request, call_next):
    if config.USE_MOCK: return await call_next(request)
    async with _write_lock:
        token=os.getenv("OPERATOR_WRITE_TOKEN","")
        if request.method in ("POST","PUT","PATCH","DELETE") and token and not hmac.compare_digest(request.headers.get("X-Operator-Token",""),token):
            return JSONResponse(status_code=401,content={"detail":"Operator token required"})
        if request.method not in ("POST", "PUT", "PATCH", "DELETE") or request.url.path=="/ops/db":
            return await call_next(request)
        if db.simulate_failure or (engine_adapter.engine and engine_adapter.engine.health()["read_only"]):
            return JSONResponse(status_code=503,content={"detail":"Read-only: dependency unavailable"})
        expected=request.headers.get("If-Match")
        if expected is not None and expected.strip('"')!=str(db.revision()):
            return JSONResponse(status_code=409,content={"detail":"Stale revision; refresh queue"})
        old= pipeline.latest
        old_roles=set(pipeline.disabled_roles); old_fusion=pipeline.force_fusion_failure
        old_clock=pipeline.clock_override
        try:
            await run_in_threadpool(db.begin)
            db.bump_revision()
            response=await call_next(request)
            if response.status_code>=400:
                await run_in_threadpool(db.finish,False)
                await run_in_threadpool(engine_adapter.start); await run_in_threadpool(engine_adapter.catch_up)
                pipeline.latest=old; pipeline.disabled_roles=old_roles; pipeline.force_fusion_failure=old_fusion; pipeline.clock_override=old_clock; pipeline.as_of_update(old["as_of"]) if old else None
            else: await run_in_threadpool(db.finish,True)
            return response
        except Exception as exc:
            if db._in_transaction: await run_in_threadpool(db.finish,False)
            try:
                await run_in_threadpool(engine_adapter.start); await run_in_threadpool(engine_adapter.catch_up)
                pipeline.latest=old; pipeline.disabled_roles=old_roles; pipeline.force_fusion_failure=old_fusion; pipeline.clock_override=old_clock; pipeline.as_of_update(old["as_of"]) if old else None
            except Exception:
                if engine_adapter.engine: engine_adapter.engine.mark_unavailable('journal recovery failed')
            event('transaction_failed',error=type(exc).__name__)
            return JSONResponse(status_code=409 if isinstance(exc,(ValueError,KeyError)) else 503,content={'detail':str(exc)[:200] if isinstance(exc,(ValueError,KeyError)) else 'Transaction failed; retry after recovery'})
