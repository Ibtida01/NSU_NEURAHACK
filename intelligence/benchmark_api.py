"""Run against the teammate's deployed read-only JSON prioritization endpoint."""
import argparse, concurrent.futures, json, math, statistics, time, urllib.request
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('url'); p.add_argument('--requests',type=int,default=200); p.add_argument('--concurrency',type=int,default=8); p.add_argument('--out',default='evidence/api_benchmark.json'); a=p.parse_args()
if a.requests<1 or a.concurrency<1: p.error('positive counts required')
def run(_):
    t=time.perf_counter(); err=None
    try:
        with urllib.request.urlopen(a.url,timeout=10) as r:
            payload=json.load(r)
            if not isinstance(payload.get('queue'),list) or not payload['queue']: raise ValueError('missing nonempty queue')
    except Exception as e: err=type(e).__name__
    return (time.perf_counter()-t)*1000,err
start=time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=a.concurrency) as ex: rows=list(ex.map(run,range(a.requests)))
elapsed=time.perf_counter()-start; errors=[e for _,e in rows if e]; l=sorted(t for t,e in rows if not e)
def pct(p): return round(l[math.ceil(len(l)*p)-1],2) if l else None
out={'scope':'HTTP GET of deployed prioritization endpoint','requests':a.requests,'concurrency':a.concurrency,'successes':len(l),'errors':len(errors),'error_types':{e:errors.count(e) for e in set(errors)},'error_rate':len(errors)/a.requests,'elapsed_seconds':round(elapsed,3),'throughput_per_second':round(a.requests/elapsed,2),'p50_ms':pct(.50),'p95_ms':pct(.95),'p99_ms':pct(.99)}
path=Path(a.out); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(out,indent=2)); print(json.dumps(out,indent=2))
