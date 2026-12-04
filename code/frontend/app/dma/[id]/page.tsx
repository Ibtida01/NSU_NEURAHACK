"use client";
import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useApp } from "@/components/app-state";
import { AssignPanel } from "@/components/assign-panel";
import { CaseActions } from "@/components/case-actions";
import { Empty, SectionLabel, ToneCard } from "@/components/bits";
import { API, api, type AuditRow, type Case, type DmaDetail, type Evidence, type Metric, type QueueItem, type Reasoning, type RoleSignal } from "@/lib/api";
import { bdt, confidenceBand, feedDegraded, itemTone, label, ROLE_COLOR, ROLE_LABEL, TONE, type Tone } from "@/lib/ui";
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
            {c ? `Case ${c.case_id}` : "No case yet"}{item ? ` · Rank ${item.rank} · Priority ${Math.round(item.priority_score)}/100` : " · not in queue"}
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

      <section className="grid gap-6">
        <div>
          <h2 className="text-xl font-semibold">Why this rank</h2>
          <p className="text-sm text-muted-foreground">Read top to bottom: what each role found, how the findings were combined, which rules decided, and what else was considered.</p>
        </div>

        <Step n={1} title="What each intelligence role found" hint="Each role looks at one kind of data on its own. Strength = how strongly its data points to a problem. Trust = how reliable that data is right now.">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {Object.entries(data.signals).map(([r, info]) => <RoleCard key={r} role={r} info={info} data={data} />)}
          </div>
        </Step>

        {item && (
          <Step n={2} title="How the findings were combined" hint="Each role moves the leak probability up or down. Strong, trusted findings move it more. Impact then scales the priority.">
            {item.reasoning ? <Combine item={item} r={item.reasoning} /> : <FusionTable data={data} />}
          </Step>
        )}

        {item && (
          <Step n={3} title="Rules applied, in order" hint="Safety rules decide the label, the next step, and when a human must review. Every rule that fired is listed.">
            <Rules item={item} />
          </Step>
        )}

        {item && !!item.alternatives?.length && (
          <Step n={4} title="Other explanations considered" hint="The system keeps competing explanations visible so the operator can challenge the top one.">
            <Alternatives alts={item.alternatives} />
          </Step>
        )}
      </section>

      {item && <AlertCard bn={item.alert_bn} en={item.alert_en} banglish={item.alert_banglish} />}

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

function Step({ n, title, hint, children }: { n: number; title: string; hint: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-3">
      <div className="flex items-start gap-3">
        <span className="grid size-7 shrink-0 place-items-center rounded-full bg-blue-500/20 font-mono text-sm text-blue-200">{n}</span>
        <div>
          <h3 className="font-semibold">{title}</h3>
          <p className="text-sm text-muted-foreground">{hint}</p>
        </div>
      </div>
      {children}
    </div>
  );
}

/** Labelled 0..1 bar. */
function Meter({ name, value, color = "bg-blue-400" }: { name: string; value: number | null | undefined; color?: string }) {
  const v = value ?? 0;
  return (
    <div className="grid grid-cols-[4.5rem_1fr_2.5rem] items-center gap-2 text-xs">
      <span className="text-muted-foreground">{name}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full rounded-full", color)} style={{ width: `${v * 100}%` }} /></span>
      <span className="text-right font-mono">{value == null ? "—" : v.toFixed(2)}</span>
    </div>
  );
}

function EvidenceLine({ e }: { e: Evidence }) {
  const up = e.direction === "+", down = e.direction === "-";
  return (
    <li className="flex gap-2 text-sm leading-snug" title={e.fields.join("\n")}>
      <span aria-hidden className={cn("mt-0.5 shrink-0 font-mono text-xs", up ? "text-red-300" : down ? "text-emerald-300" : "text-muted-foreground")}>
        {up ? "▲" : down ? "▼" : "•"}
      </span>
      <span>{e.text}</span>
    </li>
  );
}

