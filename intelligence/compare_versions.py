"""Paired synthetic comparison with the frozen first engine. No learned claims."""
from pathlib import Path
from datetime import timedelta
import json, random
from evaluation.reference_v1 import Engine as V1
from evaluation.reference_v2 import Engine as V2
from neura_ai.engine import dt, iso
ROOT=Path(__file__).resolve().parent; D='DMA-UTT-011'; results=[]
for seed in range(12):
    for kind in ('steady','single_spike','persistent_weak','recovery','demand_only','billing_only','obvious_loss'):
        for version,Engine in [('v1',V1),('v2',V2)]:
            e=Engine(data_dir=ROOT/'Data_Pack',seed=seed); anchor=max((r for r in e.rows('dma_metrics') if r['dma_id']==D),key=lambda x:x['ts']); rng=random.Random(seed+500); base_n=anchor['night_flow_kl_h']; base_c=anchor['metered_consumption_kl']; base_i=anchor['inflow_kl']; t0=dt(anchor['ts'])
            for j in range(1,5):
                e.clock=t0+timedelta(days=j,hours=6);n=base_n*(1+rng.uniform(-.008,.008)); c=base_c; inf=base_i; flags=['ok']
                if kind=='single_spike' and j==4:n*=1.095
                if kind=='persistent_weak' or (kind=='recovery' and j<4):n*=1.085
                if kind=='demand_only':c*=1.16;inf+=c-base_c
                if kind=='billing_only' and j==4:c*=1.4;flags=['billing_batch']
                if kind=='obvious_loss':n*=1.4;inf+=55
                assert not e.ingest('dma_metrics',[{**anchor,'ts':iso(t0+timedelta(days=j)),'night_flow_kl_h':n,'metered_consumption_kl':c,'inflow_kl':inf,'data_quality_flags':flags}],'comparison_fixture')['rejected']
            t=e.temporal(D);q=next(x for x in e.rank()['queue'] if x['dma_id']==D)
            results.append({'seed':seed,'kind':kind,'version':version,'temporal_score':t['score'],'flagged':t['score']>=.25,'pattern':t['pattern'],'confidence':q['confidence'],'next_step':q['next_step']})
summary=[]
for kind in sorted(set(r['kind'] for r in results)):
    summary.append({'case':kind,**{v:sum(r['flagged'] for r in results if r['version']==v and r['kind']==kind) for v in ('v1','v2')},'runs_per_version':12})
out={'note':'Paired engineered sequences, not a blind benchmark or field performance. Flagged means temporal score >= .25 (investigation signal, not leak proof).','summary':summary,'runs':results}
(ROOT/'evidence'/'version_comparison.json').write_text(json.dumps(out,indent=2));print(json.dumps(summary,indent=2))
