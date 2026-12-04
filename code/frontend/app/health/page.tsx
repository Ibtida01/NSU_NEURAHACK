"use client";
import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/components/app-state";
import { Empty, Stat, ToneCard } from "@/components/bits";
import { api, type FalsePositive, type Feed, type Health } from "@/lib/api";
import { bdt, label, ROLE_LABEL, TONE, type Tone } from "@/lib/ui";
import { cn } from "@/lib/utils";

type Summary = { accepted: { entity: string; rows: number; generated: number | null; last_ingest: string }[]; rejected: { entity: string; rows: number }[] };
type Reject = { id: number; entity: string; source: string; row_number: number; reasons: string[]; ts: string };
type Event = { ts: string; event: string; [k: string]: unknown };
type LoadTest = { path: string; users: number; duration_s: number; requests: number; p50_ms: number; p95_ms: number; p99_ms: number; error_rate: number; ran_at: string };
type Validation = { rows: { label: string; value: string }[]; note?: string };

export default function HealthPage() {
  const { snapshot } = useApp();
  const [health, setHealth] = useState<Health | null>(null);
  const [feeds, setFeeds] = useState<Feed[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [rejects, setRejects] = useState<Reject[]>([]);
  const [events, setEvents] = useState<Event[]>([]);
  const [load, setLoad] = useState<LoadTest | null>(null);
  const [validation, setValidation] = useState<Validation | null>(null);
  const [fps, setFps] = useState<FalsePositive[]>([]);
  const [error, setError] = useState<string | null>(null);

  const fetchAll = useCallback(async () => {
    try {
      setHealth(await api<Health>("/health"));
      setEvents(await api<Event[]>("/ops/events?limit=40"));
      setLoad(await api<LoadTest | null>("/ops/loadtest"));
      setValidation(await api<Validation | null>("/ops/validation"));
      setFps(await api<FalsePositive[]>("/false-positives"));
      const [f, s, r] = await Promise.all([api<Feed[]>("/feeds"), api<Summary>("/ingest/summary"), api<Reject[]>("/ingest/rejects")]);
      setFeeds(f); setSummary(s); setRejects(r);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => { fetchAll(); }, [fetchAll, snapshot?.ranked_at]);
  useEffect(() => { const t = setInterval(fetchAll, 5000); return () => clearInterval(t); }, [fetchAll]);

  const accepted = summary?.accepted.reduce((s, r) => s + r.rows, 0) ?? 0;
  const rejected = summary?.rejected.reduce((s, r) => s + r.rows, 0) ?? 0;
  const generated = summary?.accepted.reduce((s, r) => s + (r.generated ?? 0), 0) ?? 0;
  const degradedFeeds = feeds.filter((f) => f.feed_status !== "live").length;

  const services: { name: string; value: string; tone: Tone }[] = health ? [
    { name: "API", value: "Up", tone: "green" },
    { name: "Database", value: health.database === "up" ? `Up · snapshot ${bdt(health.last_ranked_at)}` : "Down · read-only", tone: health.database === "up" ? "green" : "red" },
    ...Object.entries(health.roles).map(([r, info]) => ({
      name: `${ROLE_LABEL[r] ?? r} role`,
      value: info.status === "down" ? `Down · ${info.reason ?? ""}` : info.status === "degraded" ? `Degraded · ${info.reason ?? ""}`
        : r === "hydraulic" && degradedFeeds ? `Degraded · ${degradedFeeds} DMA feed(s) not live` : `Up · ${info.version ?? ""} · ${info.ms ?? "?"} ms`,
      tone: (info.status === "down" ? "red" : info.status === "degraded" || (r === "hydraulic" && degradedFeeds) ? "yellow" : "green") as Tone,
    })),
    { name: "Fusion + ranker", value: health.ranker_mode === "fusion" ? `Up · ${health.policy_version}` : `Fallback · ${health.ranker_mode}`, tone: health.ranker_mode === "fusion" ? "green" : "red" },
  ] : [];

  return (
    <div className="grid gap-10">
      {error && <ToneCard tone="red" className="py-3 text-sm text-red-200">{error}</ToneCard>}

      <section>
        <h1 className="mb-4 text-2xl font-semibold">Services &amp; intelligence roles</h1>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {services.map((s) => (
            <ToneCard key={s.name} tone={s.tone} className="p-4">
              <div className={cn("text-sm font-medium", s.tone === "neutral" ? "text-muted-foreground" : TONE[s.tone].sub)}>{s.name}</div>
              <div className={cn("mt-1", TONE[s.tone].text)}>{s.value}</div>
            </ToneCard>
          ))}
        </div>
        <p className="mt-2 text-sm text-muted-foreground">Models: <span className="font-mono">{health?.model_package}{health?.model_version ? ` ${health.model_version}` : ""}</span> · Prometheus metrics at <span className="font-mono">/metrics</span></p>
      </section>

      <section>
        <h2 className="mb-4 text-xl font-semibold">Pressure feed by DMA</h2>
        {feeds.length === 0 ? <Empty>No feed status received yet. All feeds assumed live.</Empty> : (
          <div className="grid gap-3 md:grid-cols-3">
            {feeds.map((f) => {
              const tone: Tone = f.feed_status === "offline" ? "red" : f.feed_status === "stale" ? "yellow" : "green";
              return (
                <ToneCard key={f.sensor_id} tone={tone}>
                  <div className="font-semibold">{f.dma_id}</div>
                  <div className={TONE[tone].text}>{label(f.feed_status)} · last live {bdt(f.last_live_at, true)} BST</div>
                  <div className={cn("text-sm", TONE[tone].sub)}>
                    {f.feed_status === "live" ? "No cap" : "Last reading kept with its own timestamp · confidence lowered · review required"}
                  </div>
                </ToneCard>
              );
            })}
          </div>
        )}
      </section>

      <div className="grid gap-8 xl:grid-cols-2">
        <section>
          <h2 className="mb-4 text-xl font-semibold">Ingest</h2>
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Rows accepted" value={accepted} />
            <Stat label="Rows rejected" value={rejected} tone={rejected ? "red" : "neutral"} />
            <Stat label="Generated rows" value={generated} />
          </div>
          <ToneCard className="mt-3 p-0">
            {rejects.length === 0 ? <p className="p-5 text-sm text-muted-foreground">No rejected rows.</p> : (
              <ul className="max-h-72 divide-y overflow-y-auto">
                {rejects.map((r) => (
                  <li key={r.id} className="flex gap-4 px-5 py-3 text-sm">
                    <span className="shrink-0 font-mono text-muted-foreground">{r.source}:{r.row_number}</span>
                    <span className="flex-1">{r.reasons.join("; ")}</span>
                    <span className="text-red-300">rejected</span>
                  </li>
                ))}
              </ul>
            )}
          </ToneCard>
        </section>

        <section>
          <h2 className="mb-4 text-xl font-semibold">Load test {load ? `· ${load.path}` : ""}</h2>
          <ToneCard>
            {load ? (
              <>
                <div className="grid grid-cols-4 gap-4">
                  {[["p50", `${load.p50_ms} ms`], ["p95", `${load.p95_ms} ms`], ["p99", `${load.p99_ms} ms`], ["Errors", `${(load.error_rate * 100).toFixed(1)}%`]].map(([k, v]) => (
                    <div key={k}><div className="text-sm text-muted-foreground">{k}</div><div className="text-2xl font-semibold">{v}</div></div>
                  ))}
                </div>
                <p className="mt-4 text-sm text-muted-foreground">{load.users} concurrent users · {load.duration_s}s · {load.requests} requests · ran {bdt(load.ran_at, true)}</p>
              </>
            ) : <p className="text-sm text-muted-foreground">Not run yet.</p>}
            <code className="mt-4 block rounded-lg bg-black/40 px-4 py-3 text-sm">code/backend/.venv/bin/python scripts/loadtest.py  # report → docs/loadtest/</code>
          </ToneCard>
        </section>
      </div>

      <div className="grid gap-8 xl:grid-cols-[1fr_1.2fr]">
        <section>
          <h2 className="mb-4 text-xl font-semibold">Intelligence validation</h2>
          <ToneCard>
            {validation ? (
              <dl className="grid gap-3">
                {validation.rows.map((r) => (
                  <div key={r.label} className="flex justify-between gap-4"><dt>{r.label}</dt><dd className="font-mono">{r.value}</dd></div>
                ))}
                {validation.note && <p className="text-sm text-muted-foreground">{validation.note}</p>}
              </dl>
            ) : <p className="text-sm text-muted-foreground">Validation results not supplied yet (docs/validation.json).</p>}
            <div className="mt-5 border-t pt-4">
              <div className="mb-2 flex justify-between text-sm"><span>False positives logged by analysts</span><span className="font-mono">{fps.length}</span></div>
              {fps.slice(0, 5).map((f) => (
                <p key={f.ts + f.dma_id} className="text-sm text-muted-foreground">{bdt(f.ts)} · {f.dma_id} · {label(f.cause)}{f.notes ? ` · ${f.notes}` : ""} · {f.actor}</p>
              ))}
              <p className="mt-2 text-sm text-muted-foreground">Known false-positive types: billing batch, demand surge (heat), viral repetition.</p>
            </div>
          </ToneCard>
        </section>

        <section>
          <h2 className="mb-4 text-xl font-semibold">Event log</h2>
          <ToneCard className="max-h-96 overflow-y-auto bg-black/30 font-mono text-sm">
            {events.length === 0 ? <p className="text-muted-foreground">No events.</p> : events.map((e, i) => {
              const { ts, event, ...rest } = e;
              return (
                <div key={i} className="flex gap-3 py-0.5">
                  <span className="text-muted-foreground">{bdt(ts)}</span>
                  <span className={cn("w-36 shrink-0", /fail|reject|unavailable/.test(event) ? "text-red-300" : "text-blue-300")}>{event}</span>
                  <span className="truncate text-muted-foreground">{Object.entries(rest).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ")}</span>
                </div>
              );
            })}
          </ToneCard>
        </section>
      </div>
    </div>
  );
}
