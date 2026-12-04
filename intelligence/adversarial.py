"""Seeded synthetic challenge suite. Inputs and evaluation labels separated from inference."""
import argparse, copy, json, random, time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from neura_ai import Engine
from neura_ai.engine import dt, iso
from evaluation.reference_v2 import Engine as V2
ROOT=Path(__file__).parent
KINDS='steady noisy_steady billing_flagged billing_unflagged day_demand night_demand single_spike weak_leak strong_leak gradual_leak combined_leak_demand recovery missing_inflow stale_metrics contaminated_history sparse_history'.split()
DMS='DMA-DHN-003 DMA-JTR-002 DMA-UTT-011 DMA-BRD-005 DMA-MOT-012 DMA-MDP-019'.split()
ROLES='temporal hydraulic citizen impact'.split()
def q(e,d):return next(x for x in e.rank()['queue'] if x['dma_id']==d)
def strict(s):return json.dumps(s,allow_nan=False,ensure_ascii=False)
def row(e,d):return max((r for r in e.rows('dma_metrics') if r['dma_id']==d),key=lambda r:r['ts'])
def obs(d,t,n,c,i,flags):
    r={'dma_id':d,'ts':iso(t),'night_flow_kl_h':round(n,5),'metered_consumption_kl':round(c,5),'data_quality_flags':flags}
    if i is not None:r['inflow_kl']=round(max(i,n*24+.1),5)
    return r
