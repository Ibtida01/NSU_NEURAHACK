"use client";
// One shared poll of the backend for every page: queue snapshot, DMAs, crews, cases.
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, type Case, type Crew, type Dma, type Snapshot } from "@/lib/api";

export type Role = "coordinator" | "crew" | "analyst";
export const ROLES: Record<Role, { label: string; user: string }> = {
  coordinator: { label: "Coordinator", user: "OPS-01" },
  crew: { label: "Crew lead", user: "CREW-N1" },
  analyst: { label: "NRW analyst", user: "NRW-01" },
};

export type Filters = { ward: string; status: string; confidence: string };
/** One point per poll: the stat sparklines show what the operator has seen this session (real values, no history invented). */
export type Tick = { open: number; review: number; stale: number; free: number; nrw: number };
export const RANGES = { "Last 24 hours": 86400e3, "Last 7 days": 7 * 86400e3, "Last 30 days": 30 * 86400e3 } as const;
export const REFRESH = { Off: 0, "5s": 5000, "30s": 30000, "1m": 60000 } as const;

type State = {
  snapshot: Snapshot | null; dmas: Record<string, Dma>; crews: Crew[]; cases: Case[];
  error: string | null; lastOk: Date | null; refresh: () => Promise<void>;
  role: Role; setRole: (r: Role) => void; actor: string;
  range: keyof typeof RANGES; setRange: (r: keyof typeof RANGES) => void;
  every: keyof typeof REFRESH; setEvery: (r: keyof typeof REFRESH) => void;
  filters: Filters; setFilters: (f: Filters) => void;
  selected: string | null; setSelected: (id: string | null) => void;
  history: Tick[];
};

const Ctx = createContext<State | null>(null);

export function AppState({ children }: { children: React.ReactNode }) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [dmas, setDmas] = useState<Record<string, Dma>>({});
  const [crews, setCrews] = useState<Crew[]>([]);
  const [cases, setCases] = useState<Case[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [lastOk, setLastOk] = useState<Date | null>(null);
  const [role, setRoleState] = useState<Role>("coordinator");
  const [range, setRange] = useState<keyof typeof RANGES>("Last 7 days");
  const [every, setEvery] = useState<keyof typeof REFRESH>("30s");
  const [filters, setFilters] = useState<Filters>({ ward: "All", status: "All", confidence: "All" });
  const [selected, setSelected] = useState<string | null>(null);
  const [history, setHistory] = useState<Tick[]>([]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("role") as Role | null;
      if (saved && saved in ROLES) setRoleState(saved);
    } catch {}
  }, []);
  const setRole = (r: Role) => {
    setRoleState(r);
    try { localStorage.setItem("role", r); } catch {}
  };

  const refresh = useCallback(async () => {
    try {
      const s=await api<Snapshot>("/queue");
      setSnapshot(s);
      if(s.read_only){setError("Read-only stale snapshot; database unavailable"); return;}
      const [d, cr] = await Promise.all([api<Dma[]>("/dmas"), api<Crew[]>("/crews")]);
      const cs = await api<Case[]>("/cases");
      setSnapshot(s);
      setDmas(Object.fromEntries(d.map((x) => [x.dma_id, x])));
      setCrews(cr);
      setCases(cs);
      setHistory((h) => [...h.slice(-59), {
        open: cs.filter((c) => c.status !== "closed").length,
        review: s.items.filter((i) => i.review_required).length,
        stale: s.items.filter((i) => i.degraded || (i.feed && i.feed.feed_status !== "live")).length,
        free: cr.filter((c) => c.status === "available" && c.active_jobs < c.max_jobs_per_shift).length,
        nrw: s.items.reduce((a, i) => a + (i.impact?.apparent_loss_kl_day ?? 0), 0),
      }]);
      setError(null);
      setLastOk(new Date());
    } catch (e) {
      setError((e as Error).message); // keep showing the last good data
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!REFRESH[every]) return;
    const t = setInterval(refresh, REFRESH[every]);
    return () => clearInterval(t);
  }, [refresh, every]);

  return (
    <Ctx.Provider value={{ snapshot, dmas, crews, cases, error, lastOk, refresh, role, setRole, actor: ROLES[role].user,
      range, setRange, every, setEvery, filters, setFilters, selected, setSelected, history }}>
      {children}
    </Ctx.Provider>
  );
}

export function useApp() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppState");
  return v;
}
