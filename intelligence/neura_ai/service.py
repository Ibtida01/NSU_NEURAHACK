"""Backend-ready synchronized in-memory adapter; persistent DB is still backend-owned."""
from __future__ import annotations
from copy import deepcopy
from threading import RLock
from .engine import Engine, dt

class RevisionConflict(RuntimeError): pass

class IntelligenceService:
    def __init__(self, data_dir=None, seed=2026):
        self._lock=RLock(); self._engine=Engine(data_dir,seed); self._data_dir=self._engine.root; self._seed=seed
        self._revision=0; self._disabled=(); self._snapshot=self._engine.rank(); self._stale=False; self._error=None; self._compact_cache=None

    def _expect(self, expected):
        if expected is not None and expected!=self._revision: raise RevisionConflict(f'expected revision {expected}; current {self._revision}')

    def _commit(self, operation, expected=None, *, disabled=None):
        with self._lock:
            self._expect(expected)
            if self._stale: raise RuntimeError('snapshot stale; restore dependency or reset before writing')
            candidate=deepcopy(self._engine); modes=self._disabled if disabled is None else disabled
            try:
                result=operation(candidate)
                snapshot=candidate.rank(modes)
            except Exception:
                # An invalid command leaves last valid state intact. Actual dependency outages should call mark_unavailable().
                raise
            self._engine=candidate; self._disabled=modes; self._snapshot=snapshot; self._revision+=1; self._stale=False; self._error=None
            return {'revision':self._revision,'result':deepcopy(result)}

    def ingest(self, entity, records, source='api', expected=None):
        if entity not in self._engine.data: raise ValueError('unknown entity')
        return self._commit(lambda e:e.ingest(entity,deepcopy(list(records)),source),expected)

    def replay(self, scenarios, expected=None):
        names=tuple(str(scenarios).upper().replace(',',''))
        if not names or any(s not in 'ABCDE' for s in names): raise ValueError('invalid scenario')
        return self._commit(lambda e:[e.replay(s) for s in names],expected)

    def update_work_order(self, update, actor, expected=None):
        return self._commit(lambda e:e.update_work_order(deepcopy(update),actor),expected)

    def set_disabled_roles(self, roles, expected=None):
        roles=tuple(sorted(set(roles)))
        if set(roles)-{'temporal','hydraulic','citizen','impact'}: raise ValueError('unknown role')
        return self._commit(lambda e:None,expected,disabled=roles)

    def set_clock(self, timestamp, expected=None):
        now=dt(timestamp)
        def op(e):
            if now<e.clock: raise ValueError('replay clock cannot go backwards; reset first')
            e.clock=now
        return self._commit(op,expected)

    def reset(self, expected=None):
        with self._lock:
            self._expect(expected); e=Engine(self._data_dir,self._seed); snap=e.rank(); self._engine=e;self._snapshot=snap;self._disabled=();self._revision+=1;self._stale=False;self._error=None
            return {'revision':self._revision}

    def recover(self, expected=None):
        with self._lock:
            self._expect(expected); snapshot=self._engine.rank(self._disabled);self._snapshot=snapshot;self._revision+=1;self._stale=False;self._error=None
            return {'revision':self._revision}

    def mark_unavailable(self, reason='dependency_unavailable'):
        with self._lock: self._stale=True;self._error=str(reason);self._revision+=1

    def _meta(self):
        return {'revision':self._revision,'stale_snapshot':self._stale,'read_only':self._stale,'as_of':self._snapshot['as_of'],'error':self._error}

    def rank(self, compact=True, expected=None):
        with self._lock:
            self._expect(expected)
            if not compact: out=deepcopy(self._snapshot)
            elif self._compact_cache is not None and self._compact_cache[0]==self._revision:
                out=deepcopy(self._compact_cache[1])
            else:
                out={k:deepcopy(v) for k,v in self._snapshot.items() if k not in ('queue','unmapped_reports')};out['unmapped_report_count']=len(self._snapshot['unmapped_reports']);out['queue']=[]
                for item in self._snapshot['queue']:
                    q={k:deepcopy(v) for k,v in item.items() if k not in ('evidence','evidence_refs')}; c=item['evidence']['citizen'];q['citizen_summary']={k:c.get(k) for k in ('raw_count','cluster_count','meaningful_clusters','channels')};out['queue'].append(q)
                self._compact_cache=(self._revision,deepcopy(out))
            if self._stale:
                for q in out['queue']: q['crew_recommendation']=None;q['review_required']=True;q['auto_dispatch']=False;q['caveats'].append('Cached snapshot is stale; no field action authorized.')
                out['available_crew_ids']=[]
            out.update(self._meta()); return out

    def dma_detail(self,dma_id,expected=None):
        with self._lock:
            self._expect(expected); source=next(x for x in self._snapshot['queue'] if x['dma_id']==dma_id)
            q={k:deepcopy(v) for k,v in source.items() if k!='evidence'}
            q['evidence']={k:deepcopy(v) for k,v in source['evidence'].items() if k!='citizen'}
            q['evidence']['citizen']={k:deepcopy(v) for k,v in source['evidence']['citizen'].items() if k!='clusters'}
            if self._stale: q['crew_recommendation']=None;q['review_required']=True;q['auto_dispatch']=False;q['caveats'].append('Cached snapshot is stale; no field action authorized.')
            return {'item':q,**self._meta()}

    def report_evidence(self,dma_id,offset=0,limit=100,expected=None):
        if type(offset)!=int or type(limit)!=int or offset<0 or not 1<=limit<=500: raise ValueError('invalid pagination')
        with self._lock:
            self._expect(expected);q=next(x for x in self._snapshot['queue'] if x['dma_id']==dma_id);clusters=q['evidence']['citizen'].get('clusters',[])
            # Paginate individual members, not clusters: one viral cluster can itself contain thousands of posts.
            rows=[];total=0
            for idx,c in enumerate(clusters):
                for member in c['members']:
                    if offset<=total<offset+limit:
                        raw=self._engine.data['citizen_reports'].get((member['report_id'],),{})
                        rows.append({'cluster_index':idx,'cluster_intent':c['intent'],**member,**{k:raw.get(k) for k in ('ts','channel','language','landmark')}})
                    total+=1
            return {'dma_id':dma_id,'offset':offset,'limit':limit,'total':total,'items':deepcopy(rows),**self._meta()}

    def unmapped_evidence(self,offset=0,limit=100,expected=None):
        if type(offset)!=int or type(limit)!=int or offset<0 or not 1<=limit<=500: raise ValueError('invalid pagination')
        with self._lock:
            self._expect(expected); rows=self._snapshot['unmapped_reports'];return {'offset':offset,'limit':limit,'total':len(rows),'items':deepcopy(rows[offset:offset+limit]),**self._meta()}

    def health(self):
        with self._lock:
            return {**self._meta(),'status':'degraded' if self._stale or self._disabled or self._snapshot['global_ingest_status']!='ok' or any(q['degraded'] for q in self._snapshot['queue']) else 'ready','ready':not self._stale,'disabled_roles':list(self._disabled),'global_ingest_status':self._snapshot['global_ingest_status'],'policy_version':self._snapshot['policy_version']}

    def audit(self):
        with self._lock:return deepcopy(self._engine.audit)
