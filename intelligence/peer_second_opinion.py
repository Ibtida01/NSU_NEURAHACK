"""Optional teammate statistical/Isolation Forest diagnosis, separate from production fusion.
Install requirements-evaluation.txt. Does not influence scores, confidence, crew or cases.
"""
import argparse,json,sys,time
from pathlib import Path
import pandas as pd
from neura_ai import Engine
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'evaluation'/'teammate_final'))
from nrw_engine.state import EngineState
from nrw_engine.features import compute_temporal_features
from nrw_engine.roles.temporal import run

def diagnose(engine,dma_id,use_iforest=True):
    source=[dict(r) for r in engine.rows('dma_metrics') if r['dma_id']==dma_id]
    if not source:return {'dma_id':dma_id,'status':'missing','advisory_only':True}
    df=pd.DataFrame(source);df['ts']=pd.to_datetime(df['ts'],utc=True);df['data_quality_flags']=df['data_quality_flags'].map(tuple);df['_ingest_seq']=range(len(df));df['_source']=df['source'];df['is_generated']=df['source']=='generated_baseline'
    clock=pd.Timestamp(engine.clock);overlay=engine.flag_overlays.get(dma_id);quality_overlays=[]
    if overlay:quality_overlays.append({'dma_id':dma_id,'applied_at':pd.Timestamp(overlay['ts']),'flags':overlay['data_quality_flags']})
    state=EngineState(tables={'dma_metrics':df},clock=clock,quality_overlays=quality_overlays)
    features=compute_temporal_features(state,dma_id,clock);out=run(features,clock,use_iforest=use_iforest)
    return {'dma_id':dma_id,'as_of':engine.clock.isoformat(),'advisory_only':True,'peer_source':'139b71c4714ff8a11d39add897cf0deda0214779','scope':'Uncalibrated second opinion from teammate temporal model; may disagree with the primary policy. No authority to dispatch or raise confidence.','isolation_forest_enabled':use_iforest,'role':out.as_dict()}

def main():
    p=argparse.ArgumentParser();p.add_argument('--scenario',default='');p.add_argument('--dma');p.add_argument('--no-iforest',action='store_true');p.add_argument('--out',type=Path);a=p.parse_args();e=Engine()
    for sc in a.scenario.upper():e.replay(sc)
    snapshot=e.rank();rows=[]
    for q in snapshot['queue']:
        if a.dma and q['dma_id']!=a.dma:continue
        rows.append({'primary':{k:q[k] for k in ('dma_id','priority_score','pattern','confidence','next_step')},'diagnostic':diagnose(e,q['dma_id'],not a.no_iforest)})
    out={'primary_policy_version':snapshot['policy_version'],'scenario':a.scenario,'advisory_only':True,'items':rows};text=json.dumps(out,indent=2,ensure_ascii=False,allow_nan=False)
    if a.out:a.out.write_text(text)
    else:print(text)
if __name__=='__main__':main()
