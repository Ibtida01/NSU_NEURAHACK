"""Compare both statistical temporal detectors on the third teammate's generator.
No calibration or threshold selection is done on these cases.
"""
import argparse, copy, json, sys, time
from pathlib import Path
from collections import defaultdict, Counter
import numpy as np
import pandas as pd
from evaluation.reference_v3 import Engine
from neura_ai.engine import iso
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'evaluation'/'teammate_original'))
from nrw_engine import synth
from nrw_engine.state import EngineState
from nrw_engine.features import compute_temporal_features
from nrw_engine.roles.temporal import run

def main():
    p=argparse.ArgumentParser();p.add_argument('--cases',type=int,default=100);p.add_argument('--seed',type=int,default=581203);a=p.parse_args()
    rng=np.random.default_rng(a.seed);start=time.perf_counter();base=Engine();d='DMA-UTT-011';counts=defaultdict(Counter);results=[]
    for kind in synth.METRIC_CLASSES+['small_leak']:
        for j in range(a.cases):
            rows,info=synth.metric_rows(d,rng,kind);df=synth.metrics_frame(rows);peer=run(compute_temporal_features(EngineState(),d,synth.T0,df),synth.T0,use_iforest=False)
            e=copy.copy(base);e.data={k:dict(v) for k,v in base.data.items()};e.data['dma_metrics']={};e.clock=synth.T0.to_pydatetime();e.audit=[];e.rejections=[]
            for r in rows:
                clean={k:r[k] for k in ('dma_id','metered_consumption_kl','night_flow_kl_h','inflow_kl')};clean.update(ts=iso(r['ts'].to_pydatetime()),data_quality_flags=list(r['data_quality_flags']))
                # generator clipping/rounding can place night flow exactly at the threshold, accepted by original engine.
                z=e.ingest('dma_metrics',[clean],source='generated_baseline' if r['is_generated'] else 'peer_synthetic');assert not z['rejected'],z
            t=e.temporal(d); physical_v3=t['score']>=.25 and not t.get('billing_artifact') and t.get('loss_robust_z') is not None and t['loss_robust_z']>=1.5
            rr={'condition':kind,'run':j,'size':info.get('size'),'v3_flag':t['score']>=.25,'v3_corroborated_pattern':physical_v3,'peer_physical_pattern':'physical_loss_suspected' in peer.patterns,'peer_investigation_signal':any(x in peer.patterns for x in ('night_flow_uplift','night_flow_drift','apparent_loss_rise','unusual_pattern','physical_loss_suspected'))}
            results.append(rr); c=counts[kind];c['n']+=1
            for k in ('v3_flag','v3_corroborated_pattern','peer_physical_pattern','peer_investigation_signal'):c[k]+=rr[k]
    report={'scope':'Peer generator, shared history, fresh seed, temporal detectors only; v3 corroborated pattern applies night-flow-only safety test with no hydraulic signal; Isolation Forest disabled. Not field accuracy.','seed':a.seed,'cases':len(results),'summary':dict(counts),'rows':results,'seconds':round(time.perf_counter()-start,2)}
    (ROOT/'evidence'/'peer_generator_comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False));print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2))
if __name__=='__main__':main()