function RoleCard({ role, info, data }: { role: string; info: RoleSignal; data: DmaDetail }) {
  const down = info.status === "down";
  const stale = role === "hydraulic" && feedDegraded(data.feeds[0]);
  const degraded = stale || info.role_status === "degraded";
  const tone: Tone = down ? "red" : degraded ? "yellow" : "neutral";
  const t = TONE[tone];
  const [main, ...others] = info.patterns;
  const band = data.queue_item?.impact;
  return (
    <ToneCard tone={tone} className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">
          <span className={cn("size-2.5 rounded-sm", ROLE_COLOR[role] ?? "bg-zinc-500")} />{ROLE_LABEL[role] ?? role}
        </span>
        <span className={cn("rounded px-1.5 py-0.5 text-[11px] uppercase", down ? "bg-red-500/20 text-red-200" : degraded ? "bg-amber-500/20 text-amber-200" : "bg-emerald-500/15 text-emerald-200")}>
          {down ? "down" : degraded ? "degraded" : "ok"}
        </span>
      </div>
      <div className={cn("text-lg font-semibold leading-tight", t.text)}>
        {down ? "No input — excluded" : stale ? `Feed ${data.feeds[0].feed_status}` : main ? label(main) : "Nothing unusual"}
      </div>
      {!down && (
        <div className="grid gap-1">
          <Meter name="Strength" value={info.score} />
          <Meter name="Trust" value={info.confidence} color="bg-zinc-300" />
        </div>
      )}
      {down ? <p className={cn("text-sm", t.sub)}>{info.reason ?? `Role ${info.role_status ?? "down"}`}. Fusion continues without it.</p> : (
        <ul className="grid gap-2 border-t pt-3">
          {info.evidence.map((e, i) => <EvidenceLine key={i} e={e} />)}
          {info.evidence.length === 0 && <li className="text-sm text-muted-foreground">No evidence above baseline.</li>}
        </ul>
      )}
      {stale && <p className={cn("text-sm", t.sub)}>Last live {bdt(data.feeds[0].last_live_at)} BST. Readings kept with their own time; trust lowered.</p>}
      {role === "temporal" && !down && <Sparkline metrics={data.metrics} />}
      {role === "reports" && !down && data.reports.length > 0 && (
        <ul className="grid gap-1.5">
          {data.reports.slice(-2).map((r) => (
            <li key={r.report_id} className={cn("rounded-md bg-black/25 px-2.5 py-1.5 text-xs", r.duplicate_of && "text-muted-foreground")}>
              “{r.text}” <span className="text-muted-foreground">· {r.channel}{r.duplicate_of ? " · duplicate" : ""}</span>
            </li>
          ))}
        </ul>
      )}
      {role === "impact" && band?.nrw_kl_day_high != null && (
        <p className="text-sm">Estimated loss <b>{band.nrw_kl_day_low}–{band.nrw_kl_day_high}</b> kL/day</p>
      )}
      {!!others.length && !down && (
        <div className="mt-auto flex flex-wrap gap-1 pt-1">
          {others.map((p) => <span key={p} className="rounded bg-secondary px-1.5 py-0.5 text-[11px] text-muted-foreground">{label(p)}</span>)}
        </div>
      )}
      {!!info.caveats?.length && <p className={cn("text-xs", t.sub)}>{info.caveats.join(" · ")}</p>}
    </ToneCard>
  );
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

/** Engine's own numbers: log-odds push per role, leak probability, impact multiplier, priority. */
function Combine({ item, r }: { item: QueueItem; r: Reasoning }) {
  const rows = item.factors.filter((f) => f.role !== "impact");
  const scale = Math.max(1, ...rows.map((f) => Math.abs(f.contribution ?? 0)));
  const mult = r.impact_floor + (1 - r.impact_floor) * (r.impact ?? 0.3);
  const adjusted = Math.abs(r.attention * mult - r.priority) > 0.005;
  const frozen = !!item.rank_frozen_at;  // stale data: engine keeps the last good priority instead of re-ranking
  const viaService = !frozen && Math.abs(r.attention - 0.8 * r.p_service) < 1e-3 && r.attention > r.p_loss;
  return (
    <ToneCard className="grid gap-6">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase tracking-wider text-muted-foreground">
          <tr><th className="py-2 pr-4 font-medium">Role</th><th className="pr-4 font-medium">Strength</th><th className="pr-4 font-medium">Trust</th><th className="pr-4 font-medium">Weight</th><th className="font-medium">Effect on leak probability</th></tr>
        </thead>
        <tbody>
          {rows.map((f) => {
            const c = f.contribution ?? 0, excluded = f.contribution == null || ["missing", "error", "disabled"].includes(f.status ?? "");
            return (
              <tr key={f.role} className="border-t">
                <td className="py-3 pr-4"><span className="inline-flex items-center gap-2"><span className={cn("size-2.5 rounded-sm", ROLE_COLOR[f.role])} />{f.name}</span></td>
                <td className="pr-4 font-mono">{f.score?.toFixed(2) ?? "—"}</td>
                <td className="pr-4 font-mono">{f.confidence?.toFixed(2) ?? "—"}</td>
                <td className="pr-4 font-mono">{f.weight?.toFixed(2) ?? "—"}</td>
                <td className="w-[45%]">
                  {excluded ? <span className="text-amber-300">excluded ({f.status}) — no effect</span> : (
                    <div className="flex items-center gap-3">
                      <div className="relative h-2 flex-1 rounded-full bg-muted">
                        <span className="absolute inset-y-0 left-1/2 w-px bg-zinc-500" />
                        <span className={cn("absolute inset-y-0 rounded-full", c >= 0 ? "left-1/2 bg-red-400" : "right-1/2 bg-emerald-400")}
                          style={{ width: `${(Math.abs(c) / scale) * 50}%` }} />
                      </div>
                      <span className="w-32 text-xs">{Math.abs(c) < 0.05 ? "no real effect" : `${c > 0 ? "raises" : "lowers"} (${c > 0 ? "+" : ""}${c.toFixed(2)})`}</span>
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="-mt-3 text-xs text-muted-foreground">Effect = weight × trust × how far the role’s strength is from the starting assumption (log-odds). Red raises, green lowers.</p>

      <div className="grid items-stretch gap-3 lg:grid-cols-[1fr_auto_1fr_auto_1fr]">
        <MathBox title="Leak probability" value={pct(r.p_loss)}>
          Starts at {pct(r.prior)} (typical DMA), moved by the roles above.
          {viaService && <> Local service problem ({pct(r.p_service)}) weighs more, so attention uses {r.attention.toFixed(2)}.</>}
          {frozen && <> Lower now because stale data has low trust.</>}
        </MathBox>
        <span className="hidden self-center text-2xl text-muted-foreground lg:block">×</span>
        <MathBox title="Impact multiplier" value={`× ${mult.toFixed(2)}`}>
          From impact score {r.impact?.toFixed(2) ?? "n/a"} (people served, critical sites). Range × {r.impact_floor.toFixed(2)} to × 1.00.
        </MathBox>
        <span className="hidden self-center text-2xl text-muted-foreground lg:block">=</span>
        <MathBox title="Priority" value={`${Math.round(r.priority * 100)} / 100`} strong>
          {frozen ? <>Held at the last trusted value since {bdt(item.rank_frozen_at!)} BST: stale data must not move the rank.</>
            : adjusted ? <>Adjusted by a rule from {Math.round(r.attention * mult * 100)} (see step 3).</> : <>{r.attention.toFixed(2)} × {mult.toFixed(2)} = {r.priority.toFixed(2)}. Queue is sorted by this.</>}
        </MathBox>
      </div>

      <div className="rounded-lg border bg-black/20 p-4 text-sm">
        <b>Confidence {r.confidence.toFixed(2)} ({confidenceBand(r.confidence)})</b> — how sure the system is about this rank, not how big the leak is.
        It rises when trusted data covers the DMA (coverage {r.coverage.toFixed(2)}) and when the leak probability is clear-cut (far from 50%).
        {item.confidence_capped_from != null && <> Capped from {item.confidence_capped_from.toFixed(2)} because a feed is stale.</>}
      </div>
    </ToneCard>
  );
}

function MathBox({ title, value, strong, children }: { title: string; value: string; strong?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("rounded-lg border p-4", strong ? "border-blue-500/50 bg-blue-950/40" : "bg-black/20")}>
      <div className="text-xs uppercase tracking-wider text-muted-foreground">{title}</div>
      <div className="mt-1 font-mono text-2xl font-semibold">{value}</div>
      <p className="mt-1 text-xs text-muted-foreground">{children}</p>
    </div>
  );
}

const RULE_TONE = (rule: string): Tone =>
  rule === "HUMAN_REVIEW" ? "red" : /DEGRADED|GAP|CONFLICT|WITHOUT|DEDUP|ARTIFACT/.test(rule) ? "yellow" : "neutral";

function Rules({ item }: { item: QueueItem }) {
  const trace = item.policy_trace ?? (item.rule_fired ? [{ rule: "RULE", reason: item.rule_fired }] : []);
  return (
    <ToneCard className="grid gap-4">
      <ol className="grid gap-2">
        {trace.map((t, i) => {
          const tone = RULE_TONE(t.rule);
          return (
            <li key={i} className={cn("flex gap-3 rounded-lg border px-4 py-3 text-sm", tone === "red" ? "border-red-500/40 bg-red-950/30" : tone === "yellow" ? "border-amber-500/40 bg-amber-950/20" : "bg-black/20")}>
              <span className="font-mono text-muted-foreground">{i + 1}</span>
              <div>
                <div className="font-medium">{label(t.rule.toLowerCase())}</div>
                <div className="text-muted-foreground">{t.reason}</div>
              </div>
            </li>
          );
        })}
      </ol>
      <dl className="grid gap-3 text-sm sm:grid-cols-3">
        <div><dt className="text-xs uppercase tracking-wider text-muted-foreground">Result</dt><dd className="font-medium">{item.decision_label ?? "—"}</dd></div>
        <div><dt className="text-xs uppercase tracking-wider text-muted-foreground">Safe next step</dt><dd className="font-medium">{item.next_step ?? "—"}</dd></div>
        <div><dt className="text-xs uppercase tracking-wider text-muted-foreground">Human review</dt><dd className={cn("font-medium", item.review_required && "text-red-300")}>{item.review_required ? "Required before assigning" : "Not required"}</dd></div>
      </dl>
      <p className="text-xs text-muted-foreground">No automatic dispatch. Humans decide whether to excavate, which crew to send and when to close.</p>
    </ToneCard>
  );
}

function Alternatives({ alts }: { alts: NonNullable<QueueItem["alternatives"]> }) {
  return (
    <ToneCard className="grid gap-3">
      {alts.map((a, i) => (
        <div key={a.explanation} className="grid gap-1 sm:grid-cols-[12rem_1fr_3rem] sm:items-center sm:gap-4">
          <span className={cn("text-sm", i === 0 ? "font-semibold" : "text-muted-foreground")}>{a.explanation}{i === 0 && " · most likely"}</span>
          <div>
            <div className="h-2 overflow-hidden rounded-full bg-muted"><div className={cn("h-full rounded-full", i === 0 ? "bg-blue-400" : "bg-zinc-500")} style={{ width: `${(a.plausibility ?? 0) * 100}%` }} /></div>
            <div className="mt-0.5 text-xs text-muted-foreground">{a.reason}</div>
          </div>
          <span className="text-right font-mono text-sm">{a.plausibility != null ? pct(a.plausibility) : a.status}</span>
        </div>
      ))}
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

/** Plug-in / mock path: no engine reasoning numbers, show factor shares. */
function FusionTable({ data }: { data: DmaDetail }) {
  const item = data.queue_item!;
  const total = item.factors.reduce((s, f) => s + Math.max(f.points, 0), 0) || 1;
  return (
    <ToneCard>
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
    </ToneCard>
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
