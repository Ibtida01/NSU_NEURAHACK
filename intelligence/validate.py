"""Reproducible tests and evidence. No ground truth is used by the engine."""
import csv, json, time, platform, random, statistics, math, concurrent.futures, sys
from pathlib import Path
from neura_ai import Engine
from neura_ai.engine import intent, dt
OUT=Path(__file__).resolve().parent/'evidence'; OUT.mkdir(exist_ok=True)
def write(name,data): (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def get(r,d): return next(q for q in r['queue'] if q['dma_id']==d)
G,M,H,J='DMA-GUL-014','DMA-MDP-007','DMA-DHN-003','DMA-JTR-002'
checks=[]
def check(name,cond):
    checks.append({'test':name,'pass':bool(cond)})
    if not cond: print('FAIL:',name)
base=Engine(); baseline=base.rank(); write('baseline.json',baseline)
check('all 8 DMA records loaded',len(baseline['queue'])==8)
check('starter input valid',not base.rejections)
check('17 original metrics preserved in raw files and 336 generated rows',sum(r['source']=='starter' for r in base.rows('dma_metrics'))==17 and sum(r['source']=='generated_baseline' for r in base.rows('dma_metrics'))==336)
check('ground truth stripped from inference',all('ground_truth_tag' not in r for r in base.rows('dma_metrics')))
check('all DMAs meaningful historical window',min(q['evidence']['temporal']['baseline_days'] for q in baseline['queue'])>=28)
check('known suspected loss supported by temporal role',all(get(baseline,d)['evidence']['temporal']['score']>.25 for d in (G,M)))
check('one compatible available crew',sum(q['crew_recommendation'] is not None for q in baseline['queue'])==1)
check('no autonomous dispatch',all(q['review_required'] and not q['auto_dispatch'] for q in baseline['queue']))
scenarios={}
for s in ('A','B','C','D','E','BC'):
    e=Engine()
    for a in s:e.replay(a)
    r=e.rank(); write('scenario_'+s+'.json',{'snapshot':r,'audit':e.audit,'rejections':e.rejections}); scenarios[s]=r
    check(s+' replay no rejected valid rows',not e.rejections)
    before=e.rank(); e.replay(s[-1]); check(s+' replay idempotent',before==e.rank())
    if s=='E':
        w=e.data['work_orders'][('WO-8831',)]; check('E closure preserves owner and notes',w['status']=='closed' and w['assignee_role']=='crew_lead_night' and w['resolution_code']=='leak_repaired' and bool(w['notes']))
        check('E closure audit present',any(x['event']=='case_transition' and x['wo_id']=='WO-8831' for x in e.audit))
a=get(scenarios['A'],J); check('A negative gap flagged billing and no physical claim',a['pattern']=='billing_artifact' and a['next_step']=='meter_audit' and a['evidence']['temporal']['apparent_loss_kl_day']<0)
b=get(scenarios['B'],H); check('B maps missing hints and dedups',b['evidence']['citizen']['raw_count']==10 and b['evidence']['citizen']['cluster_count']<10)
check('B increases verification priority without leak verdict',b['priority_score']>get(baseline,H)['priority_score'] and b['pattern']=='report_only_conflict' and b['confidence']<=.42 and b['next_step']=='verification')
for d in (G,M):
    c=get(scenarios['C'],d); old=get(baseline,d)
    check('C '+d+' original reading and timestamp preserved',c['evidence']['temporal']['latest']==old['evidence']['temporal']['latest'] and c['evidence']['temporal']['observation_ts']==old['evidence']['temporal']['observation_ts'])
    check('C '+d+' lower confidence, no crew',c['degraded'] and c['confidence']<=.35 and c['confidence']<old['confidence'] and c['crew_recommendation'] is None)
check('C DHN unaffected by other DMAs stale',not get(scenarios['C'],H)['degraded'])
check('D both causes',get(scenarios['D'],M)['pattern']=='suspected_loss_and_demand')
check('E priority refresh after closure',get(scenarios['E'],G)['priority_score']<get(baseline,G)['priority_score'] and not get(scenarios['E'],G)['evidence']['impact']['work_orders'])
check('BC both protections retained',get(scenarios['BC'],G)['degraded'] and get(scenarios['BC'],H)['pattern']=='report_only_conflict')
e=Engine(); bad=e.ingest_csv('dma_metrics',e.root/'samples'/'invalid_ingest.csv','invalid_fixture'); write('invalid_ingest.json',bad); check('all six invalid rows rejected',bad['accepted']==0 and len(bad['rejected'])==6)
for role in ('temporal','hydraulic','citizen','impact'):
    r=base.rank([role]); write('fallback_'+role+'.json',r); check(role+' failure safe and changes rank score',all(q['mode']=='fallback' and q['confidence']<=.30 and q['review_required'] and q['crew_recommendation'] is None for q in r['queue']) and any(q['priority_score']!=get(baseline,q['dma_id'])['priority_score'] for q in r['queue']))
r=base.rank(['temporal','hydraulic','citizen','impact']); write('fallback_all.json',r); check('all roles unavailable manual SLA queue',r['queue'][0]['priority_score']>0 and all(q['mode']=='fallback' and q['confidence']<=.30 for q in r['queue']))
# Isolated holdout: retain latest consumption and inflow, replace night flow; data tag never passed.
e=Engine(); f=e.root/'samples'/'holdout_injection.csv'; h=[]
with f.open(encoding='utf-8') as handle:
    for row in csv.DictReader(handle):
        d=row['dma_id']; latest=max((r for r in e.rows('dma_metrics') if r['dma_id']==d),key=lambda r:r['ts']); new={**latest,'ts':row['ts'],'night_flow_kl_h':float(row['night_flow_kl_h'])}; e.clock=max(e.clock,dt(row['ts'])); result=e.ingest('dma_metrics',[new],'holdout_completed'); h.append({'dma_id':d,'expected':row['ground_truth_tag'],'ingest':result})
for x in h:
    q=get(e.rank(),x['dma_id']); x.update(pattern=q['pattern'],temporal_score=q['evidence']['temporal']['score'],night_uplift_pct=q['evidence']['temporal']['night_uplift_pct']); check('holdout '+x['dma_id'],(q['evidence']['temporal']['score']>=.25)==(x['expected']=='physical_leak_onset'))
write('holdout.json',h)
check('Bangla, English, Banglish intent',all(intent(t)==k for t,k in [('পানির চাপ খুব কম','low_pressure'),('pani nai','no_water'),('low pressure','low_pressure'),('pipe burst','suspected_leak'),('help water','unclear')]))
check('ambiguous Mirpur not guessed',base.geolocate({'text':'Mirpur water nai'})[0] is None)
check('explicit mapping conflict not guessed',base.geolocate({'text':'Dhanmondi 27 no water','dma_id_hint':M})[0] is None)
# Human-owned case lifecycle simulation, independent of UI/DB.
e=Engine(); e.update_work_order({'wo_id':'WO-8831','status':'assigned'},actor='demo_coordinator'); e.update_work_order({'wo_id':'WO-8831','status':'in_progress'},actor='demo_crew'); e.update_work_order({'wo_id':'WO-8831','status':'closed','closed_at':'2025-12-01T18:00:00Z','resolution_code':'verified','notes':'Demo operator closure'},actor='demo_coordinator'); write('case_lifecycle.json',e.audit); check('human case lifecycle',e.data['work_orders'][('WO-8831',)]['status']=='closed')
# Local sensitivity study across independently seeded histories, not accuracy or real validation.
rob=[]
for seed in range(20):
    e=Engine(seed=seed); r=e.rank(); e.replay('B'); b=get(e.rank(),H); e.replay('C'); c=get(e.rank(),G)
    rob.append({'seed':seed,'physical_patterns':all(get(r,d)['evidence']['temporal']['score']>=.25 for d in (G,M)),'B_conflict':b['pattern']=='report_only_conflict','C_safe':c['degraded'] and c['confidence']<=.35})
write('seed_sensitivity.json',rob); check('all 20 baseline seeds retain B/C and physical detection',all(all(x[k] for k in ('physical_patterns','B_conflict','C_safe')) for x in rob))
# Local threaded function benchmark; explicitly not the required deployed API benchmark.
e=Engine(); e.replay('B'); e.replay('C'); lat=[]; errors=0
start=time.perf_counter()
def call(_):
    t=time.perf_counter()
    try:
        r=e.rank(); assert len(r['queue'])==8; return (time.perf_counter()-t)*1000,0
    except Exception:return (time.perf_counter()-t)*1000,1
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    for l,err in pool.map(call,range(120)):lat.append(l); errors+=err
elapsed=time.perf_counter()-start; lat.sort(); bench={'scope':'local in-process rank() only, not deployed API','requests':len(lat),'concurrency':4,'errors':errors,'elapsed_seconds':round(elapsed,3),'throughput_per_second':round(len(lat)/elapsed,2),'p50_ms':round(statistics.median(lat),2),'p95_ms':round(lat[math.ceil(.95*len(lat))-1],2),'p99_ms':round(lat[math.ceil(.99*len(lat))-1],2),'python':sys.version.split()[0],'platform':platform.platform()}; write('local_benchmark.json',bench)
check('local concurrency no errors',errors==0)
# Role removal comparison (failure policy also changes, so not pure accuracy ablation).
write('role_contributions.json',[{'dma_id':q['dma_id'],'full_score':q['priority_score'],'factors':q['factors'],'score_without':{r:get(base.rank([r]),q['dma_id'])['priority_score'] for r in ('temporal','hydraulic','citizen','impact')}} for q in baseline['queue']])
summary={'passed':sum(c['pass'] for c in checks),'total':len(checks),'checks':checks,'benchmark':bench}; write('validation_summary.json',summary)
print(json.dumps({'passed':summary['passed'],'total':summary['total'],'benchmark':bench},indent=2)); sys.exit(0 if summary['passed']==summary['total'] else 1)
