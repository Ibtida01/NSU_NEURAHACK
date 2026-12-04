// Display helpers only. Severity comes from fields the ML layer returns; nothing is computed here.
import type { Feed, QueueItem } from "./api";

export type Tone = "red" | "yellow" | "green" | "neutral";

export const TONE: Record<Tone, { card: string; text: string; sub: string }> = {
  red: { card: "border-g-red/40 bg-g-red/12", text: "text-g-red", sub: "text-foreground/80" },
  yellow: { card: "border-g-orange/40 bg-g-orange/12", text: "text-g-orange", sub: "text-foreground/80" },
  green: { card: "border-g-green/40 bg-g-green/12", text: "text-g-green", sub: "text-foreground/80" },
  neutral: { card: "border-border bg-card", text: "text-foreground", sub: "text-muted-foreground" },
};

/** Grafana palette (hex, for SVG/Leaflet). */
export const G = { green: "#73BF69", yellow: "#FADE2A", orange: "#FF9830", red: "#F2495C", blue: "#5794F2", purple: "#B877D9", text: "#CCCCDC", dim: "rgba(204,204,220,0.65)", grid: "rgba(204,204,220,0.08)" };
// Map follows queue tone: red review, orange degraded, green fine; blue = not in queue.
export const MAP_COLOR: Record<Tone, string> = { red: G.red, yellow: G.orange, green: G.green, neutral: G.blue };
export const SITE_COLOR = G.purple;
export const REPORT_COLOR = G.yellow;

/** Threshold colour for a 0..1 confidence (Grafana-style steps). */
export const confColor = (c: number) => (c >= 0.75 ? G.green : c >= 0.45 ? G.yellow : G.red);
/** Threshold colour for priority 0..100. */
export const prioColor = (p: number) => (p >= 60 ? G.red : p >= 30 ? G.orange : p >= 15 ? G.yellow : G.green);

export const ROLE_COLOR: Record<string, string> = {
  temporal: "bg-g-blue", hydraulic: "bg-g-green", reports: "bg-g-yellow", impact: "bg-g-purple",
};
export const ROLE_LABEL: Record<string, string> = {
  temporal: "Night flow", hydraulic: "Pressure & work orders", reports: "Citizen reports", impact: "Impact",
};

export const feedDegraded = (f: Feed | null | undefined) => !!f && f.feed_status !== "live";

/** red = needs human review, yellow = degraded data or medium/low confidence, neutral otherwise. */
export function itemTone(i: QueueItem): Tone {
  if (i.degraded) return "yellow";
  if (i.priority_score>=60) return "red";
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
  if (i.degraded) parts.push("Degraded evidence");
  if (i.feed && i.feed.feed_status !== "live") parts.push(`Pressure ${i.feed.feed_status}`);
  if (i.rank_frozen_at) parts.push(`rank frozen ${bdt(i.rank_frozen_at)}`);
  if (i.role_gaps.length) parts.push(`${Object.keys(i.agreement ?? {}).length - i.role_gaps.length} of ${Object.keys(i.agreement ?? {}).length || 4} roles`);
  if (!parts.length) parts.push(i.case_id ? `Case ${i.case_id}` : "unassigned");
  return parts.join(" · ");
}

/** Replace raw ISO timestamps inside model text with "01 Dec, 16:14 BST" (date-only → "29 Nov"). */
export function fmtTimes(text?: string | null): string {
  if (!text) return "";
  return text
    .replace(/\b(\d+(?:\.\d+)?) ([a-z]+)\(s\)/g, (_, n, w) => `${n} ${Number(n) === 1 ? w : w + "s"}`)  // "1 report(s)" -> "1 report"
    .replace(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?/g, (m) => `${bdt(/Z|[+-]\d{2}:?\d{2}$/.test(m) ? m : m + "Z", true)} BST`)
    .replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (m) => new Date(`${m}T00:00:00Z`).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" }));
}

/** Unique caveat sentences, one per bullet, timestamps formatted. Drops "human review required" (the headline says it). */
export function caveatList(caveats: string[] = []): string[] {
  const seen = new Set<string>(), out: string[] = [];
  for (const c of caveats) {
    for (let s of fmtTimes(c).split(/\.\s+(?=[A-Z])/)) {
      s = s.trim().replace(/[.;\s]+$/, "").replace(/[;,]\s*human review required$/i, "").replace(/;\s+/g, ", ");
      if (!s) continue;
      s = s[0].toUpperCase() + s.slice(1);
      const k = s.toLowerCase().replace(/[^a-z0-9]/g, "");
      if (seen.has(k) || k === "humanreviewrequired") continue;
      seen.add(k);
      out.push(`${s}.`);
    }
  }
  return out;
}

/** Queue "pattern" text. A DMA with an open case but no model signal reads as a work order, not "no signal". */
export function patternText(i: QueueItem, hasCase: boolean): string {
  if (i.decision === "no_action" && hasCase) return "Open work order · no flow signal";
  return i.decision_label ?? label(i.patterns?.[0] ?? "—");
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
