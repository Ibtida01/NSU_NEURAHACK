"""Common-history, paired temporal role comparison. Neither engine sees labels."""
import copy, json, logging, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd
from evaluation.reference_v3 import Engine
from adversarial import generate, KINDS
from neura_ai.engine import dt
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'evaluation'/'teammate_original'))
from nrw_engine import Engine as Peer
from nrw_engine.state import EngineState
from nrw_engine.features import compute_temporal_features
from nrw_engine.roles.temporal import run
logging.disable(logging.CRITICAL)

def compare(seeds=16, use_iforest=False):
    templates=[Engine(seed=i) for i in range(8)]; results=[]; counts=defaultdict(Counter)
    for seed in range(seeds):
        for kind in KINDS:
            base=templates[seed%8]; d,clock,rows=generate(base,seed,kind)
            e=copy.copy(base); e.data={k:dict(x) for k,x in base.data.items()}; e.audit=[]; e.rejections=[]; e.clock=clock
            assert not e.ingest('dma_metrics',rows,'adversarial_synthetic')['rejected']
            t=e.temporal(d); snap=e.rank(); item=next(x for x in snap['queue'] if x['dma_id']==d)
            history=[dict(r) for r in e.rows('dma_metrics') if r['dma_id']==d]
            df=pd.DataFrame(history); df['ts']=pd.to_datetime(df['ts'],utc=True); df['data_quality_flags']=df['data_quality_flags'].map(tuple); df['_ingest_seq']=range(len(df)); df['_source']=df['source']; df['is_generated']=df['source']=='generated_baseline'
            state=EngineState(tables={'dma_metrics':df},clock=pd.Timestamp(clock)); f=compute_temporal_features(state,d,pd.Timestamp(clock)); r=run(f,pd.Timestamp(clock),use_iforest=use_iforest)
            results.append({'seed':seed,'condition':kind,'dma':d,'v3_temporal_score':t['score'],'v3_flag':t['score']>=.25,'v3_physical':item['pattern'] in ('suspected_physical_loss','suspected_loss_and_demand'),'v3_action':item['next_step'],'peer_score':r.score,'peer_iforest_outlier':r.details.get('iforest_outlier'),'peer_patterns':r.patterns,'peer_physical':'physical_loss_suspected' in r.patterns,'peer_night_signal':any(p in r.patterns for p in ('night_flow_uplift','night_flow_drift','apparent_loss_rise','unusual_pattern','physical_loss_suspected'))})
            c=counts[kind];c['n']+=1
            for key in ('v3_flag','v3_physical','peer_physical','peer_night_signal'): c[key]+=results[-1][key]
    return {'scope':'Shared v3 history and generated observations; v3 final pattern vs peer temporal role pattern (not peer fusion); not blind field accuracy.', 'isolation_forest_enabled':use_iforest, 'seeds_per_condition':seeds,'cases':len(results),'summary':dict(counts),'rows':results}

def audit():
    e=Peer(data_dir=ROOT/'Data_Pack',use_iforest=False);e.load_baseline(); out={}
    base=e.rank(); out['baseline']=[{'dma':x['dma_id'],'rank':x['rank'],'decision':x['decision'],'crew':x.get('suggested_crew')} for x in base['queue']]
    old=base['queue'][0]['priority'];base['queue'][0]['priority']=-999;out['cached_mutation_leaks']=e.rank()['queue'][0]['priority']==-999;base['queue'][0]['priority']=old
    # off-shift synthetic replay, not a historical replay of the original crew shift
    from nrw_engine.dispatch import plan_crews
    sample=[{'next_step':{'field':True,'crew_type':'acoustic_survey'},'zone_code':'GUL','review_required':True}]
    plan_crews(sample,e.state,pd.Timestamp('2025-12-10T12:00:00Z'));out['off_shift_suggestion']=sample[0]['suggested_crew']
    v=Engine();d='DMA-UTT-011';a=max((r for r in v.rows('dma_metrics') if r['dma_id']==d),key=lambda r:r['ts']);mut={**a,'night_flow_kl_h':a['night_flow_kl_h']*1.1};out['peer_conflicting_metric']=e.ingest_records('dma_metrics',[mut]);out['v3_conflicting_metric']=v.ingest('dma_metrics',[mut]);
    out['pairwise_dense_matrix_bytes_10000_float64']=10000**2*8
    return out
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--seeds',type=int,default=16);p.add_argument('--iforest',action='store_true');a=p.parse_args();start=time.perf_counter();r=compare(a.seeds,a.iforest);r['audit']=audit();r['seconds']=round(time.perf_counter()-start,2)
    path=ROOT/'evidence'/('teammate_comparison_iforest.json' if a.iforest else 'teammate_comparison.json');path.write_text(json.dumps(r,indent=2,ensure_ascii=False,allow_nan=False));print(json.dumps({k:v for k,v in r.items() if k!='rows'},indent=2,ensure_ascii=False))
