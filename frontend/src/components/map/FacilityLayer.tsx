import { useEffect } from "react";
import * as maplibregl from "maplibre-gl";
import type { Facility } from "../../types/facility";

interface FacilityLayerProps {
  map: maplibregl.Map | null;
  facilities: Facility[];
  visible?: boolean;
  showBoundaries?: boolean;
  onFacilityClick?: (facility: Facility) => void;
}

export function FacilityLayer({
  map,
  facilities,
  visible = true,
  showBoundaries = true,
  onFacilityClick,
}: FacilityLayerProps) {
  useEffect(() => {
    if (!map || !visible) return;

    const markers: maplibregl.Marker[] = [];

    facilities.forEach((facility) => {
      const el = document.createElement("div");
      el.className = "trinetra-facility-marker";
      el.style.cursor = "pointer";
      el.style.zIndex = "25";

      el.innerHTML = `
        <div class="group flex items-center justify-center h-8 w-8 rounded-lg bg-[#18212c] border border-cyan-500/50 shadow-lg hover:border-cyan-400 hover:scale-110 transition-all">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#22d3ee" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M2 20a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8l-7 5V8l-7 5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"></path>
            <path d="M17 18h1"></path>
            <path d="M12 18h1"></path>
            <path d="M7 18h1"></path>
          </svg>
        </div>
      `;

      el.title = `${facility.name} (${facility.category}) - Baseline ${facility.baselineFRP} MW`;

      el.addEventListener("click", (e) => {
        e.stopPropagation();
        onFacilityClick?.(facility);
      });

      const marker = new maplibregl.Marker({
        element: el,
        anchor: "center",
      })
        .setLngLat([facility.longitude, facility.latitude])
        .addTo(map);

      markers.push(marker);
    });

    // Add Boundary GeoJSON Layer
    if (showBoundaries) {
      const boundariesGeoJson = {
        type: "FeatureCollection" as const,
        features: facilities
          .filter((f) => f.boundary)
          .map((f) => ({
            type: "Feature" as const,
            properties: { id: f.id, name: f.name },
            geometry: f.boundary!,
          })),
      };

      const sourceId = "facilities-boundaries-source";
      const layerFillId = "facilities-boundaries-fill";
      const layerLineId = "facilities-boundaries-line";

      const setupLayers = () => {
        if (!map.getSource(sourceId)) {
          map.addSource(sourceId, {
            type: "geojson",
            data: boundariesGeoJson,
          });

          map.addLayer({
            id: layerFillId,
            type: "fill",
            source: sourceId,
            paint: {
              "fill-color": "#06b6d4",
              "fill-opacity": 0.08,
            },
          });

          map.addLayer({
            id: layerLineId,
            type: "line",
            source: sourceId,
            paint: {
              "line-color": "#22d3ee",
              "line-width": 1.5,
              "line-dasharray": [2, 2],
            },
          });
        }
      };

      if (map.isStyleLoaded()) {
        setupLayers();
      } else {
        map.once("load", setupLayers);
      }
    }

    return () => {
      markers.forEach((m) => m.remove());
      try {
        if (map.getLayer("facilities-boundaries-line")) map.removeLayer("facilities-boundaries-line");
        if (map.getLayer("facilities-boundaries-fill")) map.removeLayer("facilities-boundaries-fill");
        if (map.getSource("facilities-boundaries-source")) map.removeSource("facilities-boundaries-source");
      } catch {
        // ignore cleanup error
      }
    };
  }, [map, facilities, visible, showBoundaries, onFacilityClick]);

  return null;
}
