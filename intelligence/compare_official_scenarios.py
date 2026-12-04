"""Compare native full engines on official scenarios (each uses its own baseline generator)."""
import sys,logging,json
from pathlib import Path
from neura_ai import Engine
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'evaluation'/'teammate_original'))
from nrw_engine import Engine as Peer
logging.disable(logging.CRITICAL)
result={}
for name in ('','A','B','C','D','E','BC'):
    p=Peer(data_dir=ROOT/'Data_Pack');p.load_baseline();v=Engine()
    for s in name:p.replay(s);v.replay(s)
    x=p.rank();y=v.rank();result[name or 'baseline']={'peer':{'ranker':x['ranker'],'queue':[{'dma_id':i['dma_id'],'rank':i['rank'],'priority':i['priority'],'confidence':i['confidence_value'],'pattern':i['decision'],'crew':i.get('suggested_crew')} for i in x['queue']]},'v4':{'queue':[{k:i[k] for k in ('dma_id','rank','priority_score','confidence','pattern','crew_recommendation')} for i in y['queue']]}}
(ROOT/'evidence'/'peer_official_scenarios.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
print('Wrote seven full-engine scenario comparisons.')
