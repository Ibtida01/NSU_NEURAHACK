"use client";
// Leaflet map (client only). DMA polygons where available, otherwise centroid markers; coloured by queue tone.
// All coordinates come from the Data_Pack and are synthetic (Data_Pack README): the notice says so on the map.
import "leaflet/dist/leaflet.css";
import Link from "next/link";
import { CircleMarker, GeoJSON, LayerGroup, LayersControl, MapContainer, Popup, TileLayer, Tooltip } from "react-leaflet";
import type { Dma, QueueItem } from "@/lib/api";
import { itemStatus, itemTone, MAP_COLOR, REPORT_COLOR, SITE_COLOR, type Tone } from "@/lib/ui";

const COLOR = MAP_COLOR;

export type Geo = {
  boundaries: GeoJSON.FeatureCollection;
  sites: { site_id: string; name: string; site_type: string; lat: number; lon: number }[];
  reports: { report_id: string; ts: string; channel: string; lat: number; lon: number }[];
};

/** Bounding box of every DMA centroid and polygon vertex, so the view fits the data instead of a fixed city centre. */
function dataBounds(dmas: Dma[], geo: Geo): [[number, number], [number, number]] {
  const pts: [number, number][] = dmas.map((d) => [d.centroid_lat, d.centroid_lon]);
  for (const f of geo.boundaries.features) {
    if (f.geometry.type === "Polygon") for (const [lon, lat] of f.geometry.coordinates[0]) pts.push([lat, lon]);
  }
  if (!pts.length) return [[23.7, 90.35], [23.9, 90.45]];
  const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1]);
  return [[Math.min(...lats), Math.min(...lons)], [Math.max(...lats), Math.max(...lons)]];
}

export default function DmaMap({ dmas, items, geo }: { dmas: Dma[]; items: QueueItem[]; geo: Geo }) {
  const byDma = Object.fromEntries(items.map((i) => [i.dma_id, i]));
  const tone = (id: string): Tone => (byDma[id] ? itemTone(byDma[id]) : "neutral");
  const withPolygon = new Set(geo.boundaries.features.map((f) => f.properties?.dma_id));

  return (
    <div className="relative">
      <MapContainer bounds={dataBounds(dmas, geo)} boundsOptions={{ padding: [40, 40] }}
        className="h-[70vh] w-full rounded-xl border" style={{ background: "#0f141c" }}>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" className="map-tiles" />
        <LayersControl position="topright">
          {/* Added first so they render underneath the DMA markers. */}
          <LayersControl.Overlay checked name="Critical sites">
            <LayerGroup>
              {geo.sites.map((s) => (
                <CircleMarker key={s.site_id} center={[s.lat, s.lon]} radius={3} pathOptions={{ color: "#111", weight: 1, fillColor: SITE_COLOR, fillOpacity: 1 }}>
                  <Tooltip>{s.site_type}: {s.name}</Tooltip>
                </CircleMarker>
              ))}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Citizen reports">
            <LayerGroup>
              {geo.reports.map((r) => (
                <CircleMarker key={r.report_id} center={[r.lat, r.lon]} radius={3} pathOptions={{ color: "#111", weight: 1, fillColor: REPORT_COLOR, fillOpacity: 1 }}>
                  <Tooltip>{r.report_id} · {r.channel}</Tooltip>
                </CircleMarker>
              ))}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="DMAs">
            <LayerGroup>
              <GeoJSON key={items.map((i) => i.dma_id + itemTone(i)).join()} data={geo.boundaries}
                style={(f) => ({ color: COLOR[tone(f?.properties?.dma_id)], weight: 3, fillOpacity: 0.25 })} />
              {dmas.map((d) => {
                const item = byDma[d.dma_id];
                return (
                  <CircleMarker key={d.dma_id} center={[d.centroid_lat, d.centroid_lon]} radius={withPolygon.has(d.dma_id) ? 8 : 11}
                    pathOptions={{ color: "#ffffff", weight: 2, fillColor: COLOR[tone(d.dma_id)], fillOpacity: 0.9 }}>
                    <Tooltip permanent direction="right" offset={[10, 0]} className="dma-label">
                      {d.dma_id}{item ? ` · #${item.rank}` : ""}
                    </Tooltip>
                    <Popup>
                      <b>{d.dma_id} · {d.name}</b><br />
                      {item ? <>Rank {item.rank} · {itemStatus(item)}<br />{item.next_step}<br /></> : "Not in queue"}
                      {!withPolygon.has(d.dma_id) && <i>No boundary polygon · centroid only<br /></i>}
                      <Link href={`/dma/${d.dma_id}`}>Open case →</Link>
                    </Popup>
                  </CircleMarker>
                );
              })}
            </LayerGroup>
          </LayersControl.Overlay>
        </LayersControl>
      </MapContainer>
      <div className="pointer-events-none absolute bottom-8 left-3 z-[1000] max-w-sm rounded-lg border border-amber-500/50 bg-black/80 px-3 py-2 text-xs text-amber-200">
        <b>Synthetic data.</b> DMA ids, coordinates and boundaries are invented by the Data_Pack and do not represent real
        utility assets. The street map is context only.
      </div>
    </div>
  );
}
