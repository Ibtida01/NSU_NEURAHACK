import { SectionLabel, ToneCard } from "@/components/bits";

// Methodology & data note. Role and data text summarised from the ML team's engine/docs/INTELLIGENCE.md and DATA_NOTE.md.

const ROLES = [
  ["Night flow (temporal)", "Compares each DMA with its own median/MAD baseline over 28 clean days (3 guard days excluded). Fires on night-flow uplift (robust z ≥ 3 and ≥ +6%), CUSUM drift, and apparent-loss rise. Signatures separate physical loss from billing artifacts, demand surges and multi-cause days; an IsolationForest catches unusual patterns. Confidence drops for short, flagged or mostly generated baselines."],
  ["Pressure & work orders (hydraulic)", "Scores pressure events by severity and kPa below nominal, decaying after the event ends, plus open work orders by type, age and SLA urgency. Feed freshness sets confidence, not the score: stale feeds decay toward unknown and offline feeds count for almost nothing. A repair closed in the last 72 h is evidence against a new leak."],
  ["Citizen reports (NLP)", "Normalises Bangla, English and Banglish text, re-detects the language, classifies intent (visible leak, no water, low pressure, dirty water, waterlogging, vague) with fuzzy matching and negation handling, maps reports to DMAs by hint, gazetteer and fuzzy alias, and collapses duplicates and viral reposts into independent sources."],
  ["Impact", "0.35 × nearest critical site (hospital, clinic, school, by distance) + 0.25 × population + 0.25 × estimated NRW volume + 0.15 × SLA urgency. Missing inputs re-weight the rest and lower confidence. Impact scales priority; it never creates a leak suspicion on its own."],
  ["Fusion policy", "Combines the three evidence roles in log-odds space, weighted by each role's confidence, so missing or stale roles shrink toward the prior instead of creating certainty. Ordered rules then set the label, the safe next step, confidence caps and review_required. Priority = attention × impact multiplier. If the pipeline fails, a simple fallback ranker takes over and every item needs review."],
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
          CSV/JSON feeds are validated against the Data_Pack schemas; bad rows are rejected and logged. Each role runs with a timeout;
          if one fails the rest are fused and the gap is shown. If fusion fails, a fallback ranker or the last good snapshot is served
          and every item is marked review required.
        </p>
      </ToneCard>

      <ToneCard>
        <SectionLabel>Intelligence roles</SectionLabel>
        <dl className="grid gap-4 text-sm leading-relaxed">
          {ROLES.map(([k, v]) => <div key={k}><dt className="font-medium">{k}</dt><dd className="text-muted-foreground">{v}</dd></div>)}
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">Validation: 28 engine tests on the data pack scenarios plus a synthetic bank compared with single-signal baselines (engine/docs/VALIDATION.md).</p>
      </ToneCard>

      <div className="rounded-[2px] border border-g-blue/40 bg-g-blue/10 p-5">
        <SectionLabel className="text-g-blue">Responsible design · human review boundaries</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed">
          <li>The system recommends; a human assigns, escalates and closes every case. There is no auto-dispatch.</li>
          <li>Review-required items cannot be assigned until the coordinator confirms they reviewed the evidence.</li>
          <li>No billing, service or valve actions exist. No theft or fraud verdicts. Wording: suspected loss, needs verification, unusual pattern.</li>
          <li>Stale, offline or estimated data is shown with its age and lowers confidence; ground-truth tags never reach ranking code.</li>
          <li>All identities are synthetic. Logs redact phone numbers and emails.</li>
        </ul>
      </div>

      <ToneCard>
        <SectionLabel>Data note</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed text-muted-foreground">
          <li>The starter metrics cover 1–4 days per DMA, too short for a baseline. The engine generates 35 days of normal operation before each DMA&apos;s first real row: 280 rows for 8 DMAs, deterministic seed.</li>
          <li>Each DMA is anchored on its first real row flagged ok, so generated levels join the real data without a step. Weekday factors follow the Bangladesh weekend; small noise on metered use, apparent loss and night flow.</li>
          <li>Every generated row is labelled is_generated and drawn dashed in charts. Real rows are never modified (checked field by field by a test).</li>
          <li>Baselines are therefore mostly synthetic; the night-flow role lowers its confidence when more than half of a baseline is generated.</li>
          <li>Leaks under about 6% night-flow uplift surface only through drift or corroborating reports and pressure.</li>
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
