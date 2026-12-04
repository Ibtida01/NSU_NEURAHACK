"use client";
// System Health, Grafana layout: service stats · load-test latency · ingest bar gauge · feed freshness · logs.
import { useCallback, useEffect, useState } from "react";
import { REFRESH, useApp } from "@/components/app-state";
import { Legend, Panel, Row, Stat, TimeSeries } from "@/components/panel";
import { api, type FalsePositive, type Feed, type Health } from "@/lib/api";
import { bdt, G, label, ROLE_LABEL, type Tone } from "@/lib/ui";
import { cn } from "@/lib/utils";

type Summary = { by_source: { source: string; accepted: number; rejected: number }[]; generated_history: { rows: number; from: string | null; to: string | null; dmas: number } | null };
type Reject = { id: number; entity: string; source: string; row_number: number; reasons: string[]; ts: string };
type Event = { ts: string; event: string; [k: string]: unknown };
type LoadTest = { path: string; users: number; duration_s: number; requests: number; rps: number; p50_ms: number; p95_ms: number; p99_ms: number; error_rate: number; ran_at: string; timeline?: { s: number; n: number; p50: number; p95: number; p99: number }[] };
type Validation = { rows: { label: string; value: string }[]; note?: string };

const level = (e: string) => (/fail|reject|unavailable|error|down|missing/.test(e) ? "error" : /degrad|stale|toggle|fallback|clock|reset/.test(e) ? "warn" : "info");
const SHORT: Record<string, string> = { temporal: "Night flow", hydraulic: "Pressure", reports: "Reports", impact: "Impact" };
const LEVEL_COLOR = { error: G.red, warn: G.orange, info: G.green };

