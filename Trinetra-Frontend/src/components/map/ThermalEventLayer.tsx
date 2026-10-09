import { useEffect } from "react";
import * as maplibregl from "maplibre-gl";
import type { ThermalEvent, Classification, RiskLevel } from "../../types/event";

interface ThermalEventLayerProps {
  map: maplibregl.Map | null;
  events: ThermalEvent[];
  selectedEventId?: string | null;
  focusMode?: boolean;
  onEventClick?: (event: ThermalEvent) => void;
  onEventHover?: (event: ThermalEvent | null) => void;
}

const riskColors: Record<RiskLevel, string> = {
  Low: "#22c55e",
  Moderate: "#eab308",
  High: "#f97316",
  Critical: "#ef4444",
};

export function ThermalEventLayer({
  map,
  events,
  selectedEventId,
  focusMode = false,
  onEventClick,
}: ThermalEventLayerProps) {
  useEffect(() => {
    if (!map) return;

    const markers: maplibregl.Marker[] = [];

    events.forEach((event) => {
      const color = riskColors[event.risk];
      const isSelected = event.id === selectedEventId;
      const isSubdued = focusMode && selectedEventId && !isSelected;

      // Outer DOM marker container for MapLibre
      const element = document.createElement("div");
      element.className = "trinetra-marker-container";
      element.style.cursor = "pointer";
      element.style.transition = "opacity 200ms ease, transform 200ms ease";
      element.style.opacity = isSubdued ? "0.2" : "1";
      element.style.zIndex = isSelected ? "40" : event.risk === "Critical" ? "30" : "10";

      // Render shape SVG based on classification
      const shapeSvg = createMarkerShapeSvg(event.classification, color, isSelected, event.risk === "Critical");
      element.appendChild(shapeSvg);

      element.title = `${event.id}: ${event.classification} (${event.risk} Risk) - ${event.frp} MW`;

      element.addEventListener("click", (e) => {
        e.stopPropagation();
        onEventClick?.(event);
      });

      const marker = new maplibregl.Marker({
        element,
        anchor: "center",
      })
        .setLngLat([event.longitude, event.latitude])
        .addTo(map);

      markers.push(marker);
    });

    return () => {
      markers.forEach((m) => m.remove());
    };
  }, [map, events, selectedEventId, focusMode, onEventClick]);

  return null;
}

function createMarkerShapeSvg(
  classification: Classification,
  color: string,
  isSelected: boolean,
  isCritical: boolean
): HTMLElement {
  const wrapper = document.createElement("div");
  wrapper.style.display = "flex";
  wrapper.style.alignItems = "center";
  wrapper.style.justifyContent = "center";
  wrapper.style.width = isSelected ? "42px" : "32px";
  wrapper.style.height = isSelected ? "42px" : "32px";
  wrapper.style.transition = "transform 150ms ease";

  const size = isSelected ? 40 : 30;

  let innerSvg : string;
  if (classification === "Industrial") {
    // Circle ●
    innerSvg = `
      <circle cx="${size / 2}" cy="${size / 2}" r="${size / 2 - 3}" fill="${color}" fill-opacity="0.25" stroke="${color}" stroke-width="${isSelected ? 3 : 2}" />
      <circle cx="${size / 2}" cy="${size / 2}" r="${size / 4}" fill="${color}" stroke="#ffffff" stroke-width="1.5" />
    `;
  } else if (classification === "Wildfire") {
    // Triangle ▲
    const p1 = `${size / 2},4`;
    const p2 = `${size - 4},${size - 5}`;
    const p3 = `4,${size - 5}`;
    innerSvg = `
      <polygon points="${p1} ${p2} ${p3}" fill="${color}" fill-opacity="0.25" stroke="${color}" stroke-width="${isSelected ? 3 : 2}" />
      <polygon points="${size / 2},10 ${size - 10},${size - 8} 10,${size - 8}" fill="${color}" stroke="#ffffff" stroke-width="1.2" />
    `;
  } else if (classification === "Agricultural") {
    // Square ■
    const inset = 4;
    const innerInset = 9;
    innerSvg = `
      <rect x="${inset}" y="${inset}" width="${size - inset * 2}" height="${size - inset * 2}" rx="3" fill="${color}" fill-opacity="0.25" stroke="${color}" stroke-width="${isSelected ? 3 : 2}" />
      <rect x="${innerInset}" y="${innerInset}" width="${size - innerInset * 2}" height="${size - innerInset * 2}" rx="1" fill="${color}" stroke="#ffffff" stroke-width="1.5" />
    `;
  } else {
    // Unknown: Diamond ◆
    const half = size / 2;
    const p1 = `${half},3`;
    const p2 = `${size - 3},${half}`;
    const p3 = `${half},${size - 3}`;
    const p4 = `3,${half}`;
    innerSvg = `
      <polygon points="${p1} ${p2} ${p3} ${p4}" fill="${color}" fill-opacity="0.25" stroke="${color}" stroke-width="${isSelected ? 3 : 2}" />
      <polygon points="${half},9 ${size - 9},${half} ${half},${size - 9} 9,${half}" fill="${color}" stroke="#ffffff" stroke-width="1.2" />
    `;
  }

  wrapper.innerHTML = `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" class="${isCritical ? 'animate-pulse' : ''}" style="filter: drop-shadow(0 2px 5px rgba(0,0,0,0.8));">
      ${innerSvg}
    </svg>
  `;

  wrapper.addEventListener("mouseenter", () => {
    wrapper.style.transform = "scale(1.2)";
  });
  wrapper.addEventListener("mouseleave", () => {
    wrapper.style.transform = "scale(1)";
  });

  return wrapper;
}
