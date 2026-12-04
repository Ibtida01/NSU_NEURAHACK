"use client";
// Floating ops panel: ingest scenario batches one at a time, simulate failures, reset.
import { useState } from "react";
import { toast } from "sonner";
import { api, type Batch, type Health } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useApp } from "./app-state";

export function OpsControls() {
  const { refresh, snapshot } = useApp();
  const [open, setOpen] = useState(false);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [dbDown, setDbDown] = useState(false);
  const [entity,setEntity]=useState("dma_metrics");
  const [file,setFile]=useState<File|null>(null);
  const [clock,setClock]=useState("2025-12-02T01:00:00Z");

  const load = async () => {
    try {
      const [b, h] = await Promise.all([api<Batch[]>("/batches"), api<Health>("/health")]);
      setBatches(b);
      setHealth(h);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.success(ok);
      await Promise.all([refresh(), load()]);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const reportsDown = health?.roles.reports?.status === "down" && health.roles.reports.reason === "disabled by operator";
  const fusionDown = !!health?.fusion_forced_failure;
  const dbIsDown = dbDown || !!snapshot?.read_only;

  if (!open) {
    return (
      <button onClick={() => { setOpen(true); load(); }}
        className="fixed right-4 bottom-4 z-40 rounded-[2px] border bg-secondary px-3 py-1.5 text-[13px] hover:border-foreground/30">
        Ops controls ▴
      </button>
    );
  }

  const btn = "rounded-[2px] border bg-secondary px-2.5 py-1.5 text-left text-[13px] hover:border-foreground/30 disabled:opacity-50";
  return (
    <aside className="fixed right-4 bottom-4 z-40 max-h-[85vh] w-[min(380px,calc(100vw-2rem))] overflow-y-auto rounded-[2px] border bg-panel p-3">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-sm font-medium">Demo · scenario replay & failures</h2>
        <button onClick={() => setOpen(false)} className="text-xs text-link hover:underline">Hide</button>
      </div>

      <button className={btn} onClick={()=>{const t=window.prompt("Operator write token (if configured)");if(t!==null)sessionStorage.setItem("operator-token",t);}}>Set operator token</button>
      <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">Incoming data batches</h3>
      <div className="grid grid-cols-2 gap-2">
        {batches.map((b) => (
          <button key={b.batch_id} disabled={busy !== null} title={`${b.name}: ${b.expect}`}
            onClick={() => run(b.batch_id, () => api(`/batches/${b.batch_id}/ingest`, { method: "POST" }),
              `Batch ${b.batch_id} ingested`)}
            className={cn(btn, b.status !== "pending" && "border-g-green/50 bg-g-green/12")}>
            <span className="font-medium">{b.batch_id === "INVALID" ? "Ingest invalid file" : b.batch_id === "FLOOD_C" ? "10k reports + outage" : b.batch_id === "MASS_INVALID" ? "5k invalid records" : b.batch_id}</span>
            <span className="block truncate text-xs text-muted-foreground">
              {b.status === "pending" ? b.name : `${b.accepted} ok · ${b.rejected} rejected`}
            </span>
          </button>
        ))}
        <button disabled={busy !== null} className={btn}
          onClick={() => run("reset", () => api("/ops/reset", { method: "POST" }), "Reset to baseline")}>
          <span className="font-medium">Reset baseline</span>
          <span className="block text-xs text-muted-foreground">Starter data only</span>
        </button>
      </div>

      <h3 className="mt-5 mb-2 text-xs uppercase text-muted-foreground">Custom scenario</h3>
      <div className="grid gap-2"><select className={btn} value={entity} onChange={e=>setEntity(e.target.value)}>{["dma_metrics","citizen_reports","pressure_events","pressure_feed_status","work_orders","work_order_update","crews","dma_master","critical_sites","landmark_gazetteer"].map(x=><option key={x}>{x}</option>)}</select><input type="file" accept=".csv,.json" onChange={e=>setFile(e.target.files?.[0]??null)} />
      <button className={btn} disabled={!file||busy!==null||dbIsDown} onClick={()=>run("upload",async()=>{const form=new FormData();form.append("file",file!);const r=await api<{accepted:number;rejected:number}>(`/ingest/${entity}`,{method:"POST",body:form});toast.info(`${r.accepted} accepted, ${r.rejected} rejected`);},"Upload processed")}>Upload scenario data</button>
      <input className={btn} value={clock} onChange={e=>setClock(e.target.value)} aria-label="UTC replay timestamp"/><button className={btn} disabled={busy!==null||dbIsDown} onClick={()=>run("clock",()=>api("/ops/clock",{json:{as_of:clock}}),"Replay clock advanced")}>Advance replay clock (UTC)</button></div>
      <h3 className="mt-5 mb-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">Simulate failure</h3>
      <div className="grid gap-2">
        <Toggle on={reportsDown} label="Reports role down" busy={busy}
          onClick={() => run("reports", () => api("/ops/roles/reports", { json: { enabled: reportsDown } }),
            reportsDown ? "Reports role restored" : "Reports role disabled")} />
        <Toggle on={fusionDown} label="Model unavailable (fusion)" busy={busy}
          onClick={() => run("fusion", () => api("/ops/fusion", { json: { enabled: fusionDown } }),
            fusionDown ? "Fusion restored" : "Fusion disabled · fallback active")} />
        <Toggle on={dbIsDown} label="Database down" busy={busy}
          onClick={() => run("db", async () => { await api("/ops/db", { json: { enabled: dbIsDown } }); setDbDown(!dbIsDown); },
            dbIsDown ? "Database restored" : "Database down · read-only")} />
      </div>
      <p className="mt-4 text-xs text-muted-foreground">
        Mode: <span className="font-mono">{health?.ranker_mode ?? "…"}</span> · models: <span className="font-mono">{health?.model_package ?? "…"}</span>
      </p>
    </aside>
  );
}

function Toggle({ on, label, onClick, busy }: { on: boolean; label: string; onClick: () => void; busy: string | null }) {
  return (
    <button onClick={onClick} disabled={busy !== null} aria-pressed={on}
      className={cn("flex items-center justify-between rounded-[2px] border bg-secondary px-2.5 py-1.5 text-[13px] hover:border-foreground/30 disabled:opacity-50",
        on && "border-g-red/60 bg-g-red/15 text-g-red")}>
      {label}<span className="text-xs">{on ? "ON · click to restore" : "off"}</span>
    </button>
  );
}
