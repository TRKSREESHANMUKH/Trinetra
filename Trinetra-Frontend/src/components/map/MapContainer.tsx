import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import { type BasemapType, BASEMAP_OPTIONS } from "./BasemapSwitcher";

interface MapContainerProps {
  basemap?: BasemapType;
  onMapReady?: (map: maplibregl.Map) => void;
  center?: [number, number];
  zoom?: number;
}

export function MapContainer({
  basemap = "dark",
  onMapReady,
  center = [79.2, 18.2],
  zoom = 6.6,
}: MapContainerProps) {
  const mapRef = useRef<HTMLDivElement | null>(null);
  const mapInstanceRef = useRef<maplibregl.Map | null>(null);

  function updateBasemapSource(
    map: maplibregl.Map,
    tileUrl: string,
    attribution: string
  ) {
    try {
      if (map.getSource("basemap")) {
        // MapLibre raster source doesn't support setTiles directly, so remove and re-add
        map.removeLayer("basemap-layer");
        map.removeSource("basemap");
      }

      map.addSource("basemap", {
        type: "raster",
        tiles: [tileUrl],
        tileSize: 256,
        attribution: attribution,
      });

      map.addLayer(
        {
          id: "basemap-layer",
          type: "raster",
          source: "basemap",
          paint: {
            "raster-fade-duration": 150,
          },
        },
        // Place below all other layers
        map.getLayersOrder()[0]
      );
    } catch {
      // ignore
    }
  }

  // Initialize Map
  useEffect(() => {
    if (!mapRef.current || mapInstanceRef.current) return;

    const initialBasemap =
      BASEMAP_OPTIONS.find((b) => b.id === basemap) ||
      BASEMAP_OPTIONS[0];

    const map = new maplibregl.Map({
      container: mapRef.current,
      style: {
        version: 8,
        sources: {
          basemap: {
            type: "raster",
            tiles: [initialBasemap.tileUrl],
            tileSize: 256,
            attribution: initialBasemap.attribution,
          },
        },
        layers: [
          {
            id: "basemap-layer",
            type: "raster",
            source: "basemap",
            paint: {
              "raster-fade-duration": 200,
            },
          },
        ],
      },
      center: center,
      zoom: zoom,
      minZoom: 3.5,
      maxZoom: 16,
    });

    // Add Navigation and Scale controls
    map.addControl(
      new maplibregl.NavigationControl({ showCompass: true }),
      "bottom-right"
    );

    map.addControl(
      new maplibregl.ScaleControl({ unit: "metric" }),
      "bottom-left"
    );

    mapInstanceRef.current = map;

    map.on("load", () => {
      onMapReady?.(map);
    });

    return () => {
      map.remove();
      mapInstanceRef.current = null;
    };

    // Initialization is intentionally performed once for the map instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Update Basemap Layer when basemap prop changes
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map) return;

    const targetBasemap =
      BASEMAP_OPTIONS.find((b) => b.id === basemap) ||
      BASEMAP_OPTIONS[0];

    // Check if style is loaded
    if (!map.isStyleLoaded()) {
      map.once("style.load", () => {
        updateBasemapSource(
          map,
          targetBasemap.tileUrl,
          targetBasemap.attribution
        );
      });
    } else {
      updateBasemapSource(
        map,
        targetBasemap.tileUrl,
        targetBasemap.attribution
      );
    }

  // updateBasemapSource intentionally remains a local helper for this component.
  }, [basemap]);

  return (
    <div
      ref={mapRef}
      className="h-full w-full bg-[#0b0f14] relative overflow-hidden"
    />
  );
}