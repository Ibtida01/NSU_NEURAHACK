"""Integration only. The locked v4.1 IntelligenceService owns ranking and validation."""
import csv
import io
import json
import sys
from datetime import datetime
from pathlib import Path
from . import config, db
from .obs import event, INGEST_ROWS

sys.path.insert(0, str(config.ROOT / 'intelligence'))
from neura_ai.service import IntelligenceService, RevisionConflict
from neura_ai.engine import dt, iso

engine = None
ROLE_NAMES = {'temporal':'Night flow','hydraulic':'Pressure','citizen':'Citizen reports','impact':'Impact',
              'corroboration':'Corroboration','verification':'Verification','billing_review':'Billing review'}
ROLE_MAP = {'reports':'citizen'}


def start():
    global engine
    engine = IntelligenceService(config.DATA_DIR)
    event('engine_started', version='4.1.0')
    return True


def _apply(kind, payload):
    if kind == 'ingest': return engine.ingest(payload['entity'], payload['rows'], payload['source'])
    if kind == 'replay': return engine.replay(payload['scenario'])
    if kind == 'clock': return engine.set_clock(payload['timestamp'])
    if kind == 'case': return engine.update_work_order(payload['update'], payload['actor'])
    if kind == 'roles': return engine.set_disabled_roles(payload['roles'])
    if kind == 'feed':
        # Public service has no arbitrary feed overlay method. Use its atomic commit boundary,
        # with the same validation and state representation as official scenario C.
        def operation(e):
            doc=payload['doc']; e.validate('pressure_feed_status', doc)
            for row in doc['sensors'] + doc['dma_metric_overlay']:
                if (row['dma_id'],) not in e.data['dma_master']: raise ValueError('unknown DMA in feed')
            for row in doc['sensors']:
                dt(row['last_live_at'])
                old=e.sensor_status.get(row['sensor_id'])
                if old and dt(row['last_live_at']) < dt(old['last_live_at']): raise ValueError('feed heartbeat regression')
                if dt(row['last_live_at']) > e.clock: raise ValueError('future heartbeat: advance replay clock first')
            for row in doc['dma_metric_overlay']:
                if dt(row['ts']) > e.clock: raise ValueError('future overlay: advance replay clock first')
                old=e.flag_overlays.get(row['dma_id'])
                if old and dt(row['ts']) < dt(old['ts']): raise ValueError('overlay timestamp regression')
            e.global_ingest_status=doc['global_ingest_status']
            for row in doc['sensors']: e.sensor_status[row['sensor_id']]=row
            for row in doc['dma_metric_overlay']: e.flag_overlays[row['dma_id']]=row
            return {'accepted':len(doc['sensors'])+len(doc['dma_metric_overlay']), 'rejected':[]}
        return engine._commit(operation)
    raise ValueError('unknown journal command')


def command(kind, payload):
    # HTTP writes are serialized and journal + DB projection share one SQLite transaction.
    result = _apply(kind, payload)
    db.q('INSERT INTO engine_journal(kind,payload) VALUES (?,?)',(kind,json.dumps(payload,ensure_ascii=False,allow_nan=False)))
    return result


def catch_up():
    for row in db.q('SELECT kind,payload FROM engine_journal ORDER BY id'):
        _apply(row['kind'],json.loads(row['payload']))


def reset():
    engine.reset()


def raw_rows(entity):
    # Read-only projection: the locked public service exposes evidence but not raw tables.
    # Copy while holding its lock, never write engine internals here.
    from copy import deepcopy
    with engine._lock:
        e=engine._engine
        if entity=='feed_status': return deepcopy([{**x,'global_ingest_status':e.global_ingest_status} for x in e.sensor_status.values()])
        if entity=='dma_flag_overlays': return deepcopy(list(e.flag_overlays.values()))
        return deepcopy(e.rows(entity))


def project(entity=None):
    from . import cases, ingest
    entities = [entity] if entity else list(ingest.KEYS)+['feed_status','dma_flag_overlays']
    for k in entities:
        rows=raw_rows(k)
        if k=='work_orders':
            for row in rows:
                existing=cases.get(row['wo_id'])
                if not existing: cases.upsert_work_order(row,row.get('source','engine'))
                elif existing['status'] != row['status']:
                    cases.apply_work_order_update(row,row.get('source','engine'))
            continue
        keys=ingest.KEYS.get(k, ['sensor_id'] if k=='feed_status' else ['dma_id','ts'])
        # Only accepted normalized rows are stored; exact replacement clears superseded overlay state.
        db.q('DELETE FROM records WHERE entity=?',(k,))
        db.many('INSERT INTO records VALUES (?,?,?,?,?,?)',[(k,'|'.join(str(r[f]) for f in keys),json.dumps({a:b for a,b in r.items() if a!='source'},ensure_ascii=False,allow_nan=False),r.get('source','engine'),int(r.get('source')=='generated_baseline'),db.now()) for r in rows])


