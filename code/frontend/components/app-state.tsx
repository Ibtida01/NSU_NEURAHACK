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

type State = {
  snapshot: Snapshot | null; dmas: Record<string, Dma>; crews: Crew[]; cases: Case[];
  error: string | null; lastOk: Date | null; refresh: () => Promise<void>;
  role: Role; setRole: (r: Role) => void; actor: string;
};

const Ctx = createContext<State | null>(null);
const POLL_MS = 5000;

export function AppState({ children }: { children: React.ReactNode }) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [dmas, setDmas] = useState<Record<string, Dma>>({});
  const [crews, setCrews] = useState<Crew[]>([]);
  const [cases, setCases] = useState<Case[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [lastOk, setLastOk] = useState<Date | null>(null);
  const [role, setRoleState] = useState<Role>("coordinator");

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
      const [s, d, cr] = await Promise.all([api<Snapshot>("/queue"), api<Dma[]>("/dmas"), api<Crew[]>("/crews")]);
      setSnapshot(s);
      setDmas(Object.fromEntries(d.map((x) => [x.dma_id, x])));
      setCrews(cr);
      setCases(await api<Case[]>("/cases"));
      setError(null);
      setLastOk(new Date());
    } catch (e) {
      setError((e as Error).message); // keep showing the last good data
    }
  }, []);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, POLL_MS);
    return () => clearInterval(t);
  }, [refresh]);

  return (
    <Ctx.Provider value={{ snapshot, dmas, crews, cases, error, lastOk, refresh, role, setRole, actor: ROLES[role].user }}>
      {children}
    </Ctx.Provider>
  );
}

export function useApp() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppState");
  return v;
}
