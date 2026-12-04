"use client";
// Grafana-style chrome: breadcrumb + time range + refresh, tabs, template-variable row (Command Center only).
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { cn } from "@/lib/utils";
import { bdt, feedDegraded } from "@/lib/ui";
import { RANGES, REFRESH, ROLES, useApp, type Role } from "./app-state";

const TABS = [
  { href: "/", label: "Command Center" },
  { href: "/health", label: "System Health" },
];

const ctl = "h-8 rounded-[2px] border bg-secondary px-2 text-[13px] text-foreground hover:border-foreground/30";

export function TopBar() {
  const { snapshot, role, setRole, error, lastOk, range, setRange, every, setEvery, refresh, dmas, filters, setFilters } = useApp();
  const path = usePathname();
  const [spin, setSpin] = useState(false);
  const page = path.startsWith("/health") ? "System Health" : path.startsWith("/dma") ? `Case ${path.split("/")[2]}` : path.startsWith("/about") ? "Methodology" : "Command Center";
  const degraded = snapshot?.items.filter((i) => feedDegraded(i.feed)).length ?? 0;
  const zones = [...new Set(Object.values(dmas).map((d) => d.zone_code))].sort();

  return (
    <header className="sticky top-0 z-30 bg-background">
      <div className="flex h-12 items-center gap-3 border-b px-4">
        <nav className="flex min-w-0 items-center gap-2 text-sm" aria-label="Breadcrumb">
          <Link href="/" className="font-medium text-foreground">NRW Command</Link>
          <span className="text-muted-foreground">›</span>
          <span className="truncate text-muted-foreground">{page}</span>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {snapshot && snapshot.ranker_mode !== "fusion" && <span className="rounded-[2px] bg-g-red px-2 py-1 text-xs font-medium text-black">Fallback ranker</span>}
          {(degraded > 0 || snapshot?.global_ingest_status === "degraded") && <span className="rounded-[2px] bg-g-orange px-2 py-1 text-xs font-medium text-black">Feed degraded{degraded ? ` · ${degraded}` : ""}</span>}
          <span className="hidden font-mono text-xs text-muted-foreground lg:inline" title="Simulated clock (as_of)">{snapshot ? `${bdt(snapshot.as_of, true)} BST` : "--:--"}</span>
          <label className="sr-only" htmlFor="range">Time range</label>
          <select id="range" value={range} onChange={(e) => setRange(e.target.value as keyof typeof RANGES)} className={ctl}>
            {Object.keys(RANGES).map((r) => <option key={r}>{r}</option>)}
          </select>
          <div className="flex">
            <button className={cn(ctl, "rounded-r-none")} aria-label="Refresh"
              onClick={async () => { setSpin(true); await refresh(); setSpin(false); }}>
              <span className={cn("inline-block", spin && "animate-spin")}>⟳</span> Refresh
            </button>
            <select aria-label="Auto refresh" value={every} onChange={(e) => setEvery(e.target.value as keyof typeof REFRESH)} className={cn(ctl, "rounded-l-none border-l-0")}>
              {Object.keys(REFRESH).map((r) => <option key={r}>{r}</option>)}
            </select>
          </div>
          <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)} className={ctl}>
            {Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v.label} · {v.user}</option>)}
          </select>
          <Link href="/about" aria-label="Methodology and data note" title="Methodology & data note"
            className="grid size-8 place-items-center rounded-[2px] text-muted-foreground hover:bg-secondary hover:text-foreground">?</Link>
        </div>
      </div>
      <div className="flex items-end gap-1 border-b px-4">
        {TABS.map((t) => {
          const active = t.href === "/" ? path === "/" || path.startsWith("/dma") : path.startsWith(t.href);
          return (
            <Link key={t.href} href={t.href}
              className={cn("border-b-2 px-3 py-2 text-sm", active ? "border-g-orange text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
              {t.label}
            </Link>
          );
        })}
      </div>
      {path === "/" && (
        <div className="flex flex-wrap items-center gap-2 px-4 py-2">
          <Variable name="Ward" value={filters.ward} options={["All", ...zones]} onChange={(ward) => setFilters({ ...filters, ward })} />
          <Variable name="Status" value={filters.status} options={["All", "Review required", "Stale feed", "OK"]} onChange={(status) => setFilters({ ...filters, status })} />
          <Variable name="Confidence" value={filters.confidence} options={["All", "High", "Medium", "Low"]} onChange={(confidence) => setFilters({ ...filters, confidence })} />
        </div>
      )}
      {error && (
        <div role="alert" className="bg-g-red px-4 py-1.5 text-center text-sm font-medium text-black">
          {error}. Showing last data{lastOk ? ` from ${lastOk.toLocaleTimeString("en-GB")}` : ""}.
        </div>
      )}
      {snapshot?.read_only && !error && (
        <div role="alert" className="bg-g-orange px-4 py-1.5 text-center text-sm font-medium text-black">
          Database unavailable · read-only · queue from cached snapshot
        </div>
      )}
    </header>
  );
}

function Variable({ name, value, options, onChange }: { name: string; value: string; options: string[]; onChange: (v: string) => void }) {
  return (
    <label className="flex h-7 items-stretch text-[13px]">
      <span className="grid place-items-center rounded-l-[2px] border bg-secondary px-2 text-muted-foreground">{name}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="w-auto rounded-r-[2px] border border-l-0 bg-canvas pl-2 pr-1 text-foreground">
        {options.map((o) => <option key={o}>{o}</option>)}
      </select>
    </label>
  );
}