def ingest_bytes(entity, content, name):
    from . import ingest
    text=content.decode('utf-8-sig')
    if entity=='pressure_feed_status':
        result=command('feed',{'doc':json.loads(text)})['result']; project('feed_status'); project('dma_flag_overlays')
    elif entity=='work_order_update':
        update=json.loads(text)
        command('case',{'update':update,'actor':'upload:'+name}); project('work_orders'); result={'accepted':1,'rejected':[],'unchanged':0}
    else:
        rows=list(csv.DictReader(io.StringIO(text)))
        # Avoid serializing non-JSON numbers; CSV inputs are strings and engine validates them.
        result=command('ingest',{'entity':entity,'rows':rows,'source':name})['result']; project(entity)
        for error in result['rejected']:
            ingest._reject(entity,name,error['row']+1,[error['reason']],{})
    INGEST_ROWS.labels(entity,'accepted').inc(result['accepted'])
    event('ingest_accepted',entity=entity,source=name,accepted=result['accepted'],rejected=len(result['rejected']))
    return {'accepted':result['accepted'],'rejected':len(result['rejected']),'unchanged':result.get('unchanged',0)}


def replay(batch_id):
    if batch_id=='INVALID': return ingest_bytes('dma_metrics',(config.DATA_DIR/'samples/invalid_ingest.csv').read_bytes(),'invalid_ingest.csv')
    before=engine.rank()['scenarios']
    before_counts={k:len(raw_rows(k)) for k in ('dma_metrics','citizen_reports','feed_status','dma_flag_overlays')}
    command('replay',{'scenario':batch_id})
    project()
    n=sum(max(0,len(raw_rows(k))-v) for k,v in before_counts.items())+int('E' in batch_id and 'E' not in before)
    return {'accepted':n,'rejected':0,'unchanged':int(all(x in before for x in batch_id))}


def create_case(case):
    row={'wo_id':case['case_id'],'dma_id':case['dma_id'],'opened_at':engine.rank()['as_of'], 'type':case['type'],'status':'open','assignee_role':case['owner']}
    r=command('ingest',{'entity':'work_orders','rows':[row],'source':'operator'})['result']
    if r['rejected']: raise ValueError(str(r['rejected']))


def work_order_status(case, actor='operator'):
    payload={'wo_id':case['case_id'],'status':case['status'],'assignee_role':case['assignee_role'] or case['owner']}
    for k in ('resolution_code','notes'):
        if case.get(k): payload[k]=case[k]
    if case['status']=='closed':
        previous=next((r for r in raw_rows('work_orders') if r['wo_id']==case['case_id']),{})
        payload['closed_at']=previous.get('closed_at') or engine.rank()['as_of']
    command('case',{'update':payload,'actor':actor})


def set_switches(disabled, fusion_down):
    roles=sorted({'temporal','hydraulic','citizen','impact'} if fusion_down else {ROLE_MAP.get(x,x) for x in disabled})
    if roles!=engine.health()['disabled_roles']: command('roles',{'roles':roles})


def _ev(role,code,text,value=None,fields=None):
    return {'role':role,'code':code,'text':text,'value':value,'fields':fields or []}


def _evidence(q):
    e=q.get('evidence',{}); t=e.get('temporal',{}); h=e.get('hydraulic',{}); c=e.get('citizen',q.get('citizen_summary',{})); i=e.get('impact',{})
    out=[]
    if t.get('observation_ts'): out.append(_ev('temporal','night_flow',f"Night-flow change: {t.get('night_uplift_pct')}%; baseline days: {t.get('baseline_days')}; observed {t['observation_ts']}",t.get('night_uplift_pct')))
    for a in h.get('events',[]): out.append(_ev('hydraulic','pressure_event',f"{a['event_id']}: {a.get('pressure_kpa')} kPa; {a.get('feed_status')}",a.get('pressure_kpa')))
    out.append(_ev('reports','report_clusters',f"{c.get('raw_count',0)} reports → {c.get('cluster_count',0)} clusters; {c.get('meaningful_clusters',0)} meaningful",c.get('cluster_count',0)))
    for w in i.get('work_orders',[]): out.append(_ev('impact','work_order',f"{w['wo_id']}: {w['status']}",w.get('sla_hours_remaining')))
    for w in q.get('recent_repairs',[]): out.append(_ev('impact','recent_repair',f"{w['wo_id']}: {w['resolution_code']} at {w['closed_at']}"))
    return out


