"""Additive operator-facing decision metadata; no independent ranking or probability."""
from copy import deepcopy
STEPS = {'verification':'age tathyo o obhijog jachai korun','acoustic_survey':'acoustic survey diye pipe e leak ache kina jachai korun','pressure_survey':'panir chap porimap korun','meter_audit':'meter reading o billing jachai korun','case_review':'khola case porjalochona korun','monitor':'porjobekkhon chalie jan'}

def enrich(item, recent_repairs=()):
    t=item['evidence']['temporal']; h=item['evidence']['hydraulic']; c=item['evidence']['citizen']; i=item['evidence']['impact']
    pattern=item['pattern']; action=item['next_step']; d=item['dma_id']
    trace=[{'rule':'weighted_roles','reason':'Temporal, hydraulic, citizen and impact scores fused; see factors.'}]
    for key, flag, text in [('billing_artifact',t.get('billing_artifact'),'Billing signature requires meter audit, not a leak diagnosis.'),('report_conflict',item['quality']['report_conflict'],'Reports and measurements disagree.'),('night_flow_only',item['quality']['night_flow_only'],'Night use and leakage are not distinguishable without corroboration.'),('anchor_drift',t.get('anchor_drift_warning'),'Persistent shift relative to synthetic reference needs review.'),('missing_sources',item['missing_sources'],'Source coverage incomplete.'),('degraded',item['degraded'],'Degraded evidence; field recommendation inhibited.'),('role_failure',item['failed_roles'],'Unavailable intelligence role; manual review required.')]:
        if flag: trace.append({'rule':key,'reason':text})
    trace.append({'rule':'human_review','reason':'All assignments require explicit operator approval.'})
    refs=[]
    if t.get('observation_ts'):
        refs.append({'role':'temporal','entity':'dma_metrics','id':d+'@'+t['observation_ts'],'fields':['night_flow_kl_h','inflow_kl','metered_consumption_kl','data_quality_flags'],'observed_at':t['observation_ts']})
    for ev in h.get('events',[]):
        if ev.get('event_id'): refs.append({'role':'hydraulic','entity':'pressure_events','id':ev['event_id'],'fields':['pressure_kpa','severity','feed_status'],'observed_at':ev.get('observed_at')})
    for wo in i.get('work_orders',[]):
        if wo.get('wo_id'): refs.append({'role':'impact','entity':'work_orders','id':wo['wo_id'],'fields':['status','sla_hours_remaining','opened_at']})
    for site in i.get('critical_sites',[]):
        if site.get('site_id'): refs.append({'role':'impact','entity':'critical_sites','id':site['site_id'],'fields':['site_type','dma_id']})
    # Report IDs remain in paginated cluster evidence, not duplicated here.
    hypotheses=[]
    if t.get('billing_artifact'): hypotheses.append({'hypothesis':'billing_or_metering_artifact','assessment':'supported','basis':'billing flag or consumption/inflow mismatch'})
    if t.get('score',0)>=.25: hypotheses.append({'hypothesis':'physical_loss','assessment':'unverified' if item['missing_sources'] or item['degraded'] or item['quality']['night_flow_only'] or t.get('anchor_drift_warning') else 'suspected','basis':'temporal investigation signal; not confirmed'})
    if t.get('demand_surge') or item['quality']['night_flow_only']: hypotheses.append({'hypothesis':'legitimate_demand_change','assessment':'possible','basis':'night flow or parallel consumption/inflow growth'})
    if item['quality']['report_conflict']: hypotheses.append({'hypothesis':'local_service_problem_or_correlated_reports','assessment':'possible','basis':'reports not corroborated by current measurements'})
    if item['degraded'] or item['missing_sources']: hypotheses.append({'hypothesis':'measurement_or_feed_problem','assessment':'possible','basis':'source freshness or coverage caveat'})
    if h.get('score',0)>=.25: hypotheses.append({'hypothesis':'hydraulic_stress','assessment':'supported_signal','basis':'pressure evidence, not proof of cause'})
    if not hypotheses: hypotheses.append({'hypothesis':'no_strong_current_signal','assessment':'monitor','basis':'available sources do not establish a strong anomaly'})
    text=f"{item['name']}: {c.get('raw_count',0)} ti report, {c.get('cluster_count',0)} ti cluster. "
    if t.get('night_uplift_pct') is not None: text+=f"Night flow baseline er tulonay {t['night_uplift_pct']:+.2f}%. "
    if item['degraded'] or item['missing_sources']: text+='Tathyo purono ba opurno; age jachai korun. '
    if item['quality']['report_conflict']: text+='Report er sathe meter er tathyo milche na. '
    text+=STEPS.get(action,'operator review korun')+'. Operator er onumoti chara crew pathano hobe na.'
    item['recent_repairs']=deepcopy(list(recent_repairs))
    if recent_repairs:
        trace.append({'rule':'recent_repair_record','reason':'Recent human-recorded leak repair; assess post-repair observations separately. A repair does not rule out recurrence.'})
        for w in recent_repairs:
            refs.append({'role':'impact','entity':'work_orders','id':w['wo_id'],'fields':['status','closed_at','resolution_code','assignee_role'],'observed_at':w['closed_at']})
        item['explanation']+=' Recent leak repair recorded; assess current measurements separately. '
        item['explanation_bn']+='সাম্প্রতিক মেরামতের তথ্য নথিভুক্ত আছে; বর্তমান পরিমাপ আলাদাভাবে যাচাই করুন। '
        text+=' Recent repair record ache; notun porimap alada kore jachai korun.'
    item.update(policy_trace=trace,evidence_refs=refs,hypotheses=hypotheses,explanation_banglish=text)
    return item
