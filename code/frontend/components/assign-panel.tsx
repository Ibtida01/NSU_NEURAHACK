"use client";
// Coordinator: pick a crew and assign. Creates the case first if the DMA has none.
// Review-required items need an explicit "I reviewed the evidence" tick (no auto-dispatch).
import { useState } from "react";
import { toast } from "sonner";
import { api, type Case, type QueueItem } from "@/lib/api";
import { label } from "@/lib/ui";
import { cn } from "@/lib/utils";
import { useApp } from "./app-state";

export function AssignPanel({ item }: { item: QueueItem }) {
  const { crews, cases, actor, refresh, snapshot } = useApp();
  const existing = cases.find((c) => c.case_id === item.case_id);
  const sorted = [...crews].sort((a, b) =>
    Number(b.crew_type === item.next_step_crew_type) - Number(a.crew_type === item.next_step_crew_type) ||
    Number(b.status === "available") - Number(a.status === "available"));
  const usable = (c: (typeof crews)[number]) => c.status === "available" && c.active_jobs === 0 && c.crew_id===item.suggested_crew?.crew_id && !!snapshot && Date.parse(c.shift_start)<=Date.parse(snapshot.as_of) && Date.parse(snapshot.as_of)<Date.parse(c.shift_end);
  const suggested = crews.find((c) => c.crew_id === item.suggested_crew?.crew_id && usable(c));  // engine suggestion, human approves
  const [crewId, setCrewId] = useState<string | undefined>(suggested?.crew_id ?? sorted.find(usable)?.crew_id);
  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);

  if (existing && existing.status !== "open" && existing.status !== "escalated") {
    return (
      <p className="text-sm text-muted-foreground">
        Case <span className="font-mono">{existing.case_id}</span> is <b className="text-foreground">{label(existing.status)}</b>
        {existing.assigned_crew ? ` · ${existing.assigned_crew}` : ""}{existing.owner ? ` · owner ${existing.owner}` : ""}
      </p>
    );
  }

  const assign = async () => {
    setBusy(true);
    try {
      const caseId = existing?.case_id ?? (await api<Case>("/cases", { json: { dma_id: item.dma_id, actor } })).case_id;
      await api(`/cases/${caseId}/transition`, { json: { action: "assign", actor, crew_id: crewId, reviewed } });
      toast.success(`${caseId} assigned to ${crewId}`);
      await refresh();
    } catch (e) {
      toast.error((e as Error).message);
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {!suggested && <p className="text-xs text-g-orange">No eligible immediate crew. Verify evidence or escalate the case.</p>}
      <fieldset className="grid gap-2">
        <legend className="sr-only">Crew</legend>
        {sorted.map((c) => (
          <label key={c.crew_id} className={cn("flex items-center gap-3 text-sm", !usable(c) && "opacity-50")}>
            <input type="radio" name={`crew-${item.dma_id}`} value={c.crew_id} disabled={!usable(c)}
              checked={crewId === c.crew_id} onChange={() => setCrewId(c.crew_id)} className="accent-blue-500" />
            <span>{c.crew_name}</span>
            <span className="text-muted-foreground">
              · {c.status === "available" ? `free · ${c.max_jobs_per_shift - c.active_jobs} slot(s)` : label(c.status)}
              {c.crew_type === item.next_step_crew_type ? " · matches next step" : ""}
              {c.crew_id === suggested?.crew_id ? " · suggested" : ""}
            </span>
          </label>
        ))}
      </fieldset>
      {suggested && item.crew_note && <p className="mt-2 text-xs text-muted-foreground">{item.crew_note}</p>}
      {item.review_required && (
        <label className="mt-3 flex items-start gap-2 text-sm">
          <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} className="mt-1 accent-red-500" />
          I reviewed the evidence and caveats for this review-required item.
        </label>
      )}
      <button onClick={assign} disabled={busy || !crewId || !sorted.some(c=>c.crew_id===crewId && usable(c)) || (item.review_required && !reviewed) || !!snapshot?.read_only}
        className="mt-4 rounded-lg bg-foreground px-5 py-2 text-sm font-semibold text-background hover:opacity-90 disabled:opacity-40">
        {busy ? "Assigning…" : existing ? "Assign" : "Create case & assign"}
      </button>
    </div>
  );
}
