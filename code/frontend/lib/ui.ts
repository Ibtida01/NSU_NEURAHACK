// Display helpers only. Severity comes from fields the ML layer returns; nothing is computed here.
import type { Feed, QueueItem } from "./api";

export type Tone = "red" | "yellow" | "green" | "neutral";

export const TONE: Record<Tone, { card: string; text: string; sub: string }> = {
  red: { card: "border-red-500/50 bg-red-950/40", text: "text-red-300", sub: "text-red-300/80" },
  yellow: { card: "border-amber-500/50 bg-amber-950/40", text: "text-amber-300", sub: "text-amber-300/80" },
  green: { card: "border-emerald-500/50 bg-emerald-950/40", text: "text-emerald-300", sub: "text-emerald-300/80" },
  neutral: { card: "border-border bg-card", text: "text-foreground", sub: "text-muted-foreground" },
};

// Map: vivid, mutually distinct hues on a grey basemap. Neutral is cyan (not grey) so it never blends into the map.
export const MAP_COLOR: Record<Tone, string> = { red: "#ff3b5c", yellow: "#ffb020", green: "#22e07a", neutral: "#22d3ee" };
export const SITE_COLOR = "#e879f9";
export const REPORT_COLOR = "#ff8a3d";

export const ROLE_COLOR: Record<string, string> = {
  temporal: "bg-blue-500", hydraulic: "bg-teal-500", reports: "bg-orange-500", impact: "bg-violet-400",
};
export const ROLE_LABEL: Record<string, string> = {
  temporal: "Night flow", hydraulic: "Pressure & work orders", reports: "Citizen reports", impact: "Impact",
};

export const feedDegraded = (f: Feed | null | undefined) => !!f && f.feed_status !== "live";

/** red = needs human review, yellow = degraded data or medium/low confidence, neutral otherwise. */
export function itemTone(i: QueueItem): Tone {
  if (i.review_required) return "red";
  if (feedDegraded(i.feed) || i.role_gaps.length || i.confidence < 0.75) return "yellow";
  return "neutral";
}

export function confidenceBand(c: number) {
  return c >= 0.75 ? "High" : c >= 0.45 ? "Medium" : "Low";
}

export function itemStatus(i: QueueItem): string {
  if (i.review_required) return "Review required";
  return confidenceBand(i.confidence);
}

export function itemSubStatus(i: QueueItem): string {
  const parts: string[] = [];
  if (i.feed && i.feed.feed_status !== "live") parts.push(`Pressure ${i.feed.feed_status}`);
  if (i.rank_frozen_at) parts.push(`rank frozen ${bdt(i.rank_frozen_at)}`);
  if (i.role_gaps.length) parts.push(`${Object.keys(i.agreement ?? {}).length - i.role_gaps.length} of ${Object.keys(i.agreement ?? {}).length || 4} roles`);
  if (!parts.length) parts.push(i.case_id ? `Case ${i.case_id}` : "unassigned");
  return parts.join(" · ");
}

export const label = (snake: string) => snake.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Time in Bangladesh (UTC+6). */
export function bdt(iso?: string | null, withDate = false) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-GB", {
    timeZone: "Asia/Dhaka", hour: "2-digit", minute: "2-digit", hour12: false,
    ...(withDate ? { day: "2-digit", month: "short" } : {}),
  });
}
