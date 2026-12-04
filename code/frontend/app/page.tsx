"use client";
// Command Center, Grafana layout: Overview stats · Queue table + geomap · Selected case charts and actions.
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RANGES, useApp } from "@/components/app-state";
import { AssignPanel } from "@/components/assign-panel";
import { FactorBar } from "@/components/bits";
import { CaseActions } from "@/components/case-actions";
import type { Geo } from "@/components/dma-map";
import { FalsePositiveForm } from "@/components/false-positive";
import { Bars, Panel, Row, Stat, TimeSeries } from "@/components/panel";
import { api, type DmaDetail, type QueueItem } from "@/lib/api";
import { bdt, caveatList, confidenceBand, feedDegraded, fmtTimes, G, itemTone, label, patternText, prioColor } from "@/lib/ui";
import { cn } from "@/lib/utils";

const DmaMap = dynamic(() => import("@/components/dma-map"), { ssr: false, loading: () => <div className="h-[420px] animate-pulse bg-secondary" /> });

const t = (iso: string) => new Date(iso).getTime();

export default function CommandCenter() {
  const { snapshot, dmas, crews, cases, role, filters, selected, setSelected, history } = useApp();
  const [geo, setGeo] = useState<Geo | null>(null);
  useEffect(() => { api<Geo>("/geo").then(setGeo, () => {}); }, [snapshot?.revision]);

  if (!snapshot) return <div className="mt-4 h-[110px] animate-pulse bg-panel" aria-busy="true" />;

  const items = snapshot.items.filter((i) =>
    (filters.ward === "All" || dmas[i.dma_id]?.zone_code === filters.ward) &&
    (filters.status === "All" || (filters.status === "Review required" ? i.review_required : filters.status === "Stale feed" ? (i.degraded || feedDegraded(i.feed)) : !i.review_required && !feedDegraded(i.feed))) &&
    (filters.confidence === "All" || confidenceBand(i.confidence) === filters.confidence));
  const current = snapshot.items.find((i) => i.dma_id === selected) ?? items[0];
  const free = crews.filter((c) => c.status === "available" && c.active_jobs === 0 && Date.parse(c.shift_start)<=Date.parse(snapshot.as_of) && Date.parse(snapshot.as_of)<Date.parse(c.shift_end)).length;
  const last = history.at(-1);
  const spark = (k: keyof NonNullable<typeof last>) => history.map((h) => h[k]);
  const myJobs = cases.filter((c) => c.assigned_crew === "CREW-N1" && (c.status === "assigned" || c.status === "in_progress"));

  return (
    <>
      <Row title="Overview">
        <Stat span={5} title="Open cases" value={last?.open ?? "—"} spark={spark("open")} />
        <Stat span={5} title="Review required" value={last?.review ?? 0} color={last?.review ? "red" : "neutral"} spark={spark("review")} />
        <Stat span={5} title="Stale/offline feeds" value={last?.stale ?? 0} color={last?.stale ? "orange" : "neutral"} spark={spark("stale")} />
        <Stat span={4} title="Crews free" value={`${free}/${crews.length}`} color={free ? "green" : "red"} spark={spark("free")} />
        <Stat span={5} title="Apparent loss (observed)" value={Math.round(last?.nrw ?? 0).toLocaleString()} unit="kL/day" spark={spark("nrw")} />
      </Row>

      {role === "crew" && (
        <Row title="My jobs · Night Acoustic Crew 1">
          <Panel title={`Assigned to CREW-N1 (${myJobs.length})`}>
            {myJobs.length === 0 ? <p className="py-4 text-center text-sm text-muted-foreground">No jobs</p> : myJobs.map((c) => (
              <div key={c.case_id} className="flex flex-wrap items-center justify-between gap-3 border-t py-2 first:border-t-0">
                <span><span className="font-mono">{c.case_id}</span> · {c.dma_id} · {dmas[c.dma_id]?.name} · {c.next_step ?? "—"}</span>
                <CaseActions c={c} />
              </div>
            ))}
          </Panel>
        </Row>
      )}

      <Row title="Queue">
        <Panel title={`Investigation queue · ${snapshot.ranker_mode === "fusion" ? "fused priority" : "fallback ranker"} · ${bdt(snapshot.ranked_at)} BST`} span={15} bodyClass="px-0 overflow-x-auto">
          <QueueTable items={items} names={Object.fromEntries(Object.values(dmas).map((d) => [d.dma_id, `${d.name} · ${d.zone_code}`]))}
            owners={Object.fromEntries(cases.filter((c) => c.status !== "closed").map((c) => [c.dma_id, c.assigned_crew ?? c.owner ?? "—"]))}
            selected={current?.dma_id} onSelect={setSelected} />
        </Panel>
        <Panel title="DMA map · priority" span={9} bodyClass="px-0 pb-0">
          {geo ? <DmaMap dmas={Object.values(dmas)} items={items} geo={geo} selected={current?.dma_id} onSelect={setSelected} height={Math.max(300, 34 + items.length * 33)} /> : <div className="h-[420px] animate-pulse bg-secondary" />}
        </Panel>
      </Row>

      {current && <SelectedCase key={current.dma_id} item={current} name={dmas[current.dma_id]?.name ?? ""} />}
    </>
  );
}

