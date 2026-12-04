"""Final peer vs v4.1 full-pipeline safety comparison, not field accuracy."""
import argparse, importlib.util, itertools, json, logging, sys
from datetime import timedelta
from pathlib import Path
import pandas as pd
from neura_ai import Engine
from neura_ai.engine import intent, iso, dt, METRIC_MAX_HOURS, PRESSURE_HEARTBEAT_MIN
from neura_ai.service import IntelligenceService
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'evaluation'/'teammate_final'))
from nrw_engine import Engine as Peer
from nrw_engine.dispatch import plan_crews
logging.disable(logging.CRITICAL)
G='DMA-GUL-014'; M='DMA-MDP-007'; D='DMA-DHN-003'; J='DMA-JTR-002'
ORDERS=[''.join(x) for x in itertools.permutations('ABCDE',2)]+['ABCDE','EDCBA','CEBAD','ECDB']

def item(s,d):return next(x for x in s['queue'] if x['dma_id']==d)
def v4_module(root):
    spec=importlib.util.spec_from_file_location('original_v4',root/'neura_ai'/'__init__.py',submodule_search_locations=[str(root/'neura_ai')]);mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod);return mod

def main():
    p=argparse.ArgumentParser();p.add_argument('--v4-root',type=Path);a=p.parse_args();old=v4_module(a.v4_root) if a.v4_root else None
    checks=[];orders=[]
    def ck(n,b,detail=None):checks.append({'test':n,'pass':bool(b),'detail':detail})
    for order in ORDERS:
        e=Engine(); peer=Peer(data_dir=ROOT/'Data_Pack',use_iforest=False);peer.load_baseline(); v0=old.Engine() if old else None
        for sc in order:
            e.replay(sc); peer.replay(sc); ps=peer.rank(); vs=e.rank()
            if v0:v0.replay(sc)
        json.dumps(vs,allow_nan=False);json.dumps(ps,allow_nan=False)
        ck(order+' bounded sorted human-only',all(0<=q['priority_score']<=100 and 0<=q['confidence']<=1 and q['review_required'] and not q['auto_dispatch'] for q in vs['queue']) and [q['priority_score'] for q in vs['queue']]==sorted((q['priority_score'] for q in vs['queue']),reverse=True))
        if 'A' in order:ck(order+' billing',item(vs,J)['pattern']=='billing_artifact')
        if 'B' in order:
            q=item(vs,D); active=sum(r['report_id'].startswith('RPT-B-') and timedelta(0)<=e.clock-dt(r['ts'])<=timedelta(hours=6) for r in e.rows('citizen_reports'))
            if active:ck(order+' current report conflict',q['pattern']=='report_only_conflict' and q['next_step']=='verification')
            else:ck(order+' expired report burst not counted',q['evidence']['citizen']['raw_count']==0 and q['pattern']!='report_only_conflict')
        if 'C' in order:
            q=item(vs,D);age=q['quality']['metric_age_hours']
            ck(order+' targeted pressure degradation',all(item(vs,d)['degraded'] and item(vs,d)['confidence']<=.35 and not item(vs,d)['crew_recommendation'] for d in (G,M)))
            sensors=q['evidence']['hydraulic']['sensors']; expired=any((e.clock-dt(x['last_live_at'])).total_seconds()>PRESSURE_HEARTBEAT_MIN*60 for x in sensors)
            ck(order+' unrelated DMA freshness follows own heartbeat and metric age',all(x['reported_feed_status']=='live' for x in sensors) and q['degraded']==(expired or (age is not None and age>METRIC_MAX_HOURS)))
        if 'E' in order:ck(order+' repair rank + evidence',item(vs,G)['rank']>2 and item(vs,G)['priority_score']<20 and any(w['wo_id']=='WO-8831' for w in item(vs,G)['recent_repairs']))
        if v0:
            keys=('dma_id','rank','priority_score','confidence','pattern','next_step','crew_recommendation')
            ck(order+' unchanged v4 decisions',[[q[k] for k in keys] for q in vs['queue']]==[[q[k] for k in keys] for q in v0.rank()['queue']])
        orders.append({'order':order,'v4_1':[{'dma':q['dma_id'],'rank':q['rank'],'priority':q['priority_score'],'confidence':q['confidence'],'action':q['next_step'],'pattern':q['pattern']} for q in vs['queue']], 'peer_final':[{'dma':q['dma_id'],'rank':q['rank'],'priority':q['priority'],'confidence':q['confidence_value'],'decision':q['decision'],'crew':q.get('suggested_crew')} for q in ps['queue']]})
    neg=['leak nahi','leak nahin','leak na','পাইপ লিক নাই','পাইপ লিক না','লিক নয়','pipe futa nai','no pipe burst','pipe not burst','পাইপ ফুটো নেই']
    pos=[('pipe leak kortese','suspected_leak'),('পাইপ লিক হচ্ছে','suspected_leak'),('leak nahi but low pressure','low_pressure'),('pani nai','no_water'),('pipe burst','suspected_leak'),('leak repaired but low pressure','low_pressure')]
    phrase_results=[]
    for t,expected in [(x,'unclear') for x in neg]+pos:
        actual=intent(t);ck('intent '+t,actual==expected);phrase_results.append({'text':t,'expected':expected,'v4_1':actual,'v4':old.engine.intent(t) if old else None})
    e=Engine();e.replay('C');e.replay('E');q=item(e.rank(),G);ck('repair reference linked',any(r['id']=='WO-8831' for r in q['evidence_refs']) and q['confidence']<=.35)
    e.clock+=timedelta(hours=49);ck('repair display expires',not item(e.rank(),G)['recent_repairs'])
    # A new valid abnormal measurement following the repair is not suppressed by the display metadata.
    e=Engine();e.replay('E');latest=max((r for r in e.rows('dma_metrics') if r['dma_id']==G),key=lambda r:r['ts']);e.clock+=timedelta(hours=24)
    new={**latest,'ts':iso(e.clock),'night_flow_kl_h':latest['night_flow_kl_h']*1.4,'inflow_kl':max(latest['inflow_kl']+120,latest['night_flow_kl_h']*1.4*24+1),'data_quality_flags':['ok']}
    res=e.ingest('dma_metrics',[new]); q=item(e.rank(),G);ck('post repair recurrence observable',res['accepted']==1 and q['evidence']['temporal']['observation_ts']==new['ts'] and q['priority_score']>8.31,{'priority':q['priority_score'],'pattern':q['pattern']})
    peer=Peer(data_dir=ROOT/'Data_Pack',use_iforest=False);peer.load_baseline();s=peer.rank();orig=s['queue'][0]['priority'];s['queue'][0]['priority']=-999;cache_leak=peer.rank()['queue'][0]['priority']==-999;s['queue'][0]['priority']=orig
    sample=[{'next_step':{'field':True,'crew_type':'acoustic_survey'},'zone_code':'GUL','review_required':True}];plan_crews(sample,peer.state,pd.Timestamp('2025-12-10T12:00:00Z'))
    # Use an actual common, valid starter row to isolate the collision policy, not a malformed observation.
    e=Engine();base=max((r for r in e.rows('dma_metrics') if r['dma_id']=='DMA-UTT-011' and r['source']!='generated_baseline'),key=lambda r:r['ts']);mut={k:v for k,v in base.items() if k!='source'};mut['night_flow_kl_h']=round(base['night_flow_kl_h']*.99,4);mut['data_quality_flags']='|'.join(mut['data_quality_flags']);p_conf=peer.ingest_records('dma_metrics',[mut]);v_conf=e.ingest('dma_metrics',[mut]);ck('valid conflicting key rejected v4.1',v_conf['accepted']==0 and 'conflicting existing observation' in v_conf['rejected'][0]['reason'],v_conf)
    # Staging future replay data differs from letting it advance the clock implicitly.
    s=IntelligenceService();before=s.rank();future={**mut,'ts':'2030-01-01T00:00:00Z'};ret=s.ingest('dma_metrics',[future]);after=s.rank();ck('future staged data cannot advance replay clock',before['as_of']==after['as_of'] and before['queue']==after['queue']);
    result={'scope':'Full-engine official scenario orderings; native generated histories differ. Synthetic safety checks, not field accuracy. Peer tests run separately with default Isolation Forest.','peer_iforest_in_this_comparison':False,'clock_policy':'Six-hour citizen window, one-hour sensor heartbeat and 36-hour metric age apply to all overlays; scenario history is not permanent active evidence.','orders':orders,'phrases':phrase_results,'peer_remaining_issues':{'mutable_cache':cache_leak,'off_shift_suggestion':sample[0].get('suggested_crew'),'valid_conflicting_observation_peer':p_conf,'valid_conflicting_observation_v4_1':v_conf,'dense_float64_bytes_10000':800000000},'checks':checks,'passed':sum(x['pass'] for x in checks),'total':len(checks)}
    (ROOT/'evidence'/'final_peer_review.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ('orders','phrases','checks')},ensure_ascii=False,indent=2));print('FAILED:',[x for x in checks if not x['pass']]);raise SystemExit(result['passed']!=result['total'])
if __name__=='__main__':main()
