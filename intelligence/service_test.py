"""Backend-adapter acceptance tests; CPU only, no HTTP or DB claims."""
import json, time, concurrent.futures
from pathlib import Path
from neura_ai.service import IntelligenceService, RevisionConflict
from neura_ai.engine import Engine,intent,iso
from datetime import timedelta
ROOT=Path(__file__).parent
checks=[]
def ck(name,ok,detail=None):
    checks.append({'test':name,'pass':bool(ok),'detail':detail})
    if not ok:print('FAIL',name,detail)
def raises(fn,exc):
    try:fn();return False
    except exc:return True

def main():
    s=IntelligenceService(); r=s.rank(); initial=s.rank(compact=False)
    ck('initial revision zero',r['revision']==0 and not r['stale_snapshot'])
    ck('compact scores identical to full',[(x['dma_id'],x['priority_score']) for x in r['queue']]==[(x['dma_id'],x['priority_score']) for x in initial['queue']])
    r['queue'][0]['priority_score']=-999; r['queue'][0]['factors']['temporal']=-999
    ck('caller cannot mutate cached result',s.rank()['queue'][0]['priority_score']>=0 and s.rank()['queue'][0]['factors']['temporal']>=0)
    # Race two legitimate writes with the same optimistic revision; only one commits.
    def race(name):
        try:s.replay(name,expected=0);return 'committed'
        except RevisionConflict:return 'conflict'
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(race,['B','C']))
    ck('concurrent same-revision writers exactly one commits',sorted(outcomes)==['committed','conflict'],outcomes)
    ck('one revision increment',s.rank()['revision']==1)
    ck('old evidence revision rejected',raises(lambda:s.report_evidence('DMA-DHN-003',expected=0),RevisionConflict))
    snap=s.rank(compact=False);ck('invalid replay atomic',raises(lambda:s.replay('BX'),ValueError) and snap==s.rank(compact=False))
    s.replay('BC',expected=1);q=s.dma_detail('DMA-DHN-003',expected=2)['item'];ck('B+C still report conflict',q['pattern']=='report_only_conflict' and q['confidence']<=.42)
    ck('B+C still stale',s.dma_detail('DMA-GUL-014')['item']['degraded'])
    ck('structured evidence and Banglish',bool(q['policy_trace']) and bool(q['evidence_refs']) and bool(q['hypotheses']) and 'Operator er onumoti' in q['explanation_banglish'])
    a=s.report_evidence('DMA-DHN-003',offset=0,limit=4,expected=2); b=s.report_evidence('DMA-DHN-003',offset=4,limit=6,expected=2)
    ck('member pagination complete unique',a['total']==b['total']==10 and len({x['report_id'] for x in a['items']+b['items']})==10)
    ck('pagination bounds',raises(lambda:s.report_evidence('DMA-DHN-003',limit=501),ValueError))
    s.mark_unavailable();out=s.rank();ck('stale read-only suppress all crews',out['read_only'] and out['stale_snapshot'] and not out['available_crew_ids'] and all(not x['crew_recommendation'] for x in out['queue']))
    ck('stale detail suppresses crew',s.dma_detail('DMA-GUL-014')['item']['crew_recommendation'] is None)
    ck('stale writes blocked',raises(lambda:s.replay('E'),RuntimeError))
    s.recover();ck('explicit recovery clears stale state',not s.rank()['stale_snapshot'])
    s.set_disabled_roles(['temporal']);ck('role failure safe through adapter',all(x['mode']=='fallback' and x['confidence']<=.3 for x in s.rank()['queue']))
    s.reset();ck('reset preserves monotonic revision and restores normal',s.rank()['revision']>2 and not s.rank()['scenarios'] and all(x['mode']=='normal' for x in s.rank()['queue']))
    # Shared caller-owned list must not modify engine state after commit.
    e=Engine();d='DMA-UTT-011'; old=max((x for x in e.rows('dma_metrics') if x['dma_id']==d),key=lambda x:x['ts']);new={**old,'ts':iso(e.clock+timedelta(days=1)),'data_quality_flags':['ok']};s.ingest('dma_metrics',[new]);new['data_quality_flags'].append('stale');s.set_clock(iso(e.clock+timedelta(days=1)));ck('ingest copies caller-owned lists',s.dma_detail(d)['item']['evidence']['temporal']['flags']==['ok'])
    # Expanded multilingual lexicon: explicit positives/negatives selected from teammate code and novel paraphrases.
    phrases=[('I am not getting water','no_water'),('পানি পাচ্ছি না','no_water'),('supply bondho','no_water'),('pani ashena','no_water'),('very little water','low_pressure'),('প্রেসার কম','low_pressure'),('pipe fete','suspected_leak'),('পানি বের হচ্ছে','suspected_leak'),('no pipe leak','unclear'),('pipe leak na','unclear'),('পাইপ লিক নেই','unclear'),('no water, supply restored','unclear'),('leak repaired but low pressure','low_pressure')]
    for text,label in phrases:ck('intent '+text,intent(text)==label,{'expected':label,'actual':intent(text)})
    # Large adversarial report evidence is read live from generated dataset; full rank computed only on mutation.
    s.reset();s.replay('B');rows=[json.loads(x) for x in (ROOT/'evidence'/'adversarial'/'report_flood.jsonl').read_text().splitlines()];t=time.perf_counter();ing=s.ingest('citizen_reports',rows);elapsed=time.perf_counter()-t;s.replay('C');full=s.rank(compact=False);compact=s.rank();fb=len(json.dumps(full,ensure_ascii=False).encode());cb=len(json.dumps(compact,ensure_ascii=False).encode());q=s.dma_detail('DMA-DHN-003')['item'];page=s.report_evidence('DMA-DHN-003',limit=100)
    ck('10k flood accepted',ing['result']['accepted']==10000,ing['result']['accepted']);ck('compact flood payload < 10% full',cb<.1*fb,{'full_bytes':fb,'compact_bytes':cb})
    ck('flood member page bounded',page['total']==10010 and len(page['items'])==100)
    ck('flood decision preserved',q['pattern']=='report_only_conflict' and q['next_step']=='verification' and q['confidence']<=.42)
    ck('flood detail avoids giant cluster payload','clusters' not in q['evidence']['citizen'])
    lat=[]
    def read(_):
        t=time.perf_counter();r=s.rank();assert r['revision']==compact['revision'];return (time.perf_counter()-t)*1000
    t=time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:lat=list(pool.map(read,range(200)))
    wall=time.perf_counter()-t;lat.sort();bench={'scope':'In-process synchronized compact cached reads, NOT HTTP or database','requests':200,'concurrency':8,'elapsed_seconds':round(wall,3),'p95_ms':round(lat[189],3),'throughput_per_second':round(200/wall,2),'full_bytes':fb,'compact_bytes':cb,'flood_mutation_seconds':round(elapsed,3)}
    # coordinated reports targeting several DMAs, each safe with no new hydraulic corroboration
    s=IntelligenceService();e=Engine();dm=['DMA-DHN-003','DMA-UTT-011','DMA-BRD-005'];flood=[]
    for i in range(3000):
        target=dm[i%3];flood.append({'report_id':f'MULTI-{i:05}','dma_id_hint':target,'ts':iso(e.clock-timedelta(seconds=i%1800)),'channel':'social','text':f'no water urgent post {i}','language':'en'})
    (ROOT/'evidence'/'adversarial'/'multi_dma_report_flood.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in flood));rr=s.ingest('citizen_reports',flood);ck('coordinated multi-DMA flood accepted',rr['result']['accepted']==3000)
    for d in dm:
        q=s.dma_detail(d)['item'];ck('multi-DMA flood avoids acoustic dispatch '+d,q['next_step']!='acoustic_survey' and not q['auto_dispatch'])
    report={'passed':sum(x['pass'] for x in checks),'total':len(checks),'checks':checks,'benchmark':bench};(ROOT/'evidence'/'service_validation.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));print(json.dumps({k:v for k,v in report.items() if k!='checks'},indent=2));raise SystemExit(report['passed']!=report['total'])
if __name__=='__main__':main()
