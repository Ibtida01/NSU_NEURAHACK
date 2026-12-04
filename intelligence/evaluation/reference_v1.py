"""CPU-only decision intelligence. No network, GPU or ground-truth inputs."""
from __future__ import annotations
import csv, json, math, random, re, unicodedata, copy
from pathlib import Path
from datetime import datetime, timedelta, timezone
from statistics import median
from difflib import SequenceMatcher
from collections import defaultdict
from jsonschema import Draft202012Validator, FormatChecker

VERSION = '1.0.0'
BASE_CLOCK = '2025-12-01T18:00:00Z'
ENTITIES = ['dma_master','dma_metrics','citizen_reports','work_orders','pressure_events','critical_sites','crews','landmark_gazetteer']
KEYS = dict(dma_master=('dma_id',),dma_metrics=('dma_id','ts'),citizen_reports=('report_id',),work_orders=('wo_id',),pressure_events=('event_id',),critical_sites=('site_id',),crews=('crew_id',),landmark_gazetteer=('landmark_id',))
SCENARIOS = {'A':'scenario_a_billing_spike','B':'scenario_b_report_flood','C':'scenario_c_stale_pressure','D':'scenario_d_combined_stress','E':'scenario_e_case_closure'}

def dt(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timezone required')
    return d.astimezone(timezone.utc)
def iso(d): return d.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def clip(x): return min(1.,max(0.,x))
def round3(x): return round(x,3)
def norm(s):
    s=unicodedata.normalize('NFKC',s or '').casefold().replace('\u200c','').replace('\u200d','')
    s=''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)
    return ' '.join(''.join(c if unicodedata.category(c)[0] in 'LMN' else ' ' for c in s).split())
def contains(s, a): return (' '+norm(a)+' ') in (' '+s+' ')
def intent(text):
    t=norm(text)
    if any(contains(t,a) for a in ['no water','water নেই','পানি নেই','পানি আসে না','pani nai','pani nei','pani ashe na','pani ase na','line dry','water outage','পানি নাই','water nai']): return 'no_water'
    if any(contains(t,a) for a in ['low pressure','pressure low','চাপ কম','চাপ খুব কম','চাপ একদম কম','pani kom','pani chap kom','chap kom','pressure kom','trickle','পানির চাপ কম']): return 'low_pressure'
    if any(contains(t,a) for a in ['leak','burst','pipe burst','পাইপ ফেটে','পানি চুঁইয়ে','pipe fata','pipe leak']): return 'suspected_leak'
    return 'unclear'

def quantile(xs,p):
    a=sorted(xs); k=(len(a)-1)*p; l=int(k); return a[l]+(a[min(l+1,len(a)-1)]-a[l])*(k-l)
def robust(xs, floor):
    m=median(xs); return m,max(1.4826*median([abs(x-m) for x in xs]),floor)

