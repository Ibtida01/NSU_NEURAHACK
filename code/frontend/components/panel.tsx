"use client";
// Grafana-style building blocks: Row, Panel, Stat, TimeSeries, Bars, Legend. Hand-rolled SVG (no chart library).
import { useEffect, useRef, useState } from "react";
import { G, type Tone } from "@/lib/ui";
import { cn } from "@/lib/utils";

const TINT: Record<Tone, string> = { red: "bg-g-red/12 border-g-red/40", yellow: "bg-g-orange/12 border-g-orange/40", green: "bg-g-green/12 border-g-green/40", neutral: "" };

export function Row({ title, children, defaultOpen = true }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="mt-2">
      <button onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex items-center gap-2 py-1.5 text-[15px] font-medium text-foreground hover:text-white">
        <span className={cn("inline-block w-3 text-muted-foreground transition-transform", open && "rotate-90")}>›</span>{title}
      </button>
      {open && <div className="grid grid-cols-24 gap-2">{children}</div>}
    </section>
  );
}

export function Panel({ title, span = 24, tone = "neutral", className, bodyClass, children, right }:
  { title: string; span?: number; tone?: Tone; className?: string; bodyClass?: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className={cn("flex min-w-0 flex-col rounded-[2px] border bg-panel", TINT[tone], className)} style={{ gridColumn: `span ${span} / span ${span}` }}>
      <div className="flex h-8 shrink-0 items-center justify-between px-2">
        <h3 className="truncate text-sm font-medium">{title}</h3>{right}
      </div>
      <div className={cn("min-h-0 flex-1 px-2 pb-2", bodyClass)}>{children}</div>
    </div>
  );
}

const BG: Record<Tone | "orange", string> = { red: G.red, yellow: G.yellow, orange: G.orange, green: G.green, neutral: "transparent" };

/** Stat panel, colorMode=background, faint sparkline behind the number. */
export function Stat({ title, value, unit, color = "neutral", spark, span = 24 }:
  { title: string; value: React.ReactNode; unit?: string; color?: Tone | "orange"; spark?: number[]; span?: number }) {
  const filled = color !== "neutral";
  return (
    <div className="relative flex h-[110px] min-w-0 flex-col overflow-hidden rounded-[2px] border"
      style={{ gridColumn: `span ${span} / span ${span}`, background: filled ? BG[color] : "#181B1F" }}>
      <h3 className={cn("z-10 px-2 pt-1.5 text-sm font-medium", filled && "text-black/80")}>{title}</h3>
      {spark && spark.length >= 3 && Math.max(...spark) !== Math.min(...spark) && <Spark values={spark} color={filled ? "rgba(0,0,0,.25)" : "rgba(87,148,242,.35)"} />}
      <div className={cn("z-10 flex flex-1 items-center justify-center font-mono text-4xl font-medium", filled ? "text-black/85" : "text-foreground")}>
        {value}{unit && <span className="ml-1 text-xl">{unit}</span>}
      </div>
    </div>
  );
}

