// Small shared building blocks: one definition each, reused on every page.
import { cn } from "@/lib/utils";
import { ROLE_COLOR, ROLE_LABEL, TONE, type Tone } from "@/lib/ui";
import type { Factor } from "@/lib/api";

export function ToneCard({ tone = "neutral", className, children, ...rest }: { tone?: Tone } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-xl border p-5", TONE[tone].card, className)} {...rest}>{children}</div>;
}

export function SectionLabel({ children, className }: { children: React.ReactNode; className?: string }) {
  return <h3 className={cn("mb-3 text-xs font-medium uppercase tracking-wider text-muted-foreground", className)}>{children}</h3>;
}

/** Stacked bar of factor points, one coloured segment per role. Missing roles show as a hatched gap. */
export function FactorBar({ factors, gaps = [] }: { factors: Factor[]; gaps?: string[] }) {
  const total = factors.reduce((s, f) => s + Math.max(f.points, 0), 0) || 1;
  return (
    <div className="flex h-1.5 w-full overflow-hidden rounded-full bg-muted" role="img"
      aria-label={factors.map((f) => `${f.name} ${f.points} points`).join(", ")}>
      {factors.map((f, i) => (
        <div key={i} className={cn(ROLE_COLOR[f.role] ?? "bg-zinc-500")} style={{ width: `${(Math.max(f.points, 0) / total) * 100}%` }}
          title={`${ROLE_LABEL[f.role] ?? f.role}: ${f.name} · ${f.value} · ${f.points} pts`} />
      ))}
      {gaps.map((g) => (
        <div key={g} className="w-4 bg-[repeating-linear-gradient(45deg,transparent_0_3px,rgba(255,255,255,.25)_3px_5px)]" title={`${g}: no input`} />
      ))}
    </div>
  );
}

export function RoleLegend() {
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
      {Object.entries(ROLE_LABEL).map(([k, v]) => (
        <span key={k} className="inline-flex items-center gap-2"><span className={cn("size-3 rounded-sm", ROLE_COLOR[k])} />{v}</span>
      ))}
    </div>
  );
}

export function Stat({ label, value, tone = "neutral" }: { label: string; value: React.ReactNode; tone?: Tone }) {
  return (
    <ToneCard tone={tone} className="p-4">
      <div className={cn("text-xs font-medium tracking-wide", TONE[tone].sub)}>{label}</div>
      <div className={cn("mt-1 text-3xl font-semibold", TONE[tone].text)}>{value}</div>
    </ToneCard>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">{children}</p>;
}
