import argparse, json, csv
from pathlib import Path
from .engine import Engine

def main():
    p=argparse.ArgumentParser(description='NeuraHack decision-intelligence replay and export')
    p.add_argument('--data-dir'); p.add_argument('--scenario',default='',help='A, B, C, D, E or BC (fresh baseline each invocation)'); p.add_argument('--disable',default='',help='Comma-separated roles: temporal,hydraulic,citizen,impact'); p.add_argument('--out',type=Path); p.add_argument('--invalid',action='store_true'); p.add_argument('--history',type=Path)
    a=p.parse_args(); e=Engine(a.data_dir)
    for s in a.scenario.replace(',','').upper(): e.replay(s)
    if a.invalid: e.ingest_csv('dma_metrics',e.root/'samples'/'invalid_ingest.csv','invalid_fixture')
    r=e.rank(a.disable.split(',') if a.disable else []); r['audit']=e.audit; r['ingest_rejections']=e.rejections
    if a.history:
        a.history.parent.mkdir(parents=True,exist_ok=True)
        with a.history.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=['dma_id','ts','metered_consumption_kl','night_flow_kl_h','inflow_kl','data_quality_flags','source']); w.writeheader()
            for row in e.rows('dma_metrics'):
                if row['source']=='generated_baseline': w.writerow({**row,'data_quality_flags':'|'.join(row['data_quality_flags'])})
    if a.out:
        a.out.parent.mkdir(parents=True,exist_ok=True); a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
    else: print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
