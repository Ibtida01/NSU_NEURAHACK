"""Adversarial, metamorphic and synthetic tests; no organizer labels used for inference."""
import copy, json, random, time, math, statistics
from datetime import timedelta
from pathlib import Path
from neura_ai import Engine
from neura_ai.engine import dt, iso, intent
OUT=Path(__file__).parent/'evidence'; OUT.mkdir(exist_ok=True)
G,M,H,U='DMA-GUL-014','DMA-MDP-007','DMA-DHN-003','DMA-UTT-011'
checks=[]
def check(name,cond,detail=None):
    checks.append({'test':name,'pass':bool(cond),'detail':detail})
    if not cond: print('FAIL',name,detail)
def q(e,d,roles=()):return next(x for x in e.rank(roles)['queue'] if x['dma_id']==d)
def row(e,d): return max((x for x in e.rows('dma_metrics') if x['dma_id']==d),key=lambda x:x['ts'])
def inject(e,d,ts,night=None,cons=None,inf=None,flags=None):
    r=dict(row(e,d)); r['ts']=iso(ts)
    if night is not None:r['night_flow_kl_h']=night
    if cons is not None:r['metered_consumption_kl']=cons
    if inf is not None:r['inflow_kl']=inf
    if flags is not None:r['data_quality_flags']=flags
    return e.ingest('dma_metrics',[r],'stress_fixture')
def report(e,id,text,ts=None,d=H,**kw):
    r={'report_id':id,'ts':iso(ts or e.clock),'channel':'social','text':text,'language':'mixed','dma_id_hint':d,**kw}
    return e.ingest('citizen_reports',[r],'stress_fixture')
