import { SectionLabel, ToneCard } from "@/components/bits";

// Methodology & data note. Role and data text summarised from the ML team's engine/docs/INTELLIGENCE.md and DATA_NOTE.md.

const ROLES = [
  ["Temporal", "Per-DMA median/MAD, persistent CUSUM-like shifts and a long-term reference. Billing and demand look-alikes are considered separately."],
  ["Hydraulic", "Pressure severity, event age and independent heartbeat expiry. Degraded data inhibits unsupported field recommendations."],
  ["Citizen", "Unicode normalization, Bangla/English/Banglish intent, negation, landmark and polygon mapping, bounded duplicate clustering and social evidence saturation."],
  ["Impact", "Apparent loss, population, critical sites and work-order urgency contribute to investigation priority."],
  ["Fusion", "Weighted evidence: temporal 44%, hydraulic 21%, citizen 19%, impact 16%, plus documented policy adjustments. Confidence is a separate uncalibrated index. No automatic dispatch."],
] as const;
export default function About() {
  return (
    <div className="mx-auto grid max-w-4xl gap-8">
      <div>
        <h1 className="text-3xl font-semibold">Methodology &amp; data note</h1>
        <p className="mt-2 text-muted-foreground">How NRW Command turns imperfect utility signals into a ranked, explainable investigation queue.</p>
      </div>

      <ToneCard>
        <SectionLabel>Architecture</SectionLabel>
        <ol className="grid gap-2 sm:grid-cols-5">
          {["Ingest + schema validation", "Intelligence roles", "Fusion + ranking", "Operator app + cases", "Monitoring"].map((s, i) => (
            <li key={s} className="rounded-lg border bg-black/20 p-3 text-sm"><span className="text-muted-foreground">{i + 1}.</span> {s}</li>
          ))}
        </ol>
        <p className="mt-3 text-sm text-muted-foreground">
          CSV/JSON feeds are validated against the Data_Pack schemas; bad rows are rejected and logged. Each role has isolated failure handling;
          if one fails the rest are fused and the gap is shown. If fusion fails, a fallback ranker or the last good snapshot is served
          and every item is marked review required.
        </p>
      </ToneCard>

      <ToneCard>
        <SectionLabel>Intelligence roles</SectionLabel>
        <dl className="grid gap-4 text-sm leading-relaxed">
          {ROLES.map(([k, v]) => <div key={k}><dt className="font-medium">{k}</dt><dd className="text-muted-foreground">{v}</dd></div>)}
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">Validation: v4.1: 3,280 synthetic safety and regression assertions; separate peer evaluation. Not real-world accuracy.</p>
      </ToneCard>

      <div className="rounded-[2px] border border-g-blue/40 bg-g-blue/10 p-5">
        <SectionLabel className="text-g-blue">Responsible design · human review boundaries</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed">
          <li>The system recommends; a human assigns, escalates and closes every case. There is no auto-dispatch.</li>
          <li>Review-required items cannot be assigned until the coordinator confirms they reviewed the evidence.</li>
          <li>No billing, service or valve actions exist. No theft or fraud verdicts. Wording: suspected loss, needs verification, unusual pattern.</li>
          <li>Stale, offline or estimated data is shown with its age and lowers confidence; ground-truth tags never reach ranking code.</li>
          <li>All identities are synthetic. Use synthetic data only in this competition demo.</li>
        </ul>
      </div>

      <ToneCard>
        <SectionLabel>Data note</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed text-muted-foreground">
          <li>The starter metrics cover 1–4 days per DMA, too short for a baseline. The engine generates 42 days before the earliest original observation: 336 rows for 8 DMAs, deterministic seed.</li>
          <li>Each DMA is anchored on its first real row flagged ok, so generated levels join the real data without a step. Deterministic weekday variation and small noise on metered use, apparent loss and night flow.</li>
          <li>Every generated row is labelled is_generated and drawn dashed in charts. Real rows are never modified (checked field by field by a test).</li>
          <li>Baselines are therefore mostly synthetic; the confidence index and explanations disclose synthetic history.</li>
          <li>Very small leaks may be missed; no claim of calibrated leak probability.</li>
        </ul>
      </ToneCard>

      <ToneCard>
        <SectionLabel>Known false positives &amp; limitations</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed">
          <li>Billing batches raise metered consumption without inflow: looks like an anomaly, not a leak.</li>
          <li>Heat-driven demand raises consumption and inflow together.</li>
          <li>Viral social posts repeat one complaint many times.</li>
          <li>Landmarks like “Mirpur” alone are ambiguous and go to review.</li>
          <li>Starter data covers only a few days; baselines depend on generated history.</li>
        </ul>
      </ToneCard>
    </div>
  );
}