function Spark({ values, color }: { values: number[]; color: string }) {
  const max = Math.max(...values, 1), min = Math.min(...values, 0);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${40 - ((v - min) / (max - min || 1)) * 34}`).join(" ");
  return (
    <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-1/2 w-full">
      <polygon points={`0,40 ${pts} 100,40`} fill={color} />
    </svg>
  );
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

export type Series = { name: string; color: string; points: { t: number; v: number | null }[]; dash?: boolean; area?: boolean; step?: boolean };
type Mark = { v: number; color: string; name: string };

const fmtTime = (t: number, spanMs: number) =>
  new Date(t).toLocaleString("en-GB", { timeZone: "Asia/Dhaka", hour12: false, ...(spanMs > 2 * 86400e3 ? { day: "2-digit", month: "short" } : { hour: "2-digit", minute: "2-digit" }) });

/** Time series: thin lines, faint grid, optional band, threshold lines and shaded gaps (stale data). */
export function TimeSeries({ series, band, thresholds = [], gaps = [], height = 200, unit = "", xDomain, xLabel }:
  { series: Series[]; band?: { lo: number; hi: number; name: string }; thresholds?: Mark[]; gaps?: { from: number; to: number; name: string }[];
    height?: number; unit?: string; xDomain?: [number, number]; xLabel?: (t: number) => string }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const all = series.flatMap((s) => s.points);
  const ts = all.map((p) => p.t);
  const vs = all.map((p) => p.v).filter((v): v is number => v != null).concat(thresholds.map((m) => m.v), band ? [band.lo, band.hi] : []);
  const [x0, x1] = xDomain ?? [Math.min(...ts), Math.max(...ts)];
  if (!all.length || !Number.isFinite(x0)) return <div ref={ref} className="grid place-items-center text-sm text-muted-foreground" style={{ height }}>No data</div>;
  const y0 = Math.min(...vs, 0);
  let y1 = Math.max(...vs);
  if (y1 === y0) y1 = y0 + 1;
  y1 += (y1 - y0) * 0.08;
  const L = 44, R = 28, T = 6, B = 20, iw = Math.max(w - L - R, 10), ih = height - T - B;
  const X = (t: number) => L + ((t - x0) / (x1 - x0 || 1)) * iw, Y = (v: number) => T + ih - ((v - y0) / (y1 - y0)) * ih;
  const yt = Array.from({ length: 5 }, (_, i) => y0 + ((y1 - y0) * i) / 4);
  const nx = Math.max(2, Math.floor(iw / 110));
  const xt = Array.from({ length: nx }, (_, i) => x0 + ((x1 - x0) * i) / (nx - 1));
  const path = (s: Series) => {
    let d = "", pen = false;
    for (const p of [...s.points].sort((a, b) => a.t - b.t)) {
      if (p.v == null) { pen = false; continue; }
      const x = X(p.t), y = Y(p.v);
      d += pen ? (s.step ? `H${x}V${y}` : `L${x},${y}`) : `M${x},${y}`;
      pen = true;
    }
    return d;
  };
  return (
    <div ref={ref}>
      <svg width={w} height={height} className="block">
        <defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="2" height="6" fill="rgba(255,152,48,.35)" /></pattern></defs>
        {yt.map((v) => <g key={v}><line x1={L} x2={L + iw} y1={Y(v)} y2={Y(v)} stroke={G.grid} /><text x={L - 6} y={Y(v) + 4} textAnchor="end" fontSize="12" fill={G.dim} className="font-mono">{fmtNum(v)}{unit}</text></g>)}
        {xt.map((t) => <g key={t}><line x1={X(t)} x2={X(t)} y1={T} y2={T + ih} stroke={G.grid} /><text x={X(t)} y={height - 4} textAnchor="middle" fontSize="12" fill={G.dim} className="font-mono">{xLabel ? xLabel(t) : fmtTime(t, x1 - x0)}</text></g>)}
        {band && <rect x={L} width={iw} y={Y(band.hi)} height={Math.max(Y(band.lo) - Y(band.hi), 1)} fill="rgba(115,191,105,.12)" />}
        {gaps.map((g) => <rect key={g.from} x={X(Math.max(g.from, x0))} width={Math.max(X(Math.min(g.to, x1)) - X(Math.max(g.from, x0)), 2)} y={T} height={ih} fill="url(#hatch)" />)}
        {thresholds.map((m) => <line key={m.name} x1={L} x2={L + iw} y1={Y(m.v)} y2={Y(m.v)} stroke={m.color} strokeDasharray="6 4" strokeWidth="1" />)}
        {series.map((s) => (
          <g key={s.name}>
            {s.area && <path d={`${path(s)}V${T + ih}H${X(Math.min(...s.points.map((p) => p.t)))}Z`} fill={s.color} opacity="0.12" />}
            <path d={path(s)} fill="none" stroke={s.color} strokeWidth="1.5" strokeDasharray={s.dash ? "4 3" : undefined} />
            {s.points.filter((p) => p.v != null).length < 40 && s.points.map((p, k) => p.v != null && <circle key={k} cx={X(p.t)} cy={Y(p.v)} r="2" fill={s.color} />)}
          </g>
        ))}
      </svg>
      <Legend items={[...series.map((s) => ({ name: s.name, color: s.color, dash: s.dash })), ...(band ? [{ name: band.name, color: "rgba(115,191,105,.5)" }] : []),
        ...thresholds.map((m) => ({ name: m.name, color: m.color, dash: true })), ...gaps.map((g) => ({ name: g.name, color: G.orange, hatch: true }))]} />
    </div>
  );
}

/** Grouped vertical bars per category. */
export function Bars({ categories, series, height = 200 }: { categories: string[]; series: { name: string; color: string; values: number[] }[]; height?: number }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  if (!categories.length) return <div ref={ref} className="grid place-items-center text-sm text-muted-foreground" style={{ height }}>No data</div>;
  const max = Math.max(1, ...series.flatMap((s) => s.values)) * 1.1;
  const L = 32, B = 20, T = 6, iw = Math.max(w - L - 8, 10), ih = height - T - B, cw = iw / categories.length, bw = Math.min(28, (cw * 0.7) / series.length);
  const Y = (v: number) => T + ih - (v / max) * ih;
  const yt = [...new Set([0, max / 2, max].map((v) => Math.round(v)))];
  return (
    <div ref={ref}>
      <svg width={w} height={height} className="block">
        {yt.map((v) => <g key={v}><line x1={L} x2={L + iw} y1={Y(v)} y2={Y(v)} stroke={G.grid} /><text x={L - 6} y={Y(v) + 4} textAnchor="end" fontSize="12" fill={G.dim} className="font-mono">{v}</text></g>)}
        {categories.map((c, i) => (
          <g key={c}>
            {series.map((s, j) => (
              <rect key={s.name} x={L + i * cw + (cw - bw * series.length) / 2 + j * bw} width={bw - 1} y={Y(s.values[i])} height={T + ih - Y(s.values[i])} fill={s.color} fillOpacity=".8" />
            ))}
            {(categories.length <= 12 || i % Math.ceil(categories.length / 12) === 0) &&
              <text x={L + i * cw + cw / 2} y={height - 4} textAnchor="middle" fontSize="12" fill={G.dim} className="font-mono">{c}</text>}
          </g>
        ))}
      </svg>
      <Legend items={series} />
    </div>
  );
}

export function Legend({ items }: { items: { name: string; color: string; dash?: boolean; hatch?: boolean }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-xs">
      {items.map((i) => (
        <span key={i.name} className="inline-flex items-center gap-1.5">
          <span className={cn("inline-block h-1 w-3.5 rounded-[1px]", i.hatch && "hatch h-2")}
            style={i.hatch ? undefined : i.dash ? { backgroundImage: `repeating-linear-gradient(90deg, ${i.color} 0 4px, transparent 4px 6px)` } : { background: i.color }} />
          {i.name}
        </span>
      ))}
    </div>
  );
}

/** Horizontal bar gauge cell (Grafana "bar gauge" basic mode). */
export function Gauge({ value, max = 1, color }: { value: number; max?: number; color: string }) {
  return (
    <span className="block h-2 w-full bg-muted"><span className="block h-full" style={{ width: `${Math.min(value / max, 1) * 100}%`, background: color }} /></span>
  );
}

const fmtNum = (v: number) => (Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(1)}k` : Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(1));
