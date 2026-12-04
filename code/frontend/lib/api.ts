// Typed client for the FastAPI backend. Shapes mirror docs/INTERFACE.md.

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Display shape: the engine sends it directly; plug-in contract evidence is normalized by the backend.
export type Evidence = { role: string | null; code: string; text: string; value: number | string | null; direction?: string | null; fields: string[]; baseline?: number | null; delta?: number | null };
export type Factor = { role: string; name: string; value: string; points: number; status?: string; score?: number | null; confidence?: number; weight?: number; contribution?: number | null };
/** Engine numbers behind one rank (DMA page "how it was combined"). */
export type Reasoning = { priority: number; confidence: number };
export type SuggestedCrew = { crew_id: string; crew_name: string; crew_type: string; capacity_left_after?: number };
export type Feed = { sensor_id: string; dma_id: string; feed_status: "live" | "stale" | "offline"; last_live_at: string };

export type QueueItem = {
  rank: number; previous_rank: number | null; dma_id: string;
  priority_score: number; confidence: number; review_required: boolean; review_reasons?: string[];
  patterns?: string[]; factors: Factor[]; agreement?: Record<string, string>;
  next_step?: string; next_step_crew_type?: string;
  alternatives?: { explanation: string; status: string; reason: string; plausibility?: number }[];
  caveats?: string[]; evidence?: Evidence[];
  impact?: { apparent_loss_kl_day?: number; nrw_kl_day_low?: number; nrw_kl_day_high?: number; population?: number; critical_site_ids?: string[]; critical_sites?: { name: string; site_type?: string }[] };
  rank_frozen_at?: string | null; alert_bn?: string; alert_en?: string; summary?: string; rule_fired?: string;
  case_id: string | null; feed: Feed | null; role_gaps: string[];
  confidence_capped_from?: number; alert_source?: string;
  confidence_label?: string; degraded?: boolean; decision?: string; decision_label?: string; alert_banglish?: string;
  human_decisions?: string[]; policy_trace?: { rule: string; reason: string }[]; reasoning?: Reasoning; suggested_crew?: SuggestedCrew | null; crew_note?: string;
};

export type RoleInfo = { status: "up" | "degraded" | "down" | "unknown"; reason?: string; ms?: number; version?: string; signals?: number };
/** One role's output for one DMA (GET /dma/{id} -> signals). role_status: engine's ok/degraded/missing/error/disabled. */
export type RoleSignal = { status: RoleInfo["status"]; role_status?: string; reason?: string; version?: string; score: number | null; confidence: number | null; patterns: string[]; evidence: Evidence[]; caveats?: string[] };

export type Snapshot = {
  ranked_at: string; as_of: string; reason: string; ranker_mode: "fusion" | "fallback" | "last_snapshot";
  model_package: string; model_version?: string; policy_version: string; system_caveats?: string[]; roles: Record<string, RoleInfo>; role_gaps: string[];
  global_ingest_status: "ok" | "degraded" | "down"; items: QueueItem[]; read_only?: boolean; revision?: number;
};

export type Case = {
  case_id: string; dma_id: string; type: string; status: "open" | "assigned" | "in_progress" | "closed" | "escalated";
  priority_hint: string | null; opened_at: string; sla_hours_remaining: number | null; assignee_role: string | null;
  owner: string | null; assigned_crew: string | null; next_step: string | null; closed_at: string | null;
  resolution_code: string | null; notes: string | null; updated_at: string;
};
export type AuditRow = { id: number; case_id: string; ts: string; actor: string; action: string; from_status: string | null; to_status: string | null; details: Record<string, unknown> };
export type Crew = { crew_id: string; crew_name: string; crew_type: string; assignee_role: string; shift: string; shift_start: string; shift_end: string; status: "available" | "busy" | "off_shift"; max_jobs_per_shift: number; active_jobs: number };
export type Dma = { dma_id: string; name: string; zone_code: string; population_est?: number; centroid_lat: number; centroid_lon: number };
export type FalsePositive = { dma_id: string; cause: string; actor: string; notes?: string; pattern?: string; ts: string };
export type Metric = { dma_id: string; ts: string; metered_consumption_kl: number; night_flow_kl_h: number; inflow_kl?: number; data_quality_flags: string[]; is_generated: boolean };
export type Report = { report_id: string; ts: string; channel: string; text: string; language: string; duplicate_of?: string; duplicate_reason?: string; cluster_index?: number };
export type PressureEvent = { event_id: string; ts_start: string; ts_end?: string | null; severity: string; pressure_kpa: number; sensor_id: string };

export type DmaDetail = {
  dma: Dma; metrics: Metric[]; feeds: Feed[];
  latest_reading: (Metric & { observed_at: string; flags_applied_at: string | null }) | null; reports: Report[]; cases: Case[];
  critical_sites: { site_id: string; name: string; site_type: string }[];
  queue_item: QueueItem | null; signals: Record<string, RoleSignal>;
  pressure_events: PressureEvent[]; night_flow_baseline: { median: number; sigma?: number; threshold?: number } | null; report_page?: {total:number;revision:number;offset:number;limit:number} | null;
};
export type Batch = { batch_id: string; name: string; expect: string; status: string; ingested_at: string | null; accepted: number | null; rejected: number | null; changes: unknown[] | null };
export type Health = { status: string; database: string; model_package: string; model_version?: string; engine?: string; ranker_mode: string; policy_version: string; last_ranked_at: string; as_of: string; roles: Record<string, RoleInfo>; fusion_forced_failure: boolean };

export class ApiError extends Error {}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  let res: Response;
  const method=init?.method ?? (init?.json !== undefined ? "POST" : "GET");
  const headers=new Headers(init?.headers);
  if(init?.json!==undefined) headers.set("Content-Type","application/json");
  if(method!=="GET" && typeof window!=="undefined"){const token=sessionStorage.getItem("operator-token");if(token) headers.set("X-Operator-Token",token);}
  try {
    res = await fetch(`${API}${path}`, {
      ...init,
      method,
      headers,
      body: init?.json !== undefined ? JSON.stringify(init.json) : init?.body,
      cache: "no-store",
    });
  } catch {
    throw new ApiError("Backend unreachable");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`;
    throw new ApiError(detail);
  }
  return res.json();
}
