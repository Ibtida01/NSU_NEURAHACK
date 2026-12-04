import json

from fastapi import APIRouter, HTTPException, UploadFile

from .. import batches, db, engine_adapter, ingest, pipeline

router = APIRouter(tags=["data"])
MAX_UPLOAD = 5 * 1024 * 1024


@router.post("/ingest/{entity}")
async def upload(entity: str, file: UploadFile):
    if entity not in ingest.ENTITIES:
        raise HTTPException(400, f"unknown entity '{entity}'. Allowed: {sorted(ingest.ENTITIES)}")
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "file larger than 5 MB")
    try:
        result = engine_adapter.ingest_bytes(entity, content, file.filename or "upload") if engine_adapter.engine is not None else ingest.ingest_bytes(entity, content, file.filename or "upload")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, f"could not parse file: {exc}")
    pipeline.run(f"upload {entity}")
    return result


@router.get("/ingest/summary")
def summary():
    accepted = db.q("SELECT entity, COUNT(*) AS rows, SUM(generated) AS generated, MAX(ingested_at) AS last_ingest "
                    "FROM records GROUP BY entity")
    accepted.append({**db.q("SELECT COUNT(*) AS rows, MAX(updated_at) AS last_ingest FROM cases", one=True),
                     "entity": "work_orders", "generated": 0})
    rejected = db.q("SELECT entity, COUNT(*) AS rows FROM rejects GROUP BY entity")
    by_source = db.q("SELECT source, SUM(n_ok) AS accepted, SUM(n_bad) AS rejected FROM ("
                     " SELECT source, COUNT(*) AS n_ok, 0 AS n_bad FROM records WHERE generated=0 GROUP BY source"
                     " UNION ALL SELECT source, 0, COUNT(*) FROM rejects GROUP BY source) GROUP BY source ORDER BY source")
    gen = engine_adapter.generated_history()
    if gen is None:  # mock / plug-in mode: generated rows live in our own records table
        g = db.q("SELECT COUNT(*) AS rows, MIN(json_extract(data,'$.ts')) AS 'from', MAX(json_extract(data,'$.ts')) AS 'to', "
                 "COUNT(DISTINCT json_extract(data,'$.dma_id')) AS dmas FROM records WHERE entity='dma_metrics' AND generated=1", one=True)
        gen = dict(g) if g else None
    return {"accepted": accepted, "rejected": rejected, "by_source": by_source, "generated_history": gen}


@router.get("/ingest/rejects")
def rejects():
    rows = db.q("SELECT * FROM rejects ORDER BY id DESC LIMIT 200")
    return [{**r, "reasons": json.loads(r["reasons"]), "raw": json.loads(r["raw"])} for r in rows]


@router.get("/batches")
def list_batches():
    return batches.list_batches()


@router.post("/batches/{batch_id}/ingest")
def ingest_batch(batch_id: str):
    if batch_id not in batches.BATCHES:
        raise HTTPException(404, f"unknown batch '{batch_id}'")
    return batches.run_batch(batch_id)