export default function HealthPage() {
  const { snapshot, every } = useApp();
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
    // Each panel loads on its own: one blocked call (e.g. a browser tracker filter) must not blank the page.
    const calls: [string, (v: never) => void][] = [
      ["/health", setHealth], ["/ops/events?limit=200", setEvents], ["/ops/loadtest", setLoad], ["/ops/validation", setValidation],
      ["/false-positives", setFps], ["/feeds", setFeeds], ["/ingest/summary", setSummary], ["/ingest/rejects", setRejects]];
    const res = await Promise.allSettled(calls.map(([p]) => api(p)));
    const failed: string[] = [];
    res.forEach((r, i) => (r.status === "fulfilled" ? calls[i][1](r.value as never) : failed.push(calls[i][0].split("?")[0])));
    setError(failed.length ? `Could not load ${failed.join(", ")}` : null);
  }, []);
  useEffect(() => { fetchAll(); }, [fetchAll, snapshot?.ranked_at]);
  useEffect(() => {
    if (!REFRESH[every]) return;
    const t = setInterval(fetchAll, REFRESH[every]);
    return () => clearInterval(t);
  }, [fetchAll, every]);

  const services: { name: string; value: string; color: Tone | "orange" }[] = health ? [
    { name: "API", value: "Up", color: "green" },
    { name: "Database", value: health.database === "up" ? "Up" : "Down", color: health.database === "up" ? "green" : "red" },
    ...Object.entries(health.roles).map(([r, info]) => ({
      name: `${SHORT[r] ?? ROLE_LABEL[r] ?? r} role`,
      value: info.status === "down" ? "Down" : info.status === "degraded" ? "Degraded" : "Up",
      color: (info.status === "down" ? "red" : info.status === "degraded" ? "orange" : "green") as Tone | "orange",
    })),
    { name: "Fusion", value: health.ranker_mode === "fusion" ? "Up" : "Fallback", color: health.ranker_mode === "fusion" ? "green" : "red" },
  ] : [];
  const base = services.length ? Math.floor(24 / services.length) : 3;
  const span = (i: number) => base + (i < 24 - base * services.length ? 1 : 0);  // fill all 24 columns
  const maxRows = Math.max(1, ...(summary?.by_source ?? []).map((s) => s.accepted + s.rejected));
  const tl = load?.timeline ?? [];

  return (
    <>
      {error && <div role="alert" className="mt-2 bg-g-red px-3 py-1.5 text-sm font-medium text-black">{error}</div>}
      <Row title="Services">
        {services.map((s, i) => <Stat key={s.name} span={span(i)} title={s.name} value={<span className="text-3xl">{s.value}</span>} color={s.color} />)}
      </Row>

      <Row title="Performance & ingest">
        <Panel title={load ? `API latency [ms] · ${load.path} · ${load.users} users · ${load.rps} req/s` : "API latency [ms]"} span={12}>
          {tl.length ? (
            <TimeSeries height={230} xLabel={(s) => `${Math.round(s)}s`}
              series={[{ name: "p50", color: G.green, points: tl.map((p) => ({ t: p.s, v: p.p50 })) },
                { name: "p95", color: G.yellow, points: tl.map((p) => ({ t: p.s, v: p.p95 })) },
                { name: "p99", color: G.red, points: tl.map((p) => ({ t: p.s, v: p.p99 })) }]} unit="" />
          ) : <p className="py-10 text-center text-sm text-muted-foreground">No load-test run</p>}
          {load && <div className="mt-1 flex gap-6 font-mono text-xs text-muted-foreground">
            <span>p50 {load.p50_ms} ms</span><span>p95 {load.p95_ms} ms</span><span>p99 {load.p99_ms} ms</span><span>errors {(load.error_rate * 100).toFixed(1)}%</span><span>{bdt(load.ran_at, true)} BST</span>
          </div>}
        </Panel>
        <Panel title="Rows per file · accepted vs rejected" span={7}>
          <div className="grid gap-2 pt-1">
            {(summary?.by_source ?? []).map((s) => (
              <div key={s.source} className="grid grid-cols-[minmax(0,11rem)_1fr_5.5rem] items-center gap-2 text-xs">
                <span className="truncate font-mono" title={s.source}>{s.source}</span>
                <span className="flex h-3 bg-muted">
                  <span style={{ width: `${(s.accepted / maxRows) * 100}%`, background: G.green }} />
                  <span style={{ width: `${(s.rejected / maxRows) * 100}%`, background: G.red }} />
                </span>
                <span className="text-right font-mono"><span className="text-g-green">{s.accepted}</span> / <span className={s.rejected ? "text-g-red" : "text-muted-foreground"}>{s.rejected}</span></span>
              </div>
            ))}
            <Legend items={[{ name: "Accepted", color: G.green }, { name: "Rejected", color: G.red }]} />
          </div>
        </Panel>
        <Panel title="Generated history" span={5}>
          {summary?.generated_history?.rows ? (
            <div className="grid h-full content-center gap-1 py-4 text-center">
              <div className="font-mono text-4xl font-medium">{summary.generated_history.rows}</div>
              <div className="text-xs text-muted-foreground">rows · {summary.generated_history.dmas} DMAs</div>
              <div className="font-mono text-xs">{bdt(summary.generated_history.from, true).split(",")[0]} – {bdt(summary.generated_history.to, true).split(",")[0]}</div>
            </div>
          ) : <p className="py-6 text-center text-sm text-muted-foreground">None</p>}
        </Panel>
      </Row>

      <Row title="Data freshness">
        <Panel title="Pressure feed by DMA" span={10} bodyClass="px-0">
          {feeds.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">All feeds live</p> : (
            <table className="w-full text-[13px]">
              <thead className="border-b"><tr className="text-left text-xs text-g-blue"><th className="px-2 py-1.5 font-medium">DMA</th><th className="px-2 font-medium">Sensor</th><th className="px-2 font-medium">Status</th><th className="px-2 font-medium">Last live (BST)</th></tr></thead>
              <tbody>
                {feeds.map((f) => (
                  <tr key={f.sensor_id} className="border-b border-border/60">
                    <td className="px-2 py-1.5 font-mono">{f.dma_id}</td>
                    <td className="px-2 font-mono text-muted-foreground">{f.sensor_id}</td>
                    <td className="px-2"><span className="block px-1.5 text-center font-medium text-black" style={{ background: f.feed_status === "offline" ? G.red : f.feed_status === "stale" ? G.orange : G.green }}>{f.feed_status}</span></td>
                    <td className="px-2 font-mono">{bdt(f.last_live_at, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title={`Rejected rows (${rejects.length})`} span={14} bodyClass="px-0 max-h-64 overflow-y-auto">
          {rejects.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">None</p> : (
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 border-b bg-panel"><tr className="text-left text-xs text-g-blue"><th className="px-2 py-1.5 font-medium">File:row</th><th className="px-2 font-medium">Reason</th></tr></thead>
              <tbody>
                {rejects.map((r) => (
                  <tr key={r.id} className="border-b border-border/60 bg-g-red/12"><td className="whitespace-nowrap px-2 py-1.5 font-mono">{r.source}:{r.row_number}</td><td className="px-2">{r.reasons.join("; ")}</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      </Row>

      <Row title="Logs & validation">
        <Panel title="Event log" span={16} bodyClass="max-h-80 overflow-y-auto font-mono text-xs">
          {events.length === 0 ? <p className="text-muted-foreground">No events</p> : events.map((e, i) => {
            const { ts, event, ...rest } = e;
            const lv = level(event);
            return (
              <div key={i} className="flex gap-3 border-l-2 py-0.5 pl-2 hover:bg-white/5" style={{ borderColor: LEVEL_COLOR[lv] }}>
                <span className="shrink-0 text-muted-foreground">{bdt(ts, true)}</span>
                <span className="w-10 shrink-0" style={{ color: LEVEL_COLOR[lv] }}>{lv}</span>
                <span className="w-36 shrink-0">{event}</span>
                <span className="truncate text-muted-foreground">{Object.entries(rest).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" ")}</span>
              </div>
            );
          })}
        </Panel>
        <Panel title="Validation · false positives" span={8}>
          <dl className="grid gap-1.5 text-sm">
            {validation?.rows.map((r) => <div key={r.label} className="flex justify-between gap-4"><dt className="text-muted-foreground">{r.label}</dt><dd className="font-mono">{r.value}</dd></div>)}
            {!validation && <p className="text-muted-foreground">No validation file</p>}
            <div className="mt-2 flex justify-between border-t pt-2"><dt className="text-muted-foreground">False positives logged</dt><dd className="font-mono">{fps.length}</dd></div>
            {fps.slice(0, 4).map((f) => <p key={f.ts + f.dma_id} className={cn("font-mono text-xs text-muted-foreground")}>{bdt(f.ts)} {f.dma_id} {label(f.cause)}</p>)}
          </dl>
          <p className="mt-3 font-mono text-xs text-muted-foreground">model {health?.model_package} {health?.model_version ?? ""}</p>
        </Panel>
      </Row>
    </>
  );
}
