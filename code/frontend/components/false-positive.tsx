"use client";
// Analyst: log a false positive with its actual cause (feeds the ML team's review; never changes the rank directly).
import { useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { label } from "@/lib/ui";
import { useApp } from "./app-state";

const FP_CAUSES = ["billing_batch", "demand_surge", "viral_repetition", "sensor_fault", "ambiguous_location", "other"];

export function FalsePositiveForm({ dmaId, pattern }: { dmaId: string; pattern?: string }) {
  const { actor } = useApp();
  const [open, setOpen] = useState(false);
  const [cause, setCause] = useState("");
  const [notes, setNotes] = useState("");
  if (!open) return <button onClick={() => setOpen(true)} className="rounded-lg border px-4 py-2 text-sm hover:bg-secondary">Mark false positive…</button>;
  return (
    <form className="flex w-full max-w-md flex-col gap-2 rounded-xl border bg-card p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api("/false-positives", { json: { dma_id: dmaId, cause, notes, actor, pattern } });
          toast.success("False positive logged");
          setOpen(false); setCause(""); setNotes("");
        } catch (err) {
          toast.error((err as Error).message);
        }
      }}>
      <select required value={cause} onChange={(e) => setCause(e.target.value)} className="rounded-lg border bg-secondary px-2 py-2 text-sm">
        <option value="">Actual cause…</option>
        {FP_CAUSES.map((c) => <option key={c} value={c}>{label(c)}</option>)}
      </select>
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} rows={2} placeholder="Notes"
        className="rounded-lg border bg-secondary px-3 py-2 text-sm" />
      <div className="flex justify-end gap-2">
        <button type="button" onClick={() => setOpen(false)} className="rounded-lg border px-4 py-2 text-sm">Cancel</button>
        <button type="submit" className="rounded-lg bg-foreground px-4 py-2 text-sm font-semibold text-background">Log false positive</button>
      </div>
    </form>
  );
}