function QueueTable({ items, names, owners, selected, onSelect }:
  { items: QueueItem[]; names: Record<string, string>; owners: Record<string, string>; selected?: string; onSelect: (id: string) => void }) {
  const [showNormal, setShowNormal] = useState(false);
  if (!items.length) return <p className="py-10 text-center text-sm text-muted-foreground">No items match the filters</p>;
  // Rows = open cases + anything the model flags. DMAs with no signal and no case collapse into one row.
  const normal = items.filter((i) => i.decision === "no_action" && !owners[i.dma_id] && !i.review_required);
  const shown = showNormal ? items : items.filter((i) => !normal.includes(i));
  const th = "px-2 py-1.5 text-left text-xs font-medium text-g-blue";
  return (
    <table className="w-full min-w-[760px] whitespace-nowrap text-[13px]">
      <thead className="border-b"><tr>
        <th className={th}>#</th><th className={th}>DMA</th><th className={th}>Ward</th><th className={th}>Suspected pattern</th>
        <th className={cn(th, "w-28")}>Factors</th><th className={cn(th, "text-right")}>Priority</th><th className={th}>Confidence</th><th className={th}>Status</th><th className={th}>Owner</th>
      </tr></thead>
      <tbody>
        {shown.map((i) => {
          const stale = feedDegraded(i.feed);
          return (
            <tr key={i.dma_id} onClick={() => onSelect(i.dma_id)} aria-selected={i.dma_id === selected}
              className={cn("cursor-pointer border-b border-border/60 hover:bg-white/5", i.review_required ? "bg-g-red/12" : stale && "bg-g-orange/12",
                i.dma_id === selected && "outline outline-1 -outline-offset-1 outline-g-blue")}>
              <td className="px-2 py-[7px] font-mono">{i.rank}</td>
              <td className="px-2 font-mono"><Link href={`/dma/${i.dma_id}`} onClick={(e) => e.stopPropagation()} className="text-g-blue hover:underline">{i.dma_id}</Link></td>
              <td className="max-w-40 truncate px-2">{names[i.dma_id] ?? "—"}</td>
              <td className="max-w-56 truncate px-2" title={patternText(i, !!owners[i.dma_id])}>{patternText(i, !!owners[i.dma_id])}</td>
              <td className="px-2"><FactorBar factors={i.factors} gaps={i.role_gaps} /></td>
              <td className="px-2 text-right font-mono" style={{ color: prioColor(i.priority_score) }}>{Math.round(i.priority_score)}</td>
              <td className="px-2"><span className="flex items-center gap-2 font-mono"><span className="block h-1.5 w-12 bg-muted"><span className="block h-full bg-foreground/40" style={{ width: `${i.confidence * 100}%` }} /></span>{i.confidence.toFixed(2)}</span></td>
              <td className="px-2 whitespace-nowrap">{i.review_required ? <span className="text-g-red">Review</span> : stale ? <span className="text-g-orange">{label(i.feed!.feed_status)}</span> : "OK"}{i.rank_frozen_at ? " · frozen" : ""}</td>
              <td className="px-2 font-mono text-xs text-muted-foreground">{owners[i.dma_id] ?? "—"}</td>
            </tr>
          );
        })}
        {normal.length > 0 && (
          <tr className="cursor-pointer text-muted-foreground hover:bg-white/5" onClick={() => setShowNormal(!showNormal)} aria-expanded={showNormal}>
            <td className="px-2 py-[7px]" colSpan={9}>{showNormal ? "▾ Hide" : "▸"} {normal.length} DMAs normal</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

function SelectedCase({ item, name }: { item: QueueItem; name: string }) {
  const { snapshot, range, role, cases } = useApp();
  const [d, setD] = useState<DmaDetail | null>(null);
  useEffect(() => { api<DmaDetail>(`/dma/${item.dma_id}`).then(setD, () => {}); }, [item.dma_id, snapshot?.ranked_at]);
  const asOf = t(snapshot!.as_of);
  const dom: [number, number] = [asOf - RANGES[range], asOf];
  const tone = itemTone(item);
  const c = cases.find((x) => x.dma_id === item.dma_id && x.status !== "closed");

  const metrics = d?.metrics ?? [];
  const nf = (gen: boolean) => metrics.filter((m) => m.is_generated === gen && t(m.ts) >= dom[0]).map((m) => ({ t: t(m.ts), v: m.night_flow_kl_h }));
  const base = d?.night_flow_baseline;
  const feed = d?.feeds[0];
  const pe = (d?.pressure_events ?? []).flatMap((e) => [{ t: t(e.ts_start), v: e.pressure_kpa }, { t: t(e.ts_end ?? e.ts_start), v: e.pressure_kpa }, { t: t(e.ts_end ?? e.ts_start) + 1, v: null }]);
  const reports = d?.reports ?? [];
  const end = reports.length ? (Math.floor(Math.max(...reports.map((r) => t(r.ts))) / 3600e3) + 1) * 3600e3 : asOf;  // 24 h ending at the latest report
  const hours = Array.from({ length: 24 }, (_, k) => end - (24 - k) * 3600e3);
  const inHour = (h: number, unique: boolean) => reports.filter((r) => t(r.ts) >= h && t(r.ts) < h + 3600e3 && (!unique || (!r.duplicate_of && !r.duplicate_reason))).length;

  return (
    <Row title={`Selected case · ${item.dma_id} ${name}`}>
      <Panel title="Night flow vs baseline [kL/h]" span={8}>
        <TimeSeries height={190} xDomain={dom} unit=""
          series={[{ name: "Night flow", color: G.blue, points: nf(false) }, { name: "Generated history", color: G.blue, dash: true, points: nf(true) }]}

          thresholds={base ? [{ v: base.median, color: G.red, name: "Baseline median" }] : []} />
      </Panel>
      <Panel title="Pressure events [kPa]" span={8}>
        <TimeSeries height={190} xDomain={dom} series={[{ name: "Event pressure", color: G.green, points: pe }]}
          gaps={feedDegraded(feed) ? [{ from: t(feed!.last_live_at), to: asOf, name: `Feed ${feed!.feed_status}` }] : []} />
      </Panel>
      <Panel title="Citizen reports per hour · current page" span={8}>
        <Bars height={190} categories={hours.map((h) => new Date(h).toLocaleString("en-GB", { timeZone: "Asia/Dhaka", hour: "2-digit", hour12: false }))}
          series={[{ name: "Raw", color: G.yellow, values: hours.map((h) => inHour(h, false)) }, { name: "Representatives", color: G.blue, values: hours.map((h) => inHour(h, true)) }]} />
      </Panel>

      <Panel title="Case summary" span={14}>
        <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2 text-sm">
          <dt className="text-muted-foreground">Pattern</dt><dd>{patternText(item, !!c)} · <span className="font-mono">{item.confidence.toFixed(2)}</span> {confidenceBand(item.confidence)}</dd>
          <dt className="text-muted-foreground">Evidence</dt>
          <dd><ul className="grid gap-1">{(item.evidence ?? []).slice(0, 4).map((e, k) => <li key={k}><span className={e.direction === "-" ? "text-g-green" : "text-g-red"}>{e.direction === "-" ? "▼" : "▲"}</span> {fmtTimes(e.text)}</li>)}</ul></dd>
          <dt className="text-muted-foreground">Impact</dt>
          <dd>{item.impact?.apparent_loss_kl_day != null ? <span className="font-mono">{item.impact.apparent_loss_kl_day} kL/day apparent loss</span> : "—"}
            {item.impact?.critical_sites?.map((s) => ` · ${s.name}`)}</dd>
          <dt className="text-muted-foreground">Next step</dt><dd>{item.next_step ?? "—"}</dd>
          {!!item.caveats?.length && <><dt className="text-muted-foreground">Caveat</dt><dd className="text-g-orange"><ul className="grid gap-0.5">{caveatList(item.caveats).map((x) => <li key={x}>• {x}</li>)}</ul></dd></>}
          <dt className="text-muted-foreground">বাংলা</dt><dd lang="bn" className="leading-relaxed">{item.alert_bn ?? "—"}</dd>
        </dl>
      </Panel>
      <Panel title={`Actions${item.review_required ? " · review required" : ""}`} span={10} tone={tone} right={<Link href={`/dma/${item.dma_id}`} className="text-xs text-link hover:underline">Why this rank →</Link>}>
        <div className="grid gap-4">
          {role === "coordinator" && (!c || c.status === "open" || c.status === "escalated") && <AssignPanel item={item} />}
          {c && role !== "analyst" && c.status !== "open" && <div><div className="mb-1 text-xs text-muted-foreground">Case <span className="font-mono">{c.case_id}</span> · {label(c.status)}</div><CaseActions c={c} /></div>}
          {role === "analyst" && <FalsePositiveForm dmaId={item.dma_id} pattern={item.patterns?.join("+")} />}
        </div>
      </Panel>
    </Row>
  );
}
