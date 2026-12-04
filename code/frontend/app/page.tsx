"use client";
import Link from "next/link";
import { useState } from "react";
import { useApp } from "@/components/app-state";
import { AssignPanel } from "@/components/assign-panel";
import { CaseActions } from "@/components/case-actions";
import { Empty, FactorBar, RoleLegend, SectionLabel, ToneCard } from "@/components/bits";
import type { QueueItem } from "@/lib/api";
import { bdt, confidenceBand, itemStatus, itemSubStatus, itemTone, label, ROLE_LABEL, TONE } from "@/lib/ui";
import { cn } from "@/lib/utils";

export default function CommandCenter() {
  const { snapshot, dmas, crews, cases, role } = useApp();
  const [selected, setSelected] = useState<string | null>(null);

  if (!snapshot) return <QueueSkeleton />;

  const items = snapshot.items;
  const current = items.find((i) => i.dma_id === selected) ?? items[0];
  const closed = cases.filter((c) => c.status === "closed" && c.resolution_code);
  const myJobs = cases.filter((c) => c.assigned_crew === "CREW-N1" && (c.status === "assigned" || c.status === "in_progress"));

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1.6fr)_minmax(340px,1fr)]">
      <section>
        <div className="mb-5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-2xl font-semibold">Investigation queue</h1>
          <span className="text-muted-foreground">
            {items.length} open · ranked by {snapshot.ranker_mode === "fusion" ? "fused priority" : "fallback ranker"} · refreshed {bdt(snapshot.ranked_at)}
          </span>
        </div>

        {role === "crew" && (
          <div className="mb-6">
            <SectionLabel>My jobs · Night Acoustic Crew 1</SectionLabel>
            {myJobs.length === 0 ? <Empty>No jobs assigned to your crew.</Empty> : (
              <div className="grid gap-3">
                {myJobs.map((c) => (
                  <ToneCard key={c.case_id} className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <Link href={`/dma/${c.dma_id}`} className="font-semibold hover:underline">{c.dma_id} · {dmas[c.dma_id]?.name}</Link>
                      <p className="text-muted-foreground">{c.next_step ?? "No next step set"}</p>
                      <p className="mt-1 text-sm text-muted-foreground">Case {c.case_id} · {label(c.status)}</p>
                    </div>
                    <CaseActions c={c} />
                  </ToneCard>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="mb-5 grid gap-3 sm:grid-cols-3">
          {crews.slice(0, 3).map((c) => {
            const free = c.status === "available" && c.active_jobs < c.max_jobs_per_shift;
            return (
              <ToneCard key={c.crew_id} tone={free ? "green" : "neutral"} className="px-4 py-3">
                <div className={cn("text-sm font-medium", free ? "text-emerald-300" : "text-muted-foreground")}>{c.crew_name}</div>
                <div className="text-sm">
                  {free ? `Free now · ${c.max_jobs_per_shift - c.active_jobs} slot(s)` : c.status === "off_shift" ? `Off shift until ${bdt(c.shift_start)}` : `Busy · ${c.active_jobs} job(s)`}
                </div>
              </ToneCard>
            );
          })}
        </div>

        <div className="mb-4"><RoleLegend /></div>

        {items.length === 0 ? <Empty>No items need attention. Last ranked {bdt(snapshot.ranked_at)}.</Empty> : (
          <ol className="grid gap-3">
            {items.map((i) => (
              <QueueRow key={i.dma_id} item={i} name={dmas[i.dma_id]?.name} active={current?.dma_id === i.dma_id}
                onSelect={() => setSelected(i.dma_id)} />
            ))}
          </ol>
        )}

        {closed.length > 0 && (
          <div className="mt-10">
            <h2 className="mb-3 text-lg font-medium text-muted-foreground">Monitoring after repair</h2>
            <div className="grid gap-3">
              {closed.map((c) => (
                <ToneCard key={c.case_id} tone="green" className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="font-semibold text-emerald-200">{c.dma_id} · {c.case_id} closed {bdt(c.closed_at)}</div>
                    <div className="text-sm text-emerald-300/80">Resolution: {label(c.resolution_code!)}{c.notes ? ` · ${c.notes}` : ""}</div>
                  </div>
                  <Link href={`/dma/${c.dma_id}`} className="text-sm text-emerald-300 underline underline-offset-4">View audit →</Link>
                </ToneCard>
              ))}
            </div>
          </div>
        )}
      </section>

      {current && <SelectedPanel key={current.dma_id} item={current} name={dmas[current.dma_id]?.name} roles={Object.keys(snapshot.roles)} canAssign={role === "coordinator"} />}
    </div>
  );
}

function QueueRow({ item, name, active, onSelect }: { item: QueueItem; name?: string; active: boolean; onSelect: () => void }) {
  const tone = itemTone(item);
  const t = TONE[tone];
  return (
    <li>
      <button onClick={onSelect} aria-current={active}
        className={cn("w-full rounded-xl border p-5 text-left transition hover:brightness-125", t.card, active && "ring-2 ring-blue-400/60")}>
        <div className="flex gap-5">
          <span className={cn("w-6 text-2xl", tone === "neutral" ? "text-muted-foreground" : t.text)}>{item.rank}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
              <div className="min-w-0">
                <div className="text-lg"><b>{item.dma_id}</b> <span className={tone === "neutral" ? "text-muted-foreground" : t.sub}>· {name ?? "—"}</span></div>
                <div className="text-sm">{item.patterns?.map(label).join(" + ") || "Unusual pattern"}</div>
              </div>
              <div className="text-right">
                <div className={cn("font-semibold", t.text)}>{itemStatus(item)}</div>
                <div className={cn("text-sm", t.sub)}>{itemSubStatus(item)}</div>
              </div>
            </div>
            <div className="mt-4"><FactorBar factors={item.factors} gaps={item.role_gaps} /></div>
          </div>
        </div>
      </button>
    </li>
  );
}

function SelectedPanel({ item, name, roles, canAssign }: { item: QueueItem; name?: string; roles: string[]; canAssign: boolean }) {
  const tone = itemTone(item);
  const t = TONE[tone];
  const conflicts = Object.values(item.agreement ?? {}).includes("conflicts");
  return (
    <aside className="lg:sticky lg:top-24 lg:self-start">
      <ToneCard tone={tone} className="p-6">
        <div className={cn("text-xs font-semibold uppercase tracking-wider", t.text)}>
          Selected · Rank {item.rank}{item.review_required ? " · Review required" : ""}
        </div>
        <h2 className="mt-2 text-2xl font-semibold">{item.dma_id} · {name}</h2>
        {item.summary && <p className={cn("mt-2", t.sub)}>{item.summary}</p>}

        <SectionLabel className={cn("mt-6", t.text)}>{conflicts ? "Signals disagree" : "Signals"}</SectionLabel>
        <dl className="grid gap-2 text-sm">
          {roles.map((r) => {
            const pts = item.factors.filter((f) => f.role === r);
            const state = item.role_gaps.includes(r) ? "missing" : item.agreement?.[r] ?? "neutral";
            return (
              <div key={r} className="flex justify-between gap-4">
                <dt>{ROLE_LABEL[r] ?? r}{pts.length ? `: ${pts.map((f) => f.value).join(", ")}` : ""}</dt>
                <dd className={cn("shrink-0", state === "conflicts" || state === "missing" ? "text-red-300" : "text-muted-foreground")}>
                  {state === "missing" ? "no input" : label(state)}
                </dd>
              </div>
            );
          })}
        </dl>

        {item.rule_fired && (
          <div className="mt-5 rounded-lg bg-black/30 p-4 text-sm">
            Fusion rule: {item.rule_fired}. Overall confidence: <b>{confidenceBand(item.confidence)}</b> ({item.confidence.toFixed(2)}).
          </div>
        )}
        {!!item.caveats?.length && <ul className={cn("mt-4 list-disc pl-5 text-sm", t.sub)}>{item.caveats.map((c) => <li key={c}>{c}</li>)}</ul>}

        <SectionLabel className={cn("mt-6", t.text)}>Next step</SectionLabel>
        <p>{item.next_step ?? "—"}</p>

        {canAssign && (
          <>
            <SectionLabel className={cn("mt-6", t.text)}>Assign verifier</SectionLabel>
            <AssignPanel item={item} />
          </>
        )}
        <div className="mt-6 flex items-center justify-between gap-4">
          <p className={cn("text-sm", t.sub)}>Humans decide dispatch and closure. The system only suggests.</p>
          <Link href={`/dma/${item.dma_id}`} className="shrink-0 text-sm text-blue-300 underline underline-offset-4">Open case →</Link>
        </div>
      </ToneCard>
    </aside>
  );
}

function QueueSkeleton() {
  return (
    <div className="grid gap-3" aria-busy="true" aria-label="Loading queue">
      {[0, 1, 2, 3].map((i) => <div key={i} className="h-28 animate-pulse rounded-xl bg-card" />)}
    </div>
  );
}
