import { SectionLabel, ToneCard } from "@/components/bits";

// Methodology & data note. Role and validation text is supplied by the ML team (placeholders marked).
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
        <p className="text-sm text-muted-foreground">[ML team: one paragraph per role — technique, inputs, outputs, validation.]</p>
      </ToneCard>

      <ToneCard tone="yellow">
        <SectionLabel className="text-amber-300">Responsible design · human review boundaries</SectionLabel>
        <ul className="list-disc pl-5 text-sm leading-relaxed">
          <li>The system recommends; a human assigns, escalates and closes every case. There is no auto-dispatch.</li>
          <li>Review-required items cannot be assigned until the coordinator confirms they reviewed the evidence.</li>
          <li>No billing, service or valve actions exist. No theft or fraud verdicts. Wording: suspected loss, needs verification, unusual pattern.</li>
          <li>Stale, offline or estimated data is shown with its age and lowers confidence; ground-truth tags never reach ranking code.</li>
          <li>All identities are synthetic. Logs redact phone numbers and emails.</li>
        </ul>
      </ToneCard>

      <ToneCard>
        <SectionLabel>Data note</SectionLabel>
        <p className="text-sm text-muted-foreground">[ML team: generated history method, assumptions, limitations — see docs/DATA_NOTE.md.] Generated rows are labelled and drawn dashed in charts; original rows are never overwritten.</p>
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