# Replay order invariance (same semantic state; order metadata intentionally differs).
a=Engine();a.replay('B');a.replay('C');b=Engine();b.replay('C');b.replay('B')
check('B+C order invariance',a.rank()['queue']==b.rank()['queue'])
# Freshness from timestamp, not from a claimed live status.
e=Engine();e.sensor_status['SNS-GUL-14A']={'sensor_id':'SNS-GUL-14A','dma_id':G,'feed_status':'live','last_live_at':iso(e.clock-timedelta(hours=2))}; x=q(e,G)
check('lying live heartbeat expires',x['degraded'] and x['confidence']<=.35 and x['crew_recommendation'] is None,x['evidence']['hydraulic']['sensors'])
e=Engine();e.global_ingest_status='down'; check('global outage safely degrades all',all(x['degraded'] and x['confidence']<=.35 and not x['crew_recommendation'] for x in e.rank()['queue']))
e=Engine();e.clock+=timedelta(hours=40); check('aged daily samples cannot remain high-confidence',all(x['confidence']<=.35 for x in e.rank()['queue']))
e=Engine();e.flag_overlays[G]={'ts':iso(e.clock+timedelta(days=1)),'data_quality_flags':['stale']};check('future quality overlay ignored',not q(e,G)['degraded'])
e=Engine();e.replay('C');e.clock+=timedelta(hours=1); e.sensor_status['SNS-GUL-14A']={'sensor_id':'SNS-GUL-14A','dma_id':G,'feed_status':'live','last_live_at':iso(e.clock)}; inject(e,G,e.clock);check('new readings and heartbeat restore DMA independently',not q(e,G)['degraded'] and q(e,M)['degraded'])
# Input quality and partial records.
e=Engine();r=row(e,U);bad=[{**r,'data_quality_flags':[]},{**r,'data_quality_flags':['ok','stale']},{**r,'night_flow_kl_h':True},{**r,'night_flow_kl_h':float('nan')}];check('ambiguous flags, booleans and nonfinite rejected',len(e.ingest('dma_metrics',bad)['rejected'])==4)
r=dict(row(e,U));r.pop('inflow_kl');r['ts']=iso(e.clock);check('partial metric accepted',e.ingest('dma_metrics',[r])['accepted']==1);x=q(e,U);check('partial metric has explicit uncertainty',x['missing_sources'] and x['confidence']<=.5 and 'unavailable' in x['explanation'])
e=Engine(); e.data['work_orders'][('WO-8831',)].pop('sla_hours_remaining',None);check('missing SLA does not crash all-role fallback',len(e.rank(['temporal','hydraulic','citizen','impact'])['queue'])==8)
e=Engine(); before=e.rank();
try:e.replay('Z');ok=False
except Exception:ok=e.rank()==before
check('invalid replay leaves state intact',ok)
e=Engine();e.generate_history();check('history generation does not recursively extend',len(e.rows('dma_metrics'))==353)
# Multilingual negative cases and geolocation.
check('negated or resolved claims do not count as active incidents',all(intent(t)=='unclear' for t in ['no leak detected','pipe not leaking','pressure normal','লিক নেই','চাপ স্বাভাবিক','pani thik ache']))
check('additional active Banglish and Bangla intents',all(intent(t)==k for t,k in [('pani ashtese na','no_water'),('pipe futa','suspected_leak'),('পানির চাপ নেই','low_pressure'),('weak pressure','low_pressure')]))
e=Engine();check('coordinate-only polygon mapping',e.geolocate({'text':'no water','lat':23.756,'lon':90.368})==(G,'polygon'))
check('coordinate and text conflict not guessed',e.geolocate({'text':'Dhanmondi 27 no water','lat':23.756,'lon':90.368})[0] is None)
check('unmapped coordinate outside supplied polygons remains unresolved',e.geolocate({'text':'no water','lat':23.70,'lon':90.40})[0] is None)
e=Engine();report(e,'FWD1','no water',e.clock-timedelta(minutes=40),duplicate_of='FWD2');report(e,'FWD2','পানি নেই',e.clock-timedelta(minutes=10));check('forward explicit multilingual duplicate link',q(e,H)['evidence']['citizen']['cluster_count']==1)
e=Engine();report(e,'CYCLE1','no water',duplicate_of='CYCLE2');report(e,'CYCLE2','pipe leak',duplicate_of='CYCLE1');check('cyclic duplicate links terminate and merge',q(e,H)['evidence']['citizen']['cluster_count']==1)
e=Engine();report(e,'X1','no water',d=G);report(e,'X2','no water',d=H,duplicate_of='X1');check('cross-DMA duplicate link cannot merge separate DMAs',q(e,H)['evidence']['citizen']['raw_count']==1 and q(e,G)['evidence']['citizen']['raw_count']==4)
# Report amplification: preserve independent non-social complaints, limit one channel's ability to inflate confidence.
e=Engine(); report(e,'ONE','Dhanmondi 27 no water');one=q(e,H); start=time.perf_counter()
# Ingest repeated copies staggered throughout window, varying irrelevant tokens.
for i in range(500):report(e,f'SPAM{i:04d}',f'Dhanmondi 27 no water repost {i}',e.clock-timedelta(seconds=i*35))
x=q(e,H); seconds=time.perf_counter()-start; check('500 social reposts remain verification-only and capped',x['pattern']=='report_only_conflict' and x['confidence']<=.42 and x['evidence']['citizen']['social_evidence_strength']<=1.35 and x['crew_recommendation'] is None,{'raw':x['evidence']['citizen']['raw_count'],'clusters':x['evidence']['citizen']['cluster_count'],'priority':x['priority_score'],'elapsed_s':round(seconds,3)})
# CUSUM sensitivity on independently defined seeded cases. These are synthetic challenge tests, not real performance estimates.
results=[]
for seed in range(12):
    for kind in ('steady','single_spike','persistent_weak','recovery','demand_only','billing_only','obvious_loss'):
        e=Engine(seed=seed); anchor=row(e,U); rng=random.Random(seed+500); base_n=anchor['night_flow_kl_h']; base_c=anchor['metered_consumption_kl']; base_i=anchor['inflow_kl']; t0=dt(anchor['ts'])
        # Retain same historic baseline. Do not use ground truth tags.
        for j in range(1,5):
            e.clock=t0+timedelta(days=j,hours=6);n=base_n*(1+rng.uniform(-.008,.008)); c=base_c; inf=base_i; flags=['ok']
            if kind=='single_spike' and j==4:n*=1.095
            if kind=='persistent_weak' or (kind=='recovery' and j<4):n*=1.085
            if kind=='demand_only':c*=1.16;inf+=c-base_c
            if kind=='billing_only' and j==4:c*=1.4;flags=['billing_batch']
            if kind=='obvious_loss':n*=1.4;inf+=55
            r=inject(e,U,t0+timedelta(days=j),n,c,inf,flags);assert not r['rejected'],r
        t=e.temporal(U);results.append({'seed':seed,'kind':kind,'pattern':t['pattern'],'score':t['score'],'cusum':t['positive_cusum'],'warning':t['persistent_change_warning']})
