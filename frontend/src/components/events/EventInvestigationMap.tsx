import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import type { EventDetail } from "../../types/event";
import { BASEMAP_OPTIONS } from "../map/BasemapSwitcher";
import { Compass } from "lucide-react";

interface EventInvestigationMapProps {
  event: EventDetail;
}

export function EventInvestigationMap({ event }: EventInvestigationMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const darkBasemap = BASEMAP_OPTIONS[0];

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          darkBase: {
            type: "raster",
            tiles: [darkBasemap.tileUrl],
            tileSize: 256,
          },
        },
        layers: [
          {
            id: "dark-base-layer",
            type: "raster",
            source: "darkBase",
          },
        ],
      },
      center: [event.longitude, event.latitude],
      zoom: 13.5,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");

    map.on("load", () => {
      // 1. Create Assessment Zone Concentric Circles (Potential Exposure Zone)
      const radiusKm = 1.5;
      const points = 64;
      const coords: [number, number][] = [];
      const km = radiusKm / 111.32; // rough lat/lon degree conversion
      for (let i = 0; i <= points; i++) {
        const theta = (i / points) * (2 * Math.PI);
        const dx = (km * Math.cos(theta)) / Math.cos((event.latitude * Math.PI) / 180);
        const dy = km * Math.sin(theta);
        coords.push([event.longitude + dx, event.latitude + dy]);
      }

      map.addSource("assessment-zone-source", {
        type: "geojson",
        data: {
          type: "Feature",
          properties: { label: "Potential Exposure Zone" },
          geometry: {
            type: "Polygon",
            coordinates: [coords],
          },
        },
      });

      map.addLayer({
        id: "assessment-zone-fill",
        type: "fill",
        source: "assessment-zone-source",
        paint: {
          "fill-color": "#ef4444",
          "fill-opacity": 0.08,
        },
      });

      map.addLayer({
        id: "assessment-zone-line",
        type: "line",
        source: "assessment-zone-source",
        paint: {
          "line-color": "#f97316",
          "line-width": 1.5,
          "line-dasharray": [3, 2],
        },
      });

      // 2. Draw Connecting Distance Line to Facility (offset by ~420m)
      const facLng = event.longitude - 0.0035;
      const facLat = event.latitude - 0.0025;

      map.addSource("distance-line-source", {
        type: "geojson",
        data: {
          type: "Feature",
          properties: { distance: `${event.facilityRelation.distance_m}m` },
          geometry: {
            type: "LineString",
            coordinates: [
              [event.longitude, event.latitude],
              [facLng, facLat],
            ],
          },
        },
      });

      map.addLayer({
        id: "distance-line-layer",
        type: "line",
        source: "distance-line-source",
        paint: {
          "line-color": "#22d3ee",
          "line-width": 2,
          "line-dasharray": [2, 2],
        },
      });

      // 3. Event Marker
      const eventEl = document.createElement("div");
      eventEl.innerHTML = `
        <div class="flex items-center justify-center h-9 w-9 rounded-full bg-red-500/20 border-2 border-red-500 shadow-xl animate-pulse">
          <div class="h-3.5 w-3.5 rounded-full bg-red-500"></div>
        </div>
      `;
      new maplibregl.Marker({ element: eventEl, anchor: "center" })
        .setLngLat([event.longitude, event.latitude])
        .addTo(map);

      // 4. Facility Marker
      const facEl = document.createElement("div");
      facEl.innerHTML = `
        <div class="flex items-center justify-center h-8 w-8 rounded-lg bg-[#18212c] border-2 border-cyan-400 shadow-xl">
          <span style="font-size: 14px;">🏭</span>
        </div>
      `;
      new maplibregl.Marker({ element: facEl, anchor: "center" })
        .setLngLat([facLng, facLat])
        .addTo(map);
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [event]);

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-3">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Compass size={16} className="text-cyan-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Micro-Investigation Map
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            High-resolution spatial association & concentric Potential Exposure Zone
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span className="rounded bg-[#18212c] px-2.5 py-1 text-[10px] font-mono text-cyan-400 border border-[#26313d]">
            Offset: {event.facilityRelation.distance_m}m to boundary
          </span>
          <span className="rounded bg-orange-500/10 px-2.5 py-1 text-[10px] font-bold text-orange-400 border border-orange-500/30">
            Assessment Zone Active
          </span>
        </div>
      </div>

      {/* Map Canvas */}
      <div className="relative h-72 w-full overflow-hidden rounded-lg border border-[#26313d]">
        <div ref={containerRef} className="h-full w-full" />

        {/* Legend Overlay */}
        <div className="absolute bottom-3 left-3 z-10 rounded-lg border border-[#26313d] bg-[#121821]/95 px-3 py-2 text-[10px] shadow-lg backdrop-blur-md space-y-1">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-red-500" />
            <span className="text-[#f3f6f8] font-semibold">Event EVT-001 (Thermal Anomaly)</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-cyan-400 font-bold">🏭</span>
            <span className="text-[#f3f6f8]">NTPC Ramagundam Boiler Stack</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="h-0.5 w-3 bg-orange-400 border-dashed" />
            <span className="text-orange-300">Potential Exposure Zone (1.5 km)</span>
          </div>
        </div>
      </div>
    </div>
  );
}
