"use client";
// Geomap panel (client only). DMA polygons where the Data_Pack has them, otherwise centroid markers.
// Colour = priority threshold; stale/offline feed = dashed orange outline. Coordinates are synthetic (Data_Pack README).
import "leaflet/dist/leaflet.css";
import { CircleMarker, GeoJSON, LayerGroup, LayersControl, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import type { Dma, QueueItem } from "@/lib/api";
import { feedDegraded, G, prioColor, REPORT_COLOR, SITE_COLOR } from "@/lib/ui";

export type Geo = {
  boundaries: GeoJSON.FeatureCollection;
  sites: { site_id: string; name: string; site_type: string; lat: number; lon: number }[];
  reports: { report_id: string; ts: string; channel: string; lat: number; lon: number }[];
};

function dataBounds(dmas: Dma[], geo: Geo): [[number, number], [number, number]] {
  const pts: [number, number][] = dmas.map((d) => [d.centroid_lat, d.centroid_lon]);
  for (const f of geo.boundaries.features) {
    if (f.geometry.type === "Polygon") for (const [lon, lat] of f.geometry.coordinates[0]) pts.push([lat, lon]);
  }
  if (!pts.length) return [[23.7, 90.35], [23.9, 90.45]];
  const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1]);
  return [[Math.min(...lats), Math.min(...lons)], [Math.max(...lats), Math.max(...lons)]];
}

export default function DmaMap({ dmas, items, geo, selected, onSelect, height = 420 }:
  { dmas: Dma[]; items: QueueItem[]; geo: Geo; selected?: string | null; onSelect?: (id: string) => void; height?: number }) {
  const byDma = Object.fromEntries(items.map((i) => [i.dma_id, i]));
  const color = (id: string) => (byDma[id] ? prioColor(byDma[id].priority_score) : "rgba(204,204,220,.35)");
  const stale = (id: string) => feedDegraded(byDma[id]?.feed);
  const withPolygon = new Set(geo.boundaries.features.map((f) => f.properties?.dma_id));
  const key = items.map((i) => i.dma_id + i.priority_score + stale(i.dma_id)).join() + selected;

  return (
    <div className="relative isolate z-0">{/* own stacking context: Leaflet panes (z 400+) stay under the sticky header */}
      <MapContainer bounds={dataBounds(dmas, geo)} boundsOptions={{ padding: [30, 30] }} style={{ height }} className="w-full" attributionControl>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" className="map-tiles" />
        <LayersControl position="topright">
          <LayersControl.Overlay checked name="Critical sites">
            <LayerGroup>
              {geo.sites.map((s) => (
                <CircleMarker key={s.site_id} center={[s.lat, s.lon]} radius={3} pathOptions={{ color: "#111217", weight: 1, fillColor: SITE_COLOR, fillOpacity: 1 }}>
                  <Tooltip>{s.site_type}: {s.name}</Tooltip>
                </CircleMarker>
              ))}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Citizen reports">
            <LayerGroup>
              {geo.reports.map((r) => (
                <CircleMarker key={r.report_id} center={[r.lat, r.lon]} radius={2.5} pathOptions={{ color: "#111217", weight: 1, fillColor: REPORT_COLOR, fillOpacity: 1 }}>
                  <Tooltip>{r.report_id} · {r.channel}</Tooltip>
                </CircleMarker>
              ))}
            </LayerGroup>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="DMAs">
            <LayerGroup>
              <GeoJSON key={key} data={geo.boundaries}
                eventHandlers={{ click: (e) => onSelect?.((e.propagatedFrom as { feature?: GeoJSON.Feature }).feature?.properties?.dma_id) }}
                style={(f) => {
                  const id = f?.properties?.dma_id;
                  return { color: stale(id) ? G.orange : color(id), weight: id === selected ? 3 : 1.5, dashArray: stale(id) ? "6 4" : undefined,
                    fillColor: color(id), fillOpacity: id === selected ? 0.45 : 0.25 };
                }} />
              {dmas.map((d) => {
                const item = byDma[d.dma_id];
                const sel = d.dma_id === selected;
                return (
                  <CircleMarker key={d.dma_id + key} center={[d.centroid_lat, d.centroid_lon]} radius={withPolygon.has(d.dma_id) ? 6 : 9}
                    eventHandlers={{ click: () => onSelect?.(d.dma_id) }}
                    pathOptions={{ color: sel ? "#ffffff" : stale(d.dma_id) ? G.orange : "#111217", weight: sel ? 3 : 2,
                      dashArray: stale(d.dma_id) && !sel ? "3 3" : undefined, fillColor: color(d.dma_id), fillOpacity: 0.95 }}>
                    <Tooltip permanent direction="right" offset={[8, 0]} className="dma-label">
                      {d.dma_id}{item ? ` · ${Math.round(item.priority_score)}` : ""}
                    </Tooltip>
                  </CircleMarker>
                );
              })}
            </LayerGroup>
          </LayersControl.Overlay>
        </LayersControl>
      </MapContainer>
      <span className="pointer-events-none absolute bottom-1 left-1 z-[1000] rounded-[2px] bg-black/70 px-1.5 py-0.5 text-[11px] text-g-orange">Synthetic coordinates</span>
    </div>
  );
}