class Engine:
    def __init__(self, data_dir=None, seed=2026, load_starter=True):
        self.root=Path(data_dir or Path(__file__).resolve().parents[1]/'Data_Pack')
        self.seed=seed; self.clock=dt(BASE_CLOCK)
        self.data={k:{} for k in ENTITIES}; self.audit=[]; self.rejections=[]; self.sensor_status={}; self.flag_overlays={}; self.global_ingest_status='ok'; self.applied=[]
        self.schemas={p.name.split('.')[0]:json.loads(p.read_text(encoding='utf-8')) for p in (self.root/'schemas').glob('*.json')}
        self.validators={k:Draft202012Validator(v,format_checker=FormatChecker()) for k,v in self.schemas.items()}
        if load_starter:
            for k in ENTITIES: self.ingest_csv(k,self.root/'samples'/f'{k}.csv',source='starter')
            self.generate_history()
    def rows(self,k): return list(self.data[k].values())
    def validate(self,k,row):
        self.validators[k].validate(row)
        for f,v in row.items():
            if isinstance(v,float) and not math.isfinite(v): raise ValueError('nonfinite numeric value')
            if v is not None and f in ('ts','ts_start','ts_end','opened_at','closed_at','shift_start','shift_end','last_live_at'): dt(v)
        if k!='dma_master' and row.get('dma_id') and (row['dma_id'],) not in self.data['dma_master']: raise ValueError('unknown DMA')
        if row.get('dma_id_hint') and (row['dma_id_hint'],) not in self.data['dma_master']: raise ValueError('unknown DMA hint')
        for f,b in [('lat',90),('lon',180),('centroid_lat',90),('centroid_lon',180)]:
            if row.get(f) is not None and abs(row[f])>b: raise ValueError('invalid coordinate')
        if k=='dma_metrics' and row.get('inflow_kl') is not None and row['night_flow_kl_h']>row['inflow_kl']/24: raise ValueError('night flow exceeds mean hourly inflow')
        if k=='pressure_events' and row.get('ts_end') and dt(row['ts_end'])<dt(row['ts_start']): raise ValueError('event end before start')
        if k=='crews' and dt(row['shift_end'])<=dt(row['shift_start']): raise ValueError('invalid shift')
    def normalize(self,k,row):
        out={}
        for f,prop in self.schemas[k]['properties'].items():
            if f not in row: continue
            v=row[f]; typ=prop.get('type'); types=typ if isinstance(typ,list) else [typ]
            if v is None or (isinstance(v,str) and v.strip().lower() in ('','null')):
                if 'null' in types: out[f]=None
                elif f in self.schemas[k].get('required',[]): out[f]=None
                continue
            if 'number' in types: v=float(v)
            elif 'integer' in types:
                if float(v)!=int(float(v)): raise ValueError('noninteger')
                v=int(v)
            elif 'array' in types and isinstance(v,str): v=[x.strip() for x in v.split('|')]
            if prop.get('format')=='date-time' and v is not None: v=iso(dt(v))
            out[f]=v
        return out
    def ingest(self,k,rows,source='live'):
        accepted=0; rejected=[]; unchanged=0
        for i,r in enumerate(rows,1):
            try:
                row=self.normalize(k,r); self.validate(k,row)
                row.pop('ground_truth_tag',None) # never persisted in ranking data
                key=tuple(row[f] for f in KEYS[k]); row['source']=source
                old=self.data[k].get(key)
                if old and {a:b for a,b in old.items() if a!='source'}=={a:b for a,b in row.items() if a!='source'}: unchanged+=1; continue
                if old and k=='work_orders': raise ValueError('use explicit work order update')
                self.data[k][key]=row; accepted+=1
            except Exception as e:
                # Schema error messages can include citizen text: only log field path, not values.
                err=('schema:'+('.'.join(map(str,e.absolute_path)) or 'record')+':'+str(e.validator)) if hasattr(e,'absolute_path') else ('invalid numeric or timestamp' if isinstance(e,(ValueError,TypeError)) and not str(e) in ('unknown DMA','unknown DMA hint','invalid coordinate','night flow exceeds mean hourly inflow','event end before start','invalid shift','use explicit work order update','nonfinite numeric value') else str(e))
                rejected.append({'entity':k,'row':i,'source':source,'reason':err})
        self.rejections.extend(rejected)
        self.audit.append({'event':'ingest','entity':k,'source':source,'accepted':accepted,'rejected':len(rejected),'unchanged':unchanged,'at':iso(self.clock)})
        return {'accepted':accepted,'rejected':rejected,'unchanged':unchanged}
    def ingest_csv(self,k,path,source='live'):
        with open(path,encoding='utf-8-sig',newline='') as f: return self.ingest(k,csv.DictReader(f),source)
    def generate_history(self):
        rng=random.Random(self.seed)
        originals=self.rows('dma_metrics'); first_global=min(dt(r['ts']) for r in originals)
        generated=[]
        for d in self.rows('dma_master'):
            rs=sorted([r for r in originals if r['dma_id']==d['dma_id'] and r['data_quality_flags']==['ok']],key=lambda r:r['ts'])
            if not rs: continue
            a=rs[0]; base_loss=a['inflow_kl']-a['metered_consumption_kl']
            for i in range(42,0,-1):
                ts=first_global-timedelta(days=i); week=1+0.025*math.sin(ts.weekday()*2*math.pi/7)
                c=max(0,a['metered_consumption_kl']*week*(1+rng.gauss(0,.022)))
                n=max(0,a['night_flow_kl_h']*(1+rng.gauss(0,.025)))
                loss=max(0,base_loss*(1+rng.gauss(0,.10)))
                inflow=max(c+loss,n*24+1)
                generated.append(dict(dma_id=d['dma_id'],ts=iso(ts),metered_consumption_kl=round(c,3),night_flow_kl_h=round(n,3),inflow_kl=round(inflow,3),data_quality_flags=['ok']))
        self.ingest('dma_metrics',generated,'generated_baseline')
    def replay(self,scenario):
        s=scenario.upper(); folder=self.root/'scenarios'/SCENARIOS[s]
        if s in self.applied: return {'scenario':s,'unchanged':True}
        if s in ('A','B','D','E'):
            f=folder/('dma_metrics_normalize.csv' if s=='E' else 'dma_metrics_overlay.csv')
            with f.open(encoding='utf-8') as h: rs=list(csv.DictReader(h))
            self.clock=max(self.clock,max(dt(r['ts']) for r in rs)); self.ingest('dma_metrics',rs,'scenario_'+s)
        if s=='B': self.ingest_csv('citizen_reports',folder/'citizen_reports_burst.csv','scenario_B')
        if s=='C':
            r=json.loads((folder/'pressure_feed_status.json').read_text()); self.validate('pressure_feed_status',r)
            for a in r['sensors']+r['dma_metric_overlay']:
                if (a['dma_id'],) not in self.data['dma_master']: raise ValueError('unknown DMA in overlay')
            self.global_ingest_status=r['global_ingest_status']; self.clock=max(self.clock,max(dt(a['ts']) for a in r['dma_metric_overlay']))
            for a in r['sensors']: self.sensor_status[a['sensor_id']]=a
            for a in r['dma_metric_overlay']: self.flag_overlays[a['dma_id']]=a
        if s=='E':
            r=json.loads((folder/'work_order_update.json').read_text()); self.update_work_order(r,actor='scenario_E')
        self.applied.append(s); self.audit.append({'event':'scenario_replay','scenario':s,'at':iso(self.clock)})
        return {'scenario':s,'clock':iso(self.clock)}
    def update_work_order(self,update,actor='operator'):
        self.validate('work_order_update',update); key=(update['wo_id'],); old=self.data['work_orders'][key]
        permitted={'wo_id','status','closed_at','resolution_code','notes','assignee_role'}
        if set(update)-permitted: raise ValueError('unsupported case update field')
        new={**old,**update}
        if actor!='scenario_E':
            transitions={'open':{'assigned','escalated'},'assigned':{'in_progress','escalated'},'in_progress':{'closed','escalated'},'escalated':{'assigned','in_progress','closed'},'closed':set()}
            if new['status']!=old['status'] and new['status'] not in transitions[old['status']]: raise ValueError('invalid case transition')
            if new['status'] in ('assigned','in_progress','closed','escalated') and not new.get('assignee_role'): raise ValueError('case owner required')
            if new['status']=='closed' and not (new.get('closed_at') and new.get('resolution_code')): raise ValueError('closure time and resolution required')
        self.validate('work_orders',new); self.data['work_orders'][key]=new
        self.audit.append({'event':'case_transition','at':iso(self.clock),'actor':actor,'wo_id':key[0],'owner':new.get('assignee_role'),'previous_status':old['status'],'status':new['status'],'closed_at':new.get('closed_at'),'resolution_code':new.get('resolution_code'),'notes':new.get('notes')})
    def geolocate(self,r):
        text=norm((r.get('landmark') or '')+' '+r['text']); hits=set()
        for a in self.rows('landmark_gazetteer'):
            if any(contains(text,x) for x in a['aliases'].split('|')+[a['landmark']]): hits.add(a['dma_id'])
        hint=r.get('dma_id_hint')
        if hint and (not hits or hits=={hint}): return hint,'hint'
        if not hint and len(hits)==1: return next(iter(hits)),'gazetteer'
        return None,'ambiguous_or_unmapped'
    def reports(self):
        recent=sorted([r for r in self.rows('citizen_reports') if timedelta(0)<=self.clock-dt(r['ts'])<=timedelta(hours=6)],key=lambda r:r['ts'])
        groups=defaultdict(list); unresolved=[]; ids={}; raw=defaultdict(int)
        for r in recent:
            d,method=self.geolocate(r); it=intent(r['text']); rid=r['report_id']
            if d is None: unresolved.append({'report_id':rid,'reason':method}); continue
            raw[d]+=1
            root=None; reason=None
            if r.get('duplicate_of') in ids and ids[r['duplicate_of']][0]==d: root=ids[r['duplicate_of']][1]; reason='explicit_duplicate'
            if root is None:
                for g in groups[d]:
                    first=g['first']; close=abs((dt(r['ts'])-dt(first['ts'])).total_seconds())<=45*60
                    similar=SequenceMatcher(None,norm(r['text']),norm(first['text'])).ratio()>=.78
                    if close and (similar or (r['channel']==first['channel']=='social' and it==g['intent'] and it!='unclear')):
                        root=g; reason='text_similarity' if similar else 'same_channel_intent_time_cluster'; break
            if root is None:
                root={'first':r,'intent':it,'report_ids':[],'channels':set(),'members':[]}; groups[d].append(root)
            root['report_ids'].append(rid); root['channels'].add(r['channel']); root['members'].append({'report_id':rid,'mapping':method,'duplicate_reason':reason}); ids[rid]=(d,root)
        result={}
        for d,gs in groups.items():
            meaningful=[g for g in gs if g['intent']!='unclear']; channels=set().union(*(g['channels'] for g in meaningful))
            strength=sum(.45 if g['channels']=={'social'} else 1.0 for g in meaningful)
            score=clip((1-math.exp(-strength/2))*(.85+.075*min(2,len(channels))))
            result[d]={'score':round3(score),'raw_count':raw[d],'cluster_count':len(gs),'meaningful_clusters':len(meaningful),'channels':sorted(channels),'clusters':[{'report_ids':g['report_ids'],'intent':g['intent'],'channels':sorted(g['channels']),'members':g['members']} for g in gs]}
        return result,unresolved
    def temporal(self,d):
        rs=sorted([r for r in self.rows('dma_metrics') if r['dma_id']==d and dt(r['ts'])<=self.clock],key=lambda r:r['ts'])
        if not rs: return {'available':False,'score':0,'pattern':'missing_metrics'}
        cur=rs[-1]; flags=cur['data_quality_flags']; ov=self.flag_overlays.get(d)
        if ov and dt(ov['ts'])>=dt(cur['ts']): flags=sorted(set(flags+ov['data_quality_flags']))
        # Protected historical reference: exclude recent 7 days and quality flags.
        base=[r for r in rs if dt(r['ts'])<dt(cur['ts'])-timedelta(days=7) and dt(r['ts'])>=dt(cur['ts'])-timedelta(days=49) and r['data_quality_flags']==['ok'] and r.get('inflow_kl') is not None]
        # Only one observation per day, most recent available.
        base=list({r['ts'][:10]:r for r in base}.values())
        result={'available':False,'score':0,'observation_ts':cur['ts'],'flags':flags,'flags_applied_at':ov['ts'] if ov and dt(ov['ts'])>=dt(cur['ts']) else None,'latest':{k:cur.get(k) for k in ('night_flow_kl_h','inflow_kl','metered_consumption_kl')},'baseline_days':len(base),'source':cur['source'],'pattern':'insufficient_baseline'}
        if len(base)<14: return result
        n=cur['night_flow_kl_h']; nm,ns=robust([r['night_flow_kl_h'] for r in base],max(.15,median([r['night_flow_kl_h'] for r in base])*.035))
        c=cur['metered_consumption_kl']; cm,cs=robust([r['metered_consumption_kl'] for r in base],max(1,median([r['metered_consumption_kl'] for r in base])*.03))
        inf=cur.get('inflow_kl'); losses=[r['inflow_kl']-r['metered_consumption_kl'] for r in base]; lm,ls=robust(losses,max(4,abs(median(losses))*.12)); loss=inf-c if inf is not None else None
        nz=(n-nm)/ns; lz=(loss-lm)/ls if loss is not None else None; uplift=(n/nm-1) if nm else 0
        # Separate leak magnitude from billing/demand; persistent uplift supports current signal, never overrules normalization.
        recent=list({r['ts'][:10]:r for r in rs if dt(r['ts'])>=dt(cur['ts'])-timedelta(days=3) and r['data_quality_flags']==['ok']}.values())
        persistence=sum((r['night_flow_kl_h']-nm)/ns>2 for r in recent)/max(1,len(recent))
        night=clip((nz-1)/5); gap=clip(((lz or 0)-1)/5); physical=clip(.58*night+.32*gap+.10*persistence*night)
        billing='billing_batch' in flags or (loss is not None and loss<0 and (c-cm)/cs>3 and abs(nz)<3)
        prev=next((r for r in reversed(rs[:-1]) if r['ts'][:10]!=cur['ts'][:10] and r.get('inflow_kl') is not None and r['data_quality_flags']==['ok']),None)
        demand=False
        if inf is not None:
            im=median([r['inflow_kl'] for r in base]); dc=c-cm; di=inf-im
            demand=dc/max(cm,1)>.055 and di/max(im,1)>.045 and abs(di-dc)<max(10,abs(lm)*.4)
            if prev:
                dc=c-prev['metered_consumption_kl']; di=inf-prev['inflow_kl']; dn=n-prev['night_flow_kl_h']
                demand=demand or (dc/max(prev['metered_consumption_kl'],1)>.045 and di>0 and abs(di-dc)<max(10,abs(dc)*.3) and abs(dn)<max(1,nm*.06))
        if billing: pattern='billing_artifact'; physical*=.2
        elif physical>=.25: pattern='suspected_loss_and_demand' if demand else 'suspected_physical_loss'
        elif demand: pattern='demand_surge'
        else: pattern='stable_or_weak_signal'
        extra=max(0,loss-lm) if loss is not None else None
        result.update(available=True,score=round3(physical),pattern=pattern,night_baseline=round(nm,3),night_uplift_pct=round(100*uplift,2),night_robust_z=round(nz,2),loss_robust_z=round(lz,2) if lz is not None else None,apparent_loss_kl_day=round(loss,2) if loss is not None else None,baseline_loss_kl_day=round(lm,2),excess_apparent_loss_kl_day=round(extra,2) if extra is not None else None,baseline_loss_reference_range=[round(quantile(losses,.1),2),round(quantile(losses,.9),2)],persistence=round3(persistence),billing_artifact=billing,demand_surge=demand,baseline_generated_days=sum(r['source']=='generated_baseline' for r in base),metric_age_hours=round((self.clock-dt(cur['ts'])).total_seconds()/3600,2))
        return result
    def hydraulic(self,d):
        events=[r for r in self.rows('pressure_events') if r['dma_id']==d and dt(r['ts_start'])<=self.clock]
        sensors=[s for s in self.sensor_status.values() if s['dma_id']==d and dt(s['last_live_at'])<=self.clock]
        explicit={s['sensor_id']:s for s in sensors}; scores=[]; evidence=[]; degraded=False
        for e in events:
            sensor=explicit.get(e.get('sensor_id'),{}); status=sensor.get('feed_status',e.get('feed_status','unknown'))
            end=dt(e['ts_end']) if e.get('ts_end') else self.clock
            last=sensor.get('last_live_at') or e.get('ts_end') or e['ts_start']; age=max(0,(self.clock-end).total_seconds()/3600)
            severity={'low':.22,'medium':.55,'high':.9}[e['severity']]
            value=severity*math.exp(-age/18)
            if status!='live': degraded=True; value*=.2 if status=='stale' else 0
            # Without explicit live heartbeat, an open event is not evidence of a fresh pressure sample.
            if not sensor and not e.get('ts_end') and (self.clock-dt(e['ts_start'])).total_seconds()>24*3600: degraded=True; status='unknown_stale'; value*=.2
            scores.append(value); evidence.append({'event_id':e['event_id'],'sensor_id':e.get('sensor_id'),'pressure_kpa':e['pressure_kpa'],'observed_at':e['ts_start'],'last_live_at':sensor.get('last_live_at'),'last_event_at':last,'feed_status':status,'severity':e['severity'],'ended_at':e.get('ts_end')})
        degraded=degraded or any(s['feed_status']!='live' for s in sensors)
        return {'available':bool(events or sensors),'score':round3(max(scores,default=0)),'degraded':degraded,'events':evidence,'sensors':sensors,'feed_status':'degraded' if degraded else ('live_or_last_event' if events or sensors else 'missing')}
    def impact(self,d,temporal):
        dma=self.data['dma_master'][(d,)]; wo=[r for r in self.rows('work_orders') if r['dma_id']==d and r['status']!='closed' and dt(r['opened_at'])<=self.clock]
        sites=[r for r in self.rows('critical_sites') if r['dma_id']==d]; urgency=0; orders=[]
        elapsed=max(0,(self.clock-dt(BASE_CLOCK)).total_seconds()/3600)
        for w in wo:
            age=(self.clock-dt(w['opened_at'])).total_seconds()/86400; sla=w.get('sla_hours_remaining'); remaining=sla-elapsed if sla is not None else None
            u=max(clip(age/14)*.65,clip(1-remaining/120) if remaining is not None else 0)
            urgency=max(urgency,u); orders.append({**w,'age_days':round(age,2),'estimated_sla_hours_remaining':round(remaining,2) if remaining is not None else None})
        critical=clip(sum({'hospital':1,'clinic':.65,'school':.45,'other':.2}[s['site_type']] for s in sites)); pop=clip(dma.get('population_est',0)/65000)
        loss=clip((temporal.get('excess_apparent_loss_kl_day') or 0)/150) if not temporal.get('billing_artifact') else 0
        score=.35*urgency+.25*critical+.15*pop+.25*loss
        return {'score':round3(score),'urgency':round3(urgency),'criticality':round3(critical),'population_est':dma.get('population_est'),'population_factor':round3(pop),'loss_factor':round3(loss),'work_orders':orders,'critical_sites':sites}
    def rank(self,disabled_roles=()):
        """Pure read-only snapshot. Caller handles DB transactions and concurrency."""
        disabled=set(disabled_roles); report_failure=False
        try:
            if 'citizen' in disabled: raise RuntimeError('disabled')
            reports,unresolved=self.reports()
        except Exception: reports,unresolved={},[]; report_failure=True
        queue=[]
        for dma in self.rows('dma_master'):
            d=dma['dma_id']; failures=[]
            try:
                if 'temporal' in disabled: raise RuntimeError('disabled')
                t=self.temporal(d)
            except Exception: t={'score':0,'available':False,'pattern':'role_unavailable'}; failures.append('temporal')
            try:
                if 'hydraulic' in disabled: raise RuntimeError('disabled')
                h=self.hydraulic(d)
            except Exception: h={'score':0,'available':False,'degraded':True,'events':[],'sensors':[]}; failures.append('hydraulic')
            r=reports.get(d,{'score':0,'raw_count':0,'cluster_count':0,'meaningful_clusters':0,'channels':[],'clusters':[]})
            if report_failure: failures.append('citizen')
            try:
                if 'impact' in disabled: raise RuntimeError('disabled')
                i=self.impact(d,t)
            except Exception: i={'score':0,'urgency':0,'criticality':0,'work_orders':[],'critical_sites':[]}; failures.append('impact')
            ts,hs,rs,iscore=(t['score'],h['score'],r['score'],i['score'])
            stale=h['degraded'] or any(x in t.get('flags',[]) for x in ('stale','estimated','interpolated')) or t.get('metric_age_hours',0)>48
            missing=not t['available'] or t.get('latest',{}).get('inflow_kl') is None or not h['available']
            if h.get('events') and not h.get('sensors') and all(e.get('ended_at') and (self.clock-dt(e['ended_at'])).total_seconds()>48*3600 for e in h['events']): missing=True
            billing=t.get('billing_artifact',False); conflict=rs>=.22 and t['available'] and ts<.18 and hs<.25 and not billing
            physical=ts>=.25; demand=t.get('demand_surge',False)
            factors={'temporal':.44*ts,'hydraulic':.21*hs,'citizen':.19*rs,'impact':.16*iscore}
            # Impact does not create a leak finding; separate investigative priority from certainty.
            corroboration=.08*min(ts,hs) if physical and not stale else 0
            verification_floor=.16*rs if conflict else 0
            artifact_review=.12 if billing else 0
            factors.update(corroboration=corroboration,verification=verification_floor,billing_review=artifact_review)
            priority=clip(sum(factors.values()))
            confidence=.40+.30*ts+.18*hs+.10*rs
            caveats=['Synthetic baseline; confidence is an uncalibrated evidence index, not a probability.']
            if billing: pattern='billing_artifact'; action='meter_audit'; confidence=min(confidence,.55); caveats.append('Billing signature: do not interpret negative apparent loss as a physical leak.')
            elif conflict: pattern='report_only_conflict'; action='verification'; confidence=min(confidence,.42); caveats.append('Reports rose without corroborating DMA/hydraulic evidence; verify independently.')
            elif physical: pattern='suspected_loss_and_demand' if demand else 'suspected_physical_loss'; action='acoustic_survey'
            elif demand: pattern='demand_surge'; action='monitor'
            elif hs>=.25: pattern='hydraulic_stress'; action='pressure_survey'
            elif rs>=.15: pattern='report_driven_suspicion'; action='verification'
            elif i['urgency']>=.25: pattern='open_work_review'; action='case_review'
            else: pattern='stable_or_weak_signal'; action='monitor'
            if missing: confidence=min(confidence,.50); caveats.append('At least one metric or pressure source is missing.')
            if stale: confidence=min(confidence,.35); action='verification'; caveats.append('Degraded feed: retain original readings/timestamps; verify or restore feed before field action.')
            if failures: confidence=min(confidence,.30); action='verification'; caveats.append('Fallback: unavailable roles '+', '.join(failures))
            if len(failures)==4:
                # Independent conservative work-order fallback; not a model output.
                open_orders=[w for w in self.rows('work_orders') if w['dma_id']==d and w['status']!='closed' and dt(w['opened_at'])<=self.clock]
                fallback=max((clip(1-w.get('sla_hours_remaining',120)/120) for w in open_orders),default=0)
                factors['manual_sla_fallback']=.20*fallback; priority=clip(sum(factors.values())); pattern='manual_review_fallback'
                i['work_orders']=open_orders
            if not t['available']: caveats.append('Temporal baseline unavailable or insufficient.')
            if demand: caveats.append('Demand rise and possible loss are distinct, potentially simultaneous causes.')
            evidence={'temporal':t,'hydraulic':h,'citizen':r,'impact':i}
            summary=f"{dma['name']}: {pattern.replace('_',' ')}. "
            if 'night_uplift_pct' in t: summary+=f"Night flow {t['night_uplift_pct']:+.2f}% against {t['baseline_days']}-day baseline; apparent loss {t['apparent_loss_kl_day']} kL/day. "
            summary+=f"Reports in 6h: {r['raw_count']} raw, {r['cluster_count']} clusters. Open work orders: {len(i['work_orders'])}. Suggested next step: {action.replace('_',' ')}; operator review required."
            bn=f"{dma['name']}: গত ৬ ঘণ্টায় {r['raw_count']}টি অভিযোগ, মিলযুক্ত অভিযোগ একত্র করার পর {r['cluster_count']}টি দল। "
            if 'night_uplift_pct' in t: bn+=f"রাতের পানিপ্রবাহ বেসলাইনের তুলনায় {t['night_uplift_pct']:+.2f}%। "
            if stale: bn+='সেন্সরের তথ্য পুরোনো বা অসম্পূর্ণ; নতুন তথ্য যাচাই করুন। '
            if conflict: bn+='অভিযোগের সঙ্গে পরিমাপের মিল নেই; আগে যাচাই প্রয়োজন। '
            bn+='মানব অপারেটরের যাচাই ছাড়া কোনো দল পাঠানো হবে না।'
            queue.append({'dma_id':d,'name':dma['name'],'zone_code':dma['zone_code'],'priority_score':round(100*priority,2),'confidence':round3(confidence),'review_required':True,'auto_dispatch':False,'degraded':stale or bool(failures),'missing_sources':missing,'failed_roles':failures,'mode':'fallback' if failures else ('degraded' if stale else 'normal'),'pattern':pattern,'next_step':action,'factors':{k:round(v*100,3) for k,v in factors.items()},'evidence':evidence,'caveats':caveats,'explanation':summary,'explanation_bn':bn,'alternatives':['verify source readings','review existing case','monitor if evidence normalizes'],'crew_recommendation':None})
        queue.sort(key=lambda x:(-x['priority_score'],x['dma_id']))
        for j,q in enumerate(queue,1): q['rank']=j
        # One immediate investigation per available on-shift crew; never dispatch, and never suggest excavation.
        crews=[c for c in self.rows('crews') if c['status']=='available' and dt(c['shift_start'])<=self.clock<dt(c['shift_end']) and c.get('max_jobs_per_shift',1)>0]
        allocated=set()
        for q in queue:
            action=q['next_step']; matches=[c for c in crews if c['crew_id'] not in allocated and c['crew_type']==action and action in ('acoustic_survey','pressure_survey','meter_audit')]
            if matches:
                c=sorted(matches,key=lambda c:(c.get('base_zone_code')!=q['zone_code'],c['crew_id']))[0]; allocated.add(c['crew_id']); q['crew_recommendation']={'crew_id':c['crew_id'],'crew_type':c['crew_type'],'assignee_role':c.get('assignee_role'),'approval_required':True,'reason':'highest ranked eligible investigation; one immediate job per crew'}
            elif action in ('acoustic_survey','pressure_survey','meter_audit'): q['crew_constraint']='No unallocated compatible on-shift available crew; human coordinator to review.'
        return {'policy_version':VERSION,'as_of':iso(self.clock),'global_ingest_status':self.global_ingest_status,'scenarios':self.applied.copy(),'queue':queue,'unmapped_reports':unresolved,'available_crew_ids':[c['crew_id'] for c in crews],'auto_dispatch':False}
