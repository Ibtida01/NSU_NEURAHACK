"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { useApp } from "@/components/app-state";
import { Empty } from "@/components/bits";
import type { Geo } from "@/components/dma-map";
import { MAP_COLOR, REPORT_COLOR, SITE_COLOR } from "@/lib/ui";
import { api } from "@/lib/api";

const DmaMap = dynamic(() => import("@/components/dma-map"), {
  ssr: false,
  loading: () => <div className="h-[70vh] animate-pulse rounded-xl bg-card" />,
});

const LEGEND = [
  [MAP_COLOR.red, "Review required"], [MAP_COLOR.yellow, "Degraded / medium-low confidence"], [MAP_COLOR.neutral, "Normal / not in queue"],
  [SITE_COLOR, "Critical site"], [REPORT_COLOR, "Citizen report"],
];

export default function MapPage() {
  const { snapshot, dmas } = useApp();
  const [geo, setGeo] = useState<Geo | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Geo>("/geo").then(setGeo, (e) => setError(e.message)); }, [snapshot?.ranked_at]);

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="text-2xl font-semibold">Ward map</h1>
        <div className="flex flex-wrap gap-4 text-sm text-muted-foreground">
          {LEGEND.map(([c, l]) => <span key={l} className="inline-flex items-center gap-2"><span className="size-3 rounded-full" style={{ background: c }} />{l}</span>)}
        </div>
      </div>
      {error ? <Empty>{error}</Empty> : geo && snapshot
        ? <DmaMap dmas={Object.values(dmas)} items={snapshot.items} geo={geo} />
        : <div className="h-[70vh] animate-pulse rounded-xl bg-card" />}
      <p className="text-sm text-muted-foreground">Boundary polygons exist for 2 of 8 DMAs; others show as centroid circles. Use the layer control (top right) to hide sites or reports. Map tiles need internet; markers work offline.</p>
    </div>
  );
}