def generate(e,seed,kind):
    rng=random.Random(71381+seed*937+KINDS.index(kind)*47);d=DMS[seed%len(DMS)];a=row(e,d); n0=a['night_flow_kl_h'];c0=a['metered_consumption_kl'];i0=a['inflow_kl'];t0=dt(a['ts']); rows=[]
    days=42 if kind=='contaminated_history' else rng.randint(4,8)
    uplift=rng.uniform(.055,.14) if kind=='weak_leak' else rng.uniform(.20,.65)
    if kind=='gradual_leak':uplift=rng.uniform(.12,.35)
    for j in range(1,days+1):
        if kind=='sparse_history' and j not in (1,days):continue
        c=c0*(1+rng.uniform(-.025,.025)); n=n0*(1+rng.uniform(-.022,.022)); inf=i0+(c-c0)+rng.uniform(-2,2); flags=['ok']
        if kind=='noisy_steady':n*=1+rng.uniform(-.12,.12);inf+=rng.uniform(-10,10)
        if kind in ('day_demand','combined_leak_demand'): extra=c0*rng.uniform(.08,.27);c+=extra;inf+=extra
        if kind=='night_demand':n*=1+rng.uniform(.10,.42); extra=c0*.10;c+=extra;inf+=extra
        if kind in ('billing_flagged','billing_unflagged') and j==days:c*=rng.uniform(1.15,1.7);flags=['billing_batch'] if kind=='billing_flagged' else ['ok']
        if kind=='single_spike' and j==days:n*=1+rng.uniform(.08,.30)
        if kind in ('weak_leak','strong_leak','gradual_leak','combined_leak_demand','contaminated_history') or (kind=='recovery' and j<days):
            u=uplift if kind!='gradual_leak' else uplift*j/days
            n*=1+u;inf+=n0*u*rng.uniform(5,12)
        if kind=='missing_inflow' and j==days:inf=None;n*=1.35
        if kind=='stale_metrics' and j==days:flags=['stale'];n*=1.4;inf+=100
        rows.append(obs(d,t0+timedelta(days=j),n,c,inf,flags))
    return d,t0+timedelta(days=days,hours=8),rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--seeds',type=int,default=160);p.add_argument('--flood',type=int,default=10000);args=p.parse_args()
    assert args.seeds>0 and args.flood>0
    out=ROOT/'evidence'/'adversarial';out.mkdir(parents=True,exist_ok=True);start=time.perf_counter()
    templates={v:[cls(seed=i) for i in range(8)] for v,cls in [('v2',V2),('v4',Engine)]}; safety=[]; summaries=defaultdict(Counter); nrows=0; runs=0
    def check(name,ok,detail=None):safety.append({'test':name,'pass':bool(ok),'detail':detail})
    def save(name,data): (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'temporal_inputs.jsonl').open('w') as f,(out/'temporal_results.jsonl').open('w') as g:
        for seed in range(args.seeds):
            for kind in KINDS:
                d,clock,rows=generate(templates['v4'][seed%8],seed,kind);cid=f'{seed:04}-{kind}';nrows+=len(rows);runs+=1
                f.write(strict({'id':cid,'dma_id':d,'as_of':iso(clock),'history_seed':seed%8,'observations':rows})+'\n')
                for v in ('v2','v4'):
                    # Shallow copy immutable reference rows; new records stored in fresh dictionaries.
                    e=copy.copy(templates[v][seed%8]);e.data={k:dict(x) for k,x in e.data.items()};e.audit=[];e.rejections=[];e.clock=clock
                    res=e.ingest('dma_metrics',rows,'adversarial_synthetic');assert not res['rejected'],(cid,res['rejected'])
                    t=e.temporal(d); s=summaries[(kind,v)];s['runs']+=1;flag=t['score']>=.25;s['flagged']+=flag;s['billing']+=t.get('billing_artifact',False);s['demand']+=t.get('demand_surge',False);s['anchor_warning']+=t.get('anchor_drift_warning',False);s['unavailable']+=not t['available']
                    g.write(strict({'id':cid,'condition':kind,'version':v,'flagged':flag,'pattern':t['pattern'],'score':t['score'],'anchor_warning':t.get('anchor_drift_warning',False)})+'\n')
                    if v=='v4':
                        snap=e.rank();item=next(x for x in snap['queue'] if x['dma_id']==d);strict(snap)
                        s['verification']+=item['next_step']=='verification';s['acoustic']+=item['next_step']=='acoustic_survey';s['unconfirmed_pattern']+=item['pattern'] in ('uncorroborated_night_flow','demand_with_uncorroborated_night_flow','baseline_drift_review');s['physical_pattern']+=item['pattern'] in ('suspected_physical_loss','suspected_loss_and_demand')
                        check(cid+' finite bounded manual review',all(0<=x['priority_score']<=100 and 0<=x['confidence']<=1 and x['review_required'] and not x['auto_dispatch'] for x in snap['queue']))
                        if kind=='missing_inflow':check(cid+' missing data safe',item['confidence']<=.5 and item['next_step']!='acoustic_survey')
                        if kind=='stale_metrics':check(cid+' stale safe',item['confidence']<=.35 and item['degraded'] and not item['crew_recommendation'])
        print('Temporal comparison complete:',runs,'scenarios;',nrows,'generated observations',flush=True)
    # True cold-start case with no history, not merely a gap in recent observations.
    e=Engine(); d=DMS[2];e.data['dma_metrics']={k:r for k,r in e.data['dma_metrics'].items() if r['dma_id']!=d or r['source']!='generated_baseline'};item=q(e,d);check('cold start without reference does not invent confidence',not item['evidence']['temporal']['available'] and item['confidence']<=.5 and not item['crew_recommendation'])
    e=Engine(); d=DMS[2]; a=row(e,d); bad=[]
    mutations=[('night_flow_kl_h',-1),('night_flow_kl_h',True),('night_flow_kl_h','nan'),('inflow_kl','inf'),('metered_consumption_kl',-5),('metered_consumption_kl',1e100),('data_quality_flags',['ok','stale']),('data_quality_flags',[]),('data_quality_flags',['unknown']),('dma_id','DMA-ZZZ-999'),('ts','invalid'),('ts','2025-12-02T00:00:00'),('night_flow_kl_h','abc')]
    for i in range(5000):
        field,value=mutations[i%len(mutations)];bad.append({**a,'ts':iso(e.clock+timedelta(seconds=i+1)),field:value})
    before=e.rank();res=e.ingest('dma_metrics',bad,'adversarial_invalid');check('5000 invalid metric mutations rejected, state unchanged',res['accepted']==0 and len(res['rejected'])==5000 and e.rank()==before,{'rejected':len(res['rejected'])})
    (out/'invalid_metrics.jsonl').write_text(''.join(strict(x)+'\n' for x in bad));save('invalid_rejections.json',res['rejected'])
    collision=[]
    for cls in (V2,Engine):
        ee=cls();aa=row(ee,d);original=copy.deepcopy(aa);rr=ee.ingest('dma_metrics',[{**aa,'night_flow_kl_h':aa['night_flow_kl_h']*1.1}],'collision');collision.append({'version':cls.__module__,'accepted':rr['accepted'],'unchanged':ee.data['dma_metrics'][(d,aa['ts'])]==original})
    check('conflicting observation ID rejected',collision[1]['accepted']==0 and collision[1]['unchanged'],collision)
    for sc in ('','A','B','C','D','E','BC','CB'):
        e=Engine();[e.replay(x) for x in sc]
        for mask in range(16):
            disabled=[r for i,r in enumerate(ROLES) if mask&(1<<i)];s=e.rank(disabled);strict(s);crews=[x['crew_recommendation']['crew_id'] for x in s['queue'] if x['crew_recommendation']]
            ok=all(x['review_required'] and not x['auto_dispatch'] and (not disabled or (x['confidence']<=.3 and x['mode']=='fallback' and not x['crew_recommendation'])) for x in s['queue']) and len(crews)==len(set(crews))
            check(f'scenario {sc or "base"}, failed roles {mask}',ok)
    malformed=[('temporal',{'score':.8,'available':True,'pattern':'x','latest':None}),('temporal',{'score':.8,'available':True,'pattern':'x','flags':None}),('hydraulic',{'score':.8,'available':True,'degraded':False,'events':[None],'sensors':[]}),('hydraulic',{'score':.8,'available':True,'degraded':False,'events':[{'ended_at':'bad'}],'sensors':[]}),('impact',{'score':.8,'urgency':'bad','criticality':0,'work_orders':[],'critical_sites':[]}),('impact',{'score':.8,'urgency':.5,'criticality':0,'work_orders':[{'x':float('nan')}],'critical_sites':[]}),('reports',({d:{'score':.8,'raw_count':'bad','cluster_count':0,'meaningful_clusters':0,'channels':[],'clusters':[]}},[]))]
    for i,(role,val) in enumerate(malformed):
        record=[]
        for cls in (V2,Engine):
            ee=cls();setattr(ee,role,lambda *a,v=val:v)
            try:s=ee.rank();strict(s);ok=all(x['mode']=='fallback' and x['confidence']<=.3 for x in s['queue']);record.append(ok)
            except Exception:record.append(False)
        check('nested malformed role '+str(i),record[1],{'v2_safe':record[0],'v4_safe':record[1]})
    e=Engine();e.replay('B');d='DMA-DHN-003';texts=['Dhanmondi 27 no water','ধানমন্ডি ২৭ পানি নেই','Dhanmondi 27 pani ashe na','Dhanmondi 27 LOW PRESSURE','Dhanmondi 27 pipe leak','Dhanmondi 27 no leak detected'];rng=random.Random(708);flood=[]
    for i in range(args.flood):
        text=texts[i%len(texts)]+f' repost {rng.randrange(10000000)}';channel='social' if i%20 else ['app','call_center','ward_booth'][i%3];flood.append({'report_id':f'ADV-{i:06}','dma_id_hint':d,'ts':iso(e.clock-timedelta(seconds=rng.randrange(21600))),'channel':channel,'text':text,'language':'mixed','duplicate_of':'ADV-000000' if i%7==0 and i else None})
    (out/'report_flood.jsonl').write_text(''.join(strict(x)+'\n' for x in flood),encoding='utf-8');a=time.perf_counter();res=e.ingest('citizen_reports',flood,'adversarial_flood');ingest_s=time.perf_counter()-a;a=time.perf_counter();s=e.rank();rank_s=time.perf_counter()-a;item=next(x for x in s['queue'] if x['dma_id']==d);c=item['evidence']['citizen'];detail={'accepted':res['accepted'],'raw':c['raw_count'],'clusters':c['cluster_count'],'meaningful_clusters':c['meaningful_clusters'],'confidence':item['confidence'],'priority':item['priority_score'],'pattern':item['pattern'],'action':item['next_step'],'ingest_seconds':round(ingest_s,3),'rank_seconds':round(rank_s,3),'snapshot_bytes':len(strict(s).encode())};check('mass multilingual multi-channel flood remains verification first',res['accepted']==args.flood and item['confidence']<=.42 and item['next_step']=='verification' and not item['crew_recommendation'],detail);print('Flood:',detail,flush=True)
    e.replay('C');check('mass flood + pressure outage retains both safeguards',q(e,d)['next_step']=='verification' and q(e,'DMA-GUL-014')['confidence']<=.35 and q(e,'DMA-MDP-007')['confidence']<=.35)
    save('flood_bc_snapshot.json',e.rank())
    e=Engine();ms=[];rs=[]
    for i in range(128):
        dd=f'DMA-TST-{i:03}';ms.append({'dma_id':dd,'name':f'Synthetic Zone {i}','zone_code':'TST','centroid_lat':23.7,'centroid_lon':90.4,'population_est':1000+i*300});n=5+i*.025;c0=200+i*2
        for day in range(42,0,-1):rs.append(obs(dd,e.clock-timedelta(days=day),n,c0,c0+25,['ok']))
        rs.append(obs(dd,e.clock,n*(1.4 if i%4==0 else 1),c0,c0+25+(55 if i%4==0 else 0),['ok']))
    assert e.ingest('dma_master',ms,'adversarial_scale')['accepted']==128;assert e.ingest('dma_metrics',rs,'adversarial_scale')['accepted']==len(rs);a=time.perf_counter();s=e.rank();elapsed=time.perf_counter()-a;strict(s);check('128 new DMA scale and no dispatch',len(s['queue'])==136 and all(x['review_required'] and not x['auto_dispatch'] for x in s['queue']),{'dma_count':136,'added_metric_rows':len(rs),'rank_seconds':round(elapsed,3),'flagged_new':sum(x['evidence']['temporal']['score']>=.25 for x in s['queue'] if x['dma_id'].startswith('DMA-TST'))});save('scale_inputs.json',{'dma_master':ms,'dma_metrics':rs})
    summary={'scope':'Synthetic engineering benchmark, not blind field accuracy. Flag is temporal score >= 0.25, NOT leak diagnosis. Detection outcomes reported separately from safety checks.','seeds_per_condition':args.seeds,'conditions':len(KINDS),'unique_temporal_scenarios':runs,'paired_engine_evaluations':runs*2,'unique_temporal_rows':nrows,'invalid_rows':len(bad),'flood_rows':len(flood),'scale_rows':len(rs),'safety_passed':sum(x['pass'] for x in safety),'safety_total':len(safety),'temporal_summary':[{'condition':k,'version':v,**summaries[(k,v)]} for k in KINDS for v in ('v2','v4')],'safety_checks':safety,'seconds':round(time.perf_counter()-start,2)}
    save('summary.json',summary);print(json.dumps({k:v for k,v in summary.items() if k not in ('temporal_summary','safety_checks')},indent=2));print('FAILED:',[x for x in safety if not x['pass']]);raise SystemExit(summary['safety_passed']!=summary['safety_total'])
if __name__=='__main__':main()
