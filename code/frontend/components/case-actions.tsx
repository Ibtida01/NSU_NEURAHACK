"use client";
// Acknowledge / escalate / close / note. Each click writes one audit row on the backend.
import { useState } from "react";
import { toast } from "sonner";
import { api, type Case } from "@/lib/api";
import { useApp } from "./app-state";

const RESOLUTIONS = ["leak_repaired", "no_leak_found", "data_issue", "meter_fault", "referred"];
const ESCALATIONS = ["needs_repair_crew", "access_blocked", "larger_than_expected", "other"];

export function CaseActions({ c, onDone }: { c: Case; onDone?: () => void }) {
  const { actor, refresh, snapshot } = useApp();
  const [mode, setMode] = useState<null | "escalate" | "close" | "note">(null);
  const [code, setCode] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async (action: string, extra: Record<string, unknown> = {}) => {
    setBusy(true);
    try {
      await api(`/cases/${c.case_id}/transition`, { json: { action, actor, ...extra } });
      toast.success(`${c.case_id}: ${action}`);
      setMode(null); setCode(""); setNote("");
      await refresh();
      onDone?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const disabled = busy || !!snapshot?.read_only;
  const btn = "rounded-lg border px-4 py-2 text-sm hover:bg-secondary disabled:opacity-40";
  return (
    <div className="flex flex-col items-end gap-3">
      <div className="flex flex-wrap justify-end gap-2">
        {c.status === "assigned" && <button className={btn} disabled={disabled} onClick={() => send("acknowledge")}>Acknowledge</button>}
        {c.status !== "closed" && <button className={btn} disabled={disabled} onClick={() => setMode("escalate")}>Escalate…</button>}
        {c.status !== "closed" && <button className={btn} disabled={disabled} onClick={() => setMode("close")}>Close…</button>}
        {c.status === "closed" && <button className={btn} disabled={disabled} onClick={() => send("reopen")}>Reopen</button>}
        <button className={btn} disabled={disabled} onClick={() => setMode("note")}>Add note</button>
      </div>
      {mode && (
        <form className="flex w-full max-w-md flex-col gap-2 rounded-xl border bg-card p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (mode === "close") send("close", { resolution_code: code, note: note || undefined });
            else if (mode === "escalate") send("escalate", { note: `${code}${note ? `: ${note}` : ""}` });
            else send("note", { note });
          }}>
          {mode !== "note" && (
            <select required value={code} onChange={(e) => setCode(e.target.value)} className="rounded-lg border bg-secondary px-2 py-2 text-sm">
              <option value="">{mode === "close" ? "Resolution…" : "Reason…"}</option>
              {(mode === "close" ? RESOLUTIONS : ESCALATIONS).map((r) => <option key={r} value={r}>{r.replace(/_/g, " ")}</option>)}
            </select>
          )}
          <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} required={mode === "note"}
            placeholder="Notes" rows={2} className="rounded-lg border bg-secondary px-3 py-2 text-sm" />
          <div className="flex justify-end gap-2">
            <button type="button" className={btn} onClick={() => setMode(null)}>Cancel</button>
            <button type="submit" disabled={disabled} className="rounded-lg bg-foreground px-4 py-2 text-sm font-semibold text-background disabled:opacity-40">
              {mode === "close" ? "Close case" : mode === "escalate" ? "Escalate" : "Save note"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
