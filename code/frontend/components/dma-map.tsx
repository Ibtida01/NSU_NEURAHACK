"use client";
// Leaflet map (client only). DMA polygons where available, otherwise centroid markers; coloured by queue tone.
import "leaflet/dist/leaflet.css";
import Link from "next/link";
import { CircleMarker, GeoJSON, MapContainer, Popup, TileLayer, Tooltip } from "react-leaflet";
import type { Dma, QueueItem } from "@/lib/api";
import { itemStatus, itemTone, type Tone } from "@/lib/ui";

const COLOR: Record<Tone, string> = { red: "#f87171", yellow: "#fbbf24", green: "#34d399", neutral: "#94a3b8" };

export type Geo = {
  boundaries: GeoJSON.FeatureCollection;
  sites: { site_id: string; name: string; site_type: string; lat: number; lon: number }[];
  reports: { report_id: string; ts: string; channel: string; lat: number; lon: number }[];
};

export default function DmaMap({ dmas, items, geo }: { dmas: Dma[]; items: QueueItem[]; geo: Geo }) {
  const byDma = Object.fromEntries(items.map((i) => [i.dma_id, i]));
  const tone = (id: string): Tone => (byDma[id] ? itemTone(byDma[id]) : "neutral");
  const withPolygon = new Set(geo.boundaries.features.map((f) => f.properties?.dma_id));

  return (
    <MapContainer center={[23.78, 90.39]} zoom={12} className="h-[70vh] w-full rounded-xl border" style={{ background: "#0f141c" }}>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" className="map-tiles" />
      <GeoJSON key={items.map((i) => i.dma_id + itemTone(i)).join()} data={geo.boundaries}
        style={(f) => ({ color: COLOR[tone(f?.properties?.dma_id)], weight: 2, fillOpacity: 0.25 })} />
      {dmas.map((d) => {
        const item = byDma[d.dma_id];
        return (
          <CircleMarker key={d.dma_id} center={[d.centroid_lat, d.centroid_lon]} radius={withPolygon.has(d.dma_id) ? 6 : 10}
            pathOptions={{ color: COLOR[tone(d.dma_id)], fillOpacity: 0.7, weight: 2 }}>
            <Tooltip>{d.dma_id}{item ? ` · #${item.rank}` : ""}</Tooltip>
            <Popup>
              <b>{d.dma_id} · {d.name}</b><br />
              {item ? <>Rank {item.rank} · {itemStatus(item)}<br />{item.next_step}<br /></> : "Not in queue"}
              {!withPolygon.has(d.dma_id) && <i>No boundary polygon · centroid only<br /></i>}
              <Link href={`/dma/${d.dma_id}`}>Open case →</Link>
            </Popup>
          </CircleMarker>
        );
      })}
      {geo.sites.map((s) => (
        <CircleMarker key={s.site_id} center={[s.lat, s.lon]} radius={4} pathOptions={{ color: "#a78bfa", fillOpacity: 1 }}>
          <Tooltip>{s.site_type}: {s.name}</Tooltip>
        </CircleMarker>
      ))}
      {geo.reports.map((r) => (
        <CircleMarker key={r.report_id} center={[r.lat, r.lon]} radius={3} pathOptions={{ color: "#fb923c", fillOpacity: 1 }}>
          <Tooltip>{r.report_id} · {r.channel}</Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
