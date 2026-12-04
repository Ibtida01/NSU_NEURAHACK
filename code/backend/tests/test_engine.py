"""Production v4.1 integration tests in a subprocess, isolated from mock fixtures."""
import os, subprocess, sys
SCRIPT=r'''
import os,tempfile,json,csv,io
from concurrent.futures import ThreadPoolExecutor
os.environ['DB_PATH']=os.path.join(tempfile.mkdtemp(),'test-v41.db');os.environ['USE_MOCK']='0'
from fastapi.testclient import TestClient
from app.main import app
from app import config
from app.engine_adapter import IntelligenceService

def items(q):return {i['dma_id']:i for i in q['items']}
def assert_matches(c,reference):
    q=c.get('/queue').json(); actual=items(q)
    for x in reference.rank()['queue']:
        a=actual[x['dma_id']]; assert (a['priority_score'],a['confidence'],a['decision'])==(x['priority_score'],x['confidence'],x['pattern']), (a,x)
    return q
with TestClient(app) as c:
    ref=IntelligenceService(config.DATA_DIR)
    h=c.get('/health').json();assert h['model_package']=='neura_ai' and h['model_version']=='4.1.0',h
    q=assert_matches(c,ref);assert q['items'][0]['dma_id']=='DMA-GUL-014'
    for s in 'ABCDE':
        assert c.post('/ops/reset').status_code==200
        ref=IntelligenceService(config.DATA_DIR);ref.replay(s)
        r=c.post('/batches/'+s+'/ingest');assert r.status_code==200,r.text
        assert_matches(c,ref)
    c.post('/ops/reset');ref=IntelligenceService(config.DATA_DIR);ref.replay('BC')
    assert c.post('/batches/BC/ingest').status_code==200
    q=assert_matches(c,ref);m=items(q)['DMA-MDP-007'];assert m['confidence']<=.35 and not m['suggested_crew']
    d=c.get('/dma/DMA-GUL-014').json();assert d['latest_reading']['observed_at']=='2025-12-01T00:00:00Z' and 'stale' in d['latest_reading']['data_quality_flags']
    assert c.post('/batches/INVALID/ingest').json()['rejected']==6
    assert len(c.get('/ingest/rejects').json())==6
    assert c.post('/ops/reset').status_code==200
    # Case transition, review, crew shift and capacity, repair and audit.
    path='/cases/WO-8831/transition'; a={'actor':'OPS-01','action':'assign','crew_id':'CREW-N1'}
    assert c.post(path,json=a).status_code==409
    assert c.post(path,json={**a,'reviewed':True}).status_code==200
    assert c.post(path,json={'actor':'CREW-N1','action':'acknowledge'}).status_code==200
    assert c.post(path,json={'actor':'CREW-N1','action':'close','resolution_code':'leak_repaired'}).status_code==200
    case=c.get('/cases/WO-8831').json();assert case['case']['status']=='closed' and len(case['audit'])==4
    assert c.post(path,json={'actor':'OPS-01','action':'reopen'}).status_code==409
    assert c.post('/ops/reset').status_code==200
    # Upload original judge flood from verified evidence and paginate.
    f=config.ROOT/'intelligence/evidence/adversarial/report_flood.jsonl'
    rows=[json.loads(line) for line in f.read_text().splitlines()]; buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
    assert c.post('/batches/B/ingest').status_code==200
    r=c.post('/ingest/citizen_reports',files={'file':('flood.csv',buf.getvalue(),'text/csv')});assert r.status_code==200,r.text;assert r.json()['accepted']==10000,r.text
    q=c.get('/queue');assert len(q.content)<100000,len(q.content);d=items(q.json())['DMA-DHN-003'];assert d['citizen_summary']['raw_count']==10010 and d['citizen_summary']['cluster_count']==54 and d['decision']=='report_only_conflict' and not d['suggested_crew']
    rev=q.json()['revision'];p=c.get('/dma/DMA-DHN-003/report-evidence',params={'limit':100,'revision':rev}).json();assert len(p['items'])==100 and p['total']==10010
    # Concurrent compare-and-swap on same persistent revision.
    def write(_):return c.post('/ops/roles/reports',json={'enabled':False},headers={'If-Match':str(rev)}).status_code
    with ThreadPoolExecutor(2) as pool: assert sorted(pool.map(write,range(2)))==[200,409]
    assert c.get('/dma/DMA-DHN-003/report-evidence',params={'revision':rev}).status_code==409
    assert c.post('/ops/roles/reports',json={'enabled':True}).status_code==200
    assert c.post('/ops/fusion',json={'enabled':False}).json()['ranker_mode']=='fallback'
    assert c.post('/ops/fusion',json={'enabled':True}).status_code==200
    assert c.post('/ops/db',json={'enabled':False}).status_code==200
    stale=c.get('/queue').json();assert stale['read_only'] and all(not i['suggested_crew'] for i in stale['items'])
    assert c.post('/ops/reset').status_code==503
    assert c.post('/ops/db',json={'enabled':True}).status_code==200
    before=c.get('/queue').json(); assert not before['read_only']
with TestClient(app) as c:
    after=c.get('/queue').json(); assert after['revision']==before['revision'] and items(after)['DMA-DHN-003']['citizen_summary']['raw_count']==10010
    assert [i['priority_score'] for i in after['items']]==[i['priority_score'] for i in before['items']]
    assert c.post('/ops/reset').status_code==200
    assert c.get('/queue').json()['items'][0]['priority_score']==73.37
print('ok')
'''
def test_engine_end_to_end():
    r=subprocess.run([sys.executable,'-c',SCRIPT],cwd=os.path.dirname(os.path.dirname(__file__)),capture_output=True,text=True,timeout=240,env={**os.environ,'PYTHONPATH':'.','OPERATOR_WRITE_TOKEN':''})
    assert r.returncode==0 and r.stdout.strip().endswith('ok'),r.stderr[-5000:]