for kind in sorted(set(r['kind'] for r in results)):
    subset=[r for r in results if r['kind']==kind]; positive=sum(r['score']>=.25 for r in subset);target=12 if kind in ('persistent_weak','obvious_loss') else 0
    check('synthetic '+kind,positive==target,{'positive':positive,'target':target,'runs':len(subset)})
check('billing cases classified as artifact',all(r['pattern']=='billing_artifact' for r in results if r['kind']=='billing_only'))
check('demand-only cases classified as demand surge',all(r['pattern']=='demand_surge' for r in results if r['kind']=='demand_only'))
# Additional safety assertions: actual malformed role output, not merely an injected disabled flag.
for name,role,value in [('temporal NaN','temporal',{'score':float('nan'),'available':True,'pattern':'bad'}),('hydraulic exception-like output','hydraulic',None),('impact malformed output','impact',{}),('citizen malformed score','reports',({G:{'score':float('nan')}},[]))]:
    e=Engine();setattr(e,role,lambda *args,v=value:v);snap=e.rank();check(name+' triggers safe fallback',all(x['mode']=='fallback' and x['confidence']<=.3 and x['crew_recommendation'] is None for x in snap['queue']))
e=Engine();r=inject(e,U,e.clock,night=15,inf=400); x=q(e,U);check('night-flow-only rise remains verification-first',x['quality']['night_flow_only'] and x['confidence']<=.48 and x['next_step']=='verification')
check('active complaint not suppressed by unrelated negation',intent('no leak but low pressure')=='low_pressure' and intent('pani asche na')=='no_water')
e=Engine();report(e,'SAME2','no water',duplicate_of='SAME1');report(e,'SAME1','help water'); x=q(e,H);check('meaningful intent survives vague duplicate representative',x['evidence']['citizen']['meaningful_clusters']==1)
e=Engine();report(e,'TIE2','Dhanmondi 27 no water');report(e,'TIE1','Dhanmondi 27 no water');before=e.rank();e.data['citizen_reports']=dict(reversed(list(e.data['citizen_reports'].items())));check('same-time report ordering deterministic',e.rank()==before)
e=Engine();before=e.rank();
try:e.update_work_order({'wo_id':'WO-8831','status':'closed','closed_at':iso(e.clock),'resolution_code':'verified'},actor='scenario_E');ok=False
except ValueError:ok=e.rank()==before
check('actor string cannot bypass case transitions',ok)
e=Engine();e.update_work_order({'wo_id':'WO-8831','status':'assigned'});e.update_work_order({'wo_id':'WO-8831','status':'in_progress'});before=e.rank()
try:e.update_work_order({'wo_id':'WO-8831','status':'closed','closed_at':iso(e.clock+timedelta(hours=1)),'resolution_code':'verified'});ok=False
except ValueError:ok=e.rank()==before
check('future case closure rejected atomically',ok)
# Future events/metrics may be ingested but must not be used in an as-of snapshot.
e=Engine();base=q(e,U);inject(e,U,e.clock+timedelta(days=1),night=15,inf=500);report(e,'FUTURE','no water',e.clock+timedelta(hours=1),d=U);check('future metrics and reports do not leak into present',q(e,U)==base)
# Row order invariant and strict JSON output, all scores bounded.
e=Engine(); e.replay('BC'[0]);e.replay('BC'[1]);before=e.rank();e.data['citizen_reports']=dict(reversed(list(e.data['citizen_reports'].items())));check('report row order invariant',e.rank()==before)
check('bounded finite JSON output',bool(json.dumps(before,allow_nan=False)) and all(0<=x['priority_score']<=100 and 0<=x['confidence']<=1 for x in before['queue']))
summary={'passed':sum(x['pass'] for x in checks),'total':len(checks),'checks':checks,'synthetic_cases':results,'note':'Engineered stress fixtures and deterministic seeded simulations, not independent real-world accuracy.'}
(OUT/'stress_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps({'passed':summary['passed'],'total':summary['total'],'synthetic_cases':len(results)},indent=2));raise SystemExit(summary['passed']!=summary['total'])