def to_item(q):
    failures=q['failed_roles']; evidence=q.get('evidence',{}); quality=q['quality']; c=q.get('citizen_summary',evidence.get('citizen',{})); factors=[]
    for k,p in q['factors'].items():
        name='reports' if k=='citizen' else k
        factors.append({'role':name,'name':ROLE_NAMES.get(k,k.replace('_',' ').capitalize()),'value':f'{p:.3f} priority points','points':p,'contribution':p,'status':'disabled' if k in failures else 'ok','score':evidence.get(k,{}).get('score')})
    step=q['next_step']; crew=q['crew_recommendation']; trace=q['policy_trace']; reasons=[x['rule'] for x in trace]
    if q['degraded']: reasons.append('stale_feed')
    if crew:
        # A durable human assignment can consume a crew even if the engine's source says available.
        from . import cases
        if cases.crew_load(crew['crew_id']): crew=None
        else:
            record=next((r for r in raw_rows('crews') if r['crew_id']==crew['crew_id']),{})
            crew={**crew,'crew_name':record.get('crew_name',crew['crew_id'])}
    return {'dma_id':q['dma_id'],'priority_score':q['priority_score'],'confidence':q['confidence'],'review_required':True,
            'review_reasons':reasons,'patterns':[q['pattern']],'factors':factors,'agreement':{k:'down' if ROLE_MAP.get(k,k) in failures else 'ok' for k in config.ROLES},'conflicts':[],
            'next_step':step.replace('_',' '),'next_step_crew_type':step if step in ('acoustic_survey','pressure_survey','meter_audit') else None,
            'alternatives':[{'explanation':a['hypothesis'].replace('_',' '),'status':a['assessment'],'reason':a['basis']} for a in q['hypotheses']],
            'caveats':q['caveats'],'evidence':_evidence(q),'impact':{'critical_sites':evidence.get('impact',{}).get('critical_sites',[]),'apparent_loss_kl_day':evidence.get('temporal',{}).get('apparent_loss_kl_day')},
            'degraded':q['degraded'],'alert_en':q['explanation'],'alert_bn':q['explanation_bn'],'alert_banglish':q['explanation_banglish'],
            'summary':q['explanation'],'decision':q['pattern'],'decision_label':q['pattern'].replace('_',' ').capitalize(),
            'rule_fired':'; '.join(a['rule']+': '+a['reason'] for a in trace),'policy_trace':trace,'suggested_crew':crew,
            'crew_note':q.get('crew_constraint'),'data_freshness':quality,'citizen_summary':c,'recent_repairs':q.get('recent_repairs',[]),
            'reasoning':{'priority':q['priority_score'],'confidence':q['confidence']},'auto_dispatch':False}


def rank(as_of=None):
    if as_of and dt(as_of)>dt(engine.rank()['as_of']): command('clock',{'timestamp':as_of})
    r=engine.rank(); failures={x for q in r['queue'] for x in q['failed_roles']}; gaps=['reports' if x=='citizen' else x for x in sorted(failures)]
    roles={name:{'status':'down' if ROLE_MAP.get(name,name) in failures else 'up','reason':'disabled by operator' if ROLE_MAP.get(name,name) in engine.health()['disabled_roles'] else None,'version':r['policy_version']} for name in config.ROLES}
    return {'mode':'last_snapshot' if r['stale_snapshot'] else 'fallback' if len(failures)==4 else 'fusion','items':[to_item({**q,'evidence':engine.dma_detail(q['dma_id'])['item']['evidence']}) for q in r['queue']], 'roles':roles,'gaps':gaps,'policy_version':r['policy_version'],'model_version':r['policy_version'],'as_of':r['as_of'],'global_ingest_status':r['global_ingest_status'],'system_caveats':[],'unmapped_reports':[],'unmapped_report_count':r.get('unmapped_report_count',0),'revision':r['revision'],'read_only':r['read_only']}


def generated_history():
    if engine is None:return None
    rows=[x for x in raw_rows('dma_metrics') if x['source']=='generated_baseline']; dates=[x['ts'] for x in rows]
    return {'rows':len(rows),'from':min(dates,default=None),'to':max(dates,default=None),'dmas':len({x['dma_id'] for x in rows})}


def detail(dma_id):
    if engine is None:return None
    try:q=engine.dma_detail(dma_id)['item']
    except StopIteration:return None
    ev=_evidence(q); roles={}
    for k in ('temporal','hydraulic','citizen','impact'):
        name='reports' if k=='citizen' else k; e=q['evidence'][k]; down=k in q['failed_roles']; roles[name]={'status':'down' if down else 'degraded' if e.get('degraded') else 'up','score':e.get('score'),'confidence':None,'patterns':[e['pattern']] if e.get('pattern') else [],'evidence':[x for x in ev if x['role']==name],'details':e}
    metrics=sorted([{**x,'is_generated':x['source']=='generated_baseline'} for x in raw_rows('dma_metrics') if x['dma_id']==dma_id and dt(x['ts'])<=dt(engine.rank()['as_of'])],key=lambda x:x['ts'])
    t=q['evidence']['temporal']; base=t.get('night_baseline')
    return {'roles':roles,'metrics':metrics,'night_flow_baseline':{'median':base} if base is not None else None,'item':to_item(q)}
