"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { bdt, feedDegraded } from "@/lib/ui";
import { ROLES, useApp, type Role } from "./app-state";

const NAV = [
  { href: "/", label: "Command Center" },
  { href: "/map", label: "Map" },
  { href: "/health", label: "System Health" },
];

export function TopBar() {
  const { snapshot, role, setRole, error, lastOk } = useApp();
  const path = usePathname();
  const degraded = snapshot?.items.filter((i) => feedDegraded(i.feed)).length ?? 0;
  const fallback = snapshot && snapshot.ranker_mode !== "fusion";

  return (
    <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 md:px-8">
        <Link href="/" className="text-lg font-semibold tracking-tight">NRW Command</Link>
        <nav className="flex gap-1">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href}
              className={cn("rounded-lg px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground",
                (n.href === "/" ? path === "/" || path.startsWith("/dma") : path.startsWith(n.href)) && "bg-secondary text-foreground")}>
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-3 text-sm">
          {fallback && (
            <span className="rounded-lg border border-red-500/60 bg-red-950/50 px-3 py-1 text-red-300">
              Fallback ranker · review everything
            </span>
          )}
          {(degraded > 0 || snapshot?.global_ingest_status === "degraded") && (
            <span className="rounded-lg border border-amber-500/60 bg-amber-950/50 px-3 py-1 text-amber-300">
              Pressure feed degraded{degraded ? ` · ${degraded} DMA${degraded > 1 ? "s" : ""}` : ""}
            </span>
          )}
          <span className="font-mono text-muted-foreground" title={`Simulated clock (as_of). UTC ${snapshot?.as_of ?? ""}`}>
            {snapshot ? `${bdt(snapshot.as_of, true)} BST` : "--:--"}
          </span>
          <Link href="/about" className="text-blue-300 underline underline-offset-4 hover:text-blue-200">Methodology &amp; data note</Link>
          <label className="flex items-center gap-2 text-muted-foreground">
            <span className="sr-only">Role</span>
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}
              className="rounded-lg border bg-secondary px-2 py-1 text-foreground">
              {Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v.label} · {v.user}</option>)}
            </select>
          </label>
        </div>
      </div>
      {error && (
        <div role="alert" className="border-t border-red-500/40 bg-red-950/60 px-4 py-2 text-center text-sm text-red-200">
          {error}. Showing last data{lastOk ? ` from ${lastOk.toLocaleTimeString("en-GB")}` : ""} · actions may fail. Retrying every 5 s.
        </div>
      )}
      {snapshot?.read_only && !error && (
        <div role="alert" className="border-t border-amber-500/40 bg-amber-950/60 px-4 py-2 text-center text-sm text-amber-200">
          Database unavailable · read-only mode: queue served from cached snapshot, case actions disabled.
        </div>
      )}
    </header>
  );
}
