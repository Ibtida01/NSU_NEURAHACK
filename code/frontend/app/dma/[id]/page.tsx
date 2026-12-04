"use client";
import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useApp } from "@/components/app-state";
import { AssignPanel } from "@/components/assign-panel";
import { CaseActions } from "@/components/case-actions";
import { Empty, SectionLabel, ToneCard } from "@/components/bits";
import { API, api, type AuditRow, type Case, type DmaDetail, type Metric, type RoleSignal } from "@/lib/api";
import { bdt, confidenceBand, feedDegraded, itemTone, label, ROLE_LABEL, TONE, type Tone } from "@/lib/ui";
import { cn } from "@/lib/utils";

export default function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { role, snapshot, cases } = useApp();
  const [data, setData] = useState<DmaDetail | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  const c: Case | undefined = cases.find((x) => x.dma_id === id && x.status !== "closed") ?? data?.cases[0];

  const load = useCallback(async () => {
    try {
      setData(await api<DmaDetail>(`/dma/${id}`));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);
  useEffect(() => { load(); }, [load, snapshot?.ranked_at]);
  useEffect(() => {
    if (c) api<{ audit: AuditRow[] }>(`/cases/${c.case_id}`).then((r) => setAudit(r.audit)).catch(() => {});
  }, [c?.case_id, c?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !data) return <Empty>{error}</Empty>;
  if (!data) return <div className="h-96 animate-pulse rounded-xl bg-card" aria-busy="true" />;

  const item = data.queue_item;
  const tone: Tone = item ? itemTone(item) : "neutral";
  const feed = data.feeds[0];

  return (
    <div className="grid gap-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/" className="text-sm text-blue-300 underline underline-offset-4">← Queue</Link>
          <h1 className="mt-2 text-3xl font-semibold">{data.dma.dma_id} · {data.dma.name}</h1>
          <p className="text-muted-foreground">
            {c ? `Case ${c.case_id}` : "No case yet"}{item ? ` · Rank ${item.rank} · ${item.patterns?.map(label).join(" + ")}` : " · not in queue"}
          </p>
        </div>
        {c && role !== "analyst" && <CaseActions c={c} />}
        {role === "analyst" && <FalsePositiveForm dmaId={id} pattern={item?.patterns?.join("+")} />}
      </div>

      {item && (
        <ToneCard tone={tone === "neutral" ? "green" : tone} className="py-4">
          {item.decision_label && <div className="mb-1 text-lg font-semibold">{item.decision_label}</div>}
          <b className={TONE[tone === "neutral" ? "green" : tone].text}>Confidence: {confidenceBand(item.confidence)} ({item.confidence.toFixed(2)}
            {item.confidence_capped_from != null && `, capped from ${item.confidence_capped_from.toFixed(2)}`}).</b>{" "}
          {item.review_required && `Review required: ${(item.review_reasons ?? []).map(label).join(", ") || "see caveats"}. `}
          {feedDegraded(feed) && `Pressure feed ${feed.feed_status} (last live ${bdt(feed.last_live_at)} BST). `}
          {item.rank_frozen_at && `Rank frozen at ${bdt(item.rank_frozen_at)}. `}
          {item.caveats?.join(" ")}
          {!!item.human_decisions?.length && <p className="mt-2 text-sm text-muted-foreground">Human decides: {item.human_decisions.join(" · ")}</p>}
        </ToneCard>
      )}

      <section>
        <SectionLabel>Workflow</SectionLabel>
        <Workflow c={c} audit={audit} />
        <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[
            ["Sent to", c?.assigned_crew ?? "Not assigned"],
            ["Owner", c?.owner ?? "—"],
            ["Next step", c?.next_step ?? item?.next_step ?? "—"],
            ["Status", c ? label(c.status) : "No case"],
            ["SLA", c?.sla_hours_remaining != null ? `${c.sla_hours_remaining} h remaining` : "—"],
          ].map(([k, v]) => (
            <div key={k} className="rounded-xl border bg-card px-4 py-3">
              <dt className="text-xs uppercase tracking-wider text-muted-foreground">{k}</dt>
              <dd className="mt-1 font-medium">{v}</dd>
            </div>
          ))}
        </dl>
        {role === "coordinator" && item && (!c || c.status === "open" || c.status === "escalated") && (
          <ToneCard className="mt-4 max-w-xl"><SectionLabel>Assign verifier</SectionLabel><AssignPanel item={item} /></ToneCard>
        )}
      </section>

      {data.latest_reading && (
        <section>
          <SectionLabel>Latest reading</SectionLabel>
          <ToneCard tone={data.latest_reading.data_quality_flags.some((f) => f !== "ok") ? "yellow" : "neutral"} className="flex flex-wrap gap-x-8 gap-y-2 py-4 text-sm">
            <span>Observed <b>{bdt(data.latest_reading.observed_at, true)}</b> BST</span>
            <span>Inflow <b>{data.latest_reading.inflow_kl ?? "—"}</b> kL/day</span>
            <span>Metered <b>{data.latest_reading.metered_consumption_kl}</b> kL/day</span>
            <span>Night flow <b>{data.latest_reading.night_flow_kl_h}</b> kL/h</span>
            <span>Flags <b>{data.latest_reading.data_quality_flags.join(", ")}</b>
              {data.latest_reading.flags_applied_at && ` (applied ${bdt(data.latest_reading.flags_applied_at, true)}; values kept from observation time)`}</span>
          </ToneCard>
        </section>
      )}

      <section>
        <SectionLabel>Evidence by intelligence role</SectionLabel>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {Object.entries(data.signals).map(([r, info]) => (
            <RoleCard key={r} role={r} info={info} data={data} />
          ))}
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
        {item && (
          <ToneCard>
            <SectionLabel>Fusion · how the roles were combined</SectionLabel>
            <FusionTable data={data} />
            {item.rule_fired && (
              <div className="mt-5 rounded-lg border border-blue-500/50 bg-blue-950/40 p-4 text-sm">
                <b>Rule fired:</b> {item.rule_fired}
              </div>
            )}
            {!!item.alternatives?.length && (
              <>
                <SectionLabel className="mt-6">Alternatives considered</SectionLabel>
                <ul className="grid gap-1 text-sm">
                  {item.alternatives.map((a) => <li key={a.explanation}>{a.explanation}: {a.status}, {a.reason}</li>)}
                </ul>
              </>
            )}
            <p className="mt-5 text-sm text-muted-foreground">Humans decide whether to excavate, which crew to send and when to close. The system only suggests.</p>
          </ToneCard>
        )}
        {item && <AlertCard bn={item.alert_bn} en={item.alert_en} banglish={item.alert_banglish} />}
      </div>

      <ToneCard>
        <div className="mb-3 flex items-center justify-between">
          <SectionLabel className="mb-0">Audit history</SectionLabel>
          <a href={`${API}/audit/export?fmt=csv`} className="rounded-lg border px-4 py-2 text-sm hover:bg-secondary">Export CSV</a>
        </div>
        {audit.length === 0 ? <Empty>No case activity yet.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wider text-muted-foreground">
                <tr><th className="py-2 pr-4">Time</th><th className="pr-4">Actor</th><th className="pr-4">Action</th><th>Note</th></tr>
              </thead>
              <tbody>
                {audit.map((a) => (
                  <tr key={a.id} className="border-t">
                    <td className="py-2.5 pr-4 font-mono">{bdt(a.ts, true)}</td>
                    <td className="pr-4">{a.actor}</td>
                    <td className="pr-4">{label(a.action)}{a.from_status !== a.to_status ? ` · ${a.from_status ?? "—"} → ${a.to_status}` : ""}</td>
                    <td className="text-muted-foreground">{Object.entries(a.details).filter(([, v]) => v != null && v !== "").map(([k, v]) => `${k}: ${v}`).join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ToneCard>
    </div>
  );
}

const STEPS = [
  { key: "open", label: "Detected" },
  { key: "assigned", label: "Assigned" },
  { key: "in_progress", label: "Acknowledged · in field" },
  { key: "done", label: "Resolved or escalated" },
];

function Workflow({ c, audit }: { c?: Case; audit: AuditRow[] }) {
  const order = ["open", "assigned", "in_progress", "done"];
  const pos = !c ? -1 : order.indexOf(c.status === "closed" || c.status === "escalated" ? "done" : c.status);
  const when = (to: string) => audit.findLast((a) => (to === "done" ? a.to_status === "closed" || a.to_status === "escalated" : a.to_status === to));
  return (
    <ol className="grid gap-3 sm:grid-cols-4">
      {STEPS.map((s, i) => {
        const hit = when(s.key);
        return (
          <li key={s.key} className={cn("rounded-xl border px-4 py-3",
            i === pos ? "border-blue-500/60 bg-blue-950/40" : i < pos ? "bg-card" : "text-muted-foreground")}>
            <div className="font-medium">{i < pos ? "✓ " : ""}{s.key === "done" && c?.status === "escalated" ? "Escalated" : s.key === "done" && c?.status === "closed" ? "Resolved" : s.label}</div>
            {hit && i <= pos && <div className="text-sm text-muted-foreground">{bdt(hit.ts)} · {hit.actor}</div>}
          </li>
        );
      })}
    </ol>
  );
}

function RoleCard({ role, info, data }: { role: string; info: RoleSignal; data: DmaDetail }) {
  const down = info.status === "down";
  const stale = role === "hydraulic" && feedDegraded(data.feeds[0]);
  const degraded = stale || info.role_status === "degraded";
  const tone: Tone = down ? "red" : degraded ? "yellow" : "neutral";
  const t = TONE[tone];
  const pattern = info.patterns[0];
  return (
    <ToneCard tone={tone}>
      <div className={cn("text-xs font-medium uppercase tracking-wider", tone === "neutral" ? "text-muted-foreground" : t.text)}>
        {ROLE_LABEL[role] ?? role} · {role}
      </div>
      <div className={cn("mt-2 text-lg font-semibold", t.text)}>
        {down ? "Role down" : stale ? `${label(data.feeds[0].feed_status)} · last live ${bdt(data.feeds[0].last_live_at)}`
          : pattern ? label(pattern) : "No signal"}
      </div>
      {!down && info.evidence.slice(0, 2).map((e) => (
        <p key={e.code + e.text} className="mt-1 text-sm" title={e.fields.join("\n")}>{e.text}</p>
      ))}
      {role === "temporal" && <Sparkline metrics={data.metrics} />}
      {role === "reports" && (
        <ul className="mt-3 grid gap-2">
          {data.reports.slice(-3).map((r) => (
            <li key={r.report_id} className={cn("rounded-lg bg-black/25 px-3 py-2 text-sm", r.duplicate_of && "text-muted-foreground")}>
              “{r.text}” <span className="text-xs text-muted-foreground">· {r.channel}{r.duplicate_of ? ` · dup of ${r.duplicate_of}` : ""}</span>
            </li>
          ))}
          {data.reports.length === 0 && <li className="text-sm text-muted-foreground">No reports linked to this DMA.</li>}
        </ul>
      )}
      {role === "impact" && (
        <ul className="mt-3 grid gap-1 text-sm">
          {data.queue_item?.impact?.nrw_kl_day_high != null && <li>NRW band {data.queue_item.impact.nrw_kl_day_low}–{data.queue_item.impact.nrw_kl_day_high} kL/day</li>}
          {data.critical_sites.map((x) => <li key={x.site_id}>{label(x.site_type)}: {x.name}</li>)}
          <li>Population ~{data.dma.population_est?.toLocaleString()}</li>
        </ul>
      )}
      {!!info.caveats?.length && <p className={cn("mt-3 text-sm", t.sub)}>{info.caveats.join(" · ")}</p>}
      <p className={cn("mt-3 text-sm", tone === "neutral" ? "text-muted-foreground" : t.sub)}>
        {down ? info.reason ?? `Role ${info.role_status ?? "down"}`
          : info.score != null && info.confidence != null
            ? `Score ${info.score.toFixed(2)} · ${confidenceBand(info.confidence)} conf [${info.confidence.toFixed(2)}]${info.role_status === "degraded" ? " · degraded inputs" : ""}` : ""}
      </p>
    </ToneCard>
  );
}

/** Night flow per day. Generated history is dashed; original data solid. */
function Sparkline({ metrics }: { metrics: Metric[] }) {
  const rows = metrics.filter((m) => m.night_flow_kl_h != null);
  if (rows.length < 2) return <p className="mt-3 text-xs text-muted-foreground">Not enough history to chart.</p>;
  const ys = rows.map((m) => m.night_flow_kl_h);
  const min = Math.min(...ys), max = Math.max(...ys), w = 260, h = 70;
  const pt = (m: Metric, i: number) => `${(i / (rows.length - 1)) * w},${h - ((m.night_flow_kl_h - min) / (max - min || 1)) * (h - 8) - 4}`;
  const gen = rows.map((m, i) => (m.is_generated ? pt(m, i) : null)).filter(Boolean).join(" ");
  const real = rows.map((m, i) => ({ m, i })).filter(({ m }) => !m.is_generated).map(({ m, i }) => pt(m, i)).join(" ");
  return (
    <figure className="mt-3">
      <svg viewBox={`0 0 ${w} ${h}`} className="h-[70px] w-full" role="img" aria-label={`Night flow ${min} to ${max} kL/h over ${rows.length} days`}>
        {gen && <polyline points={gen} fill="none" stroke="#60a5fa" strokeWidth="2" strokeDasharray="4 4" opacity="0.6" />}
        <polyline points={real} fill="none" stroke="#60a5fa" strokeWidth="2.5" />
      </svg>
      <figcaption className="text-xs text-muted-foreground">Night flow kL/h · dashed = generated history · {rows.length} days</figcaption>
    </figure>
  );
}

function FusionTable({ data }: { data: DmaDetail }) {
  const item = data.queue_item!;
  const total = item.factors.reduce((s, f) => s + Math.max(f.points, 0), 0) || 1;
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-xs uppercase tracking-wider text-muted-foreground">
        <tr><th className="py-2">Role</th><th>Signal</th><th>Data</th><th className="text-right">Weight</th></tr>
      </thead>
      <tbody>
        {Object.entries(data.signals).map(([r, info]) => {
          const pts = item.factors.filter((f) => f.role === r).reduce((a, f) => a + f.points, 0);
          const down = info.status === "down";
          const stale = r === "hydraulic" && feedDegraded(data.feeds[0]);
          return (
            <tr key={r} className={cn("border-t", down ? "text-red-300" : (stale || info.role_status === "degraded") && "text-amber-300")}>
              <td className="py-2.5">{ROLE_LABEL[r] ?? r}</td>
              <td>{down ? "Unknown" : info.score != null ? `${info.patterns[0] ? label(info.patterns[0]) : "No signal"} · ${info.score.toFixed(2)}` : "—"}</td>
              <td>{down ? "role down → excluded" : stale ? `${data.feeds[0].feed_status}` : item.agreement?.[r] ?? "live"}</td>
              <td className="text-right font-mono">[{(pts / total).toFixed(2)}]</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const FP_CAUSES = ["billing_batch", "demand_surge", "viral_repetition", "sensor_fault", "ambiguous_location", "other"];

function FalsePositiveForm({ dmaId, pattern }: { dmaId: string; pattern?: string }) {
  const { actor } = useApp();
  const [open, setOpen] = useState(false);
  const [cause, setCause] = useState("");
  const [notes, setNotes] = useState("");
  if (!open) return <button onClick={() => setOpen(true)} className="rounded-lg border px-4 py-2 text-sm hover:bg-secondary">Mark false positive…</button>;
  return (
    <form className="flex w-full max-w-md flex-col gap-2 rounded-xl border bg-card p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api("/false-positives", { json: { dma_id: dmaId, cause, notes, actor, pattern } });
          toast.success("False positive logged");
          setOpen(false); setCause(""); setNotes("");
        } catch (err) {
          toast.error((err as Error).message);
        }
      }}>
      <select required value={cause} onChange={(e) => setCause(e.target.value)} className="rounded-lg border bg-secondary px-2 py-2 text-sm">
        <option value="">Actual cause…</option>
        {FP_CAUSES.map((c) => <option key={c} value={c}>{label(c)}</option>)}
      </select>
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} rows={2} placeholder="Notes"
        className="rounded-lg border bg-secondary px-3 py-2 text-sm" />
      <div className="flex justify-end gap-2">
        <button type="button" onClick={() => setOpen(false)} className="rounded-lg border px-4 py-2 text-sm">Cancel</button>
        <button type="submit" className="rounded-lg bg-foreground px-4 py-2 text-sm font-semibold text-background">Log false positive</button>
      </div>
    </form>
  );
}

const ALERT_TABS = { bn: "Alert · বাংলা", en: "Alert · English", banglish: "Banglish" } as const;

function AlertCard({ bn, en, banglish }: { bn?: string; en?: string; banglish?: string }) {
  const [lang, setLang] = useState<keyof typeof ALERT_TABS>("bn");
  const text = { bn, en, banglish }[lang];
  return (
    <ToneCard>
      <div className="mb-3 flex items-center justify-between">
        <div className="flex gap-1">
          {(Object.keys(ALERT_TABS) as (keyof typeof ALERT_TABS)[]).filter((l) => l !== "banglish" || banglish).map((l) => (
            <button key={l} onClick={() => setLang(l)}
              className={cn("rounded-md px-3 py-1 text-xs uppercase tracking-wider", lang === l ? "bg-secondary" : "text-muted-foreground")}>
              {ALERT_TABS[l]}
            </button>
          ))}
        </div>
        <span className="text-xs text-muted-foreground">cites evidence fields</span>
      </div>
      <p lang={lang === "bn" ? "bn" : "en"} className="leading-relaxed">{text || "No alert text supplied by the model."}</p>
      {text && (
        <button className="mt-4 rounded-lg border px-4 py-2 text-sm hover:bg-secondary"
          onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Copied"), () => toast.error("Copy failed"))}>
          Copy for SMS / WhatsApp
        </button>
      )}
    </ToneCard>
  );
}
