"""Fast judge demo using saved, deterministic evaluation fixtures, not fabricated outputs."""
import argparse, json, time
from pathlib import Path
from neura_ai import Engine
ROOT=Path(__file__).parent/'evidence'/'adversarial'
def read_rows(name):
    with (ROOT/name).open(encoding='utf-8') as f:return [json.loads(line) for line in f]
def main():
    p=argparse.ArgumentParser();p.add_argument('--case',choices=['flood','flood-c','invalid','scale','roles'],default='flood-c');p.add_argument('--out',type=Path);a=p.parse_args();e=Engine();started=time.perf_counter();report={}
    if a.case.startswith('flood'):
        e.replay('B');report['ingest']=e.ingest('citizen_reports',read_rows('report_flood.jsonl'),'adversarial_flood');
        if a.case=='flood-c':e.replay('C')
    elif a.case=='invalid':
        before=e.rank();r=e.ingest('dma_metrics',read_rows('invalid_metrics.jsonl'),'adversarial_invalid');report.update(accepted=r['accepted'],rejected=len(r['rejected']),state_unchanged=e.rank()==before)
    elif a.case=='scale':
        data=json.loads((ROOT/'scale_inputs.json').read_text(encoding='utf-8'));report['master']=e.ingest('dma_master',data['dma_master'],'adversarial_scale');report['metrics']=e.ingest('dma_metrics',data['dma_metrics'],'adversarial_scale')
    snap=e.rank(['temporal','hydraulic','citizen','impact'] if a.case=='roles' else []);report.update(case=a.case,policy_version=snap['policy_version'],as_of=snap['as_of'],dma_count=len(snap['queue']),auto_dispatch=snap['auto_dispatch'],elapsed_seconds=round(time.perf_counter()-started,3),top_queue=[{k:q[k] for k in ('rank','dma_id','priority_score','confidence','pattern','next_step','degraded','mode','review_required')} for q in snap['queue'][:8]])
    if a.case.startswith('flood'):
        q=next(x for x in snap['queue'] if x['dma_id']=='DMA-DHN-003');c=q['evidence']['citizen'];report['flood']={k:c[k] for k in ('raw_count','cluster_count','meaningful_clusters')};report['flood'].update(confidence=q['confidence'],next_step=q['next_step'])
    if a.out:a.out.write_text(json.dumps(snap,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
if __name__=='__main__':main()
