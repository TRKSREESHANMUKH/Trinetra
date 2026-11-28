import { useState, useMemo } from "react";
import type * as maplibregl from "maplibre-gl";
import { MapContainer } from "../components/map/MapContainer";
import { BasemapSwitcher, type BasemapType } from "../components/map/BasemapSwitcher";
import { MapLayersPanel, defaultActiveLayers, type ActiveMapLayers } from "../components/map/MapLayersPanel";
import { MapFilters, initialFilterState, type MapFilterState } from "../components/map/MapFilters";
import { ThermalEventLayer } from "../components/map/ThermalEventLayer";
import { FacilityLayer } from "../components/map/FacilityLayer";
import { MapLegend } from "../components/map/MapLegend";
import { EventDrawer } from "../components/map/EventDrawer";
import { EventPopup } from "../components/map/EventPopup";
import { PriorityAlertsPanel } from "../components/map/PriorityAlertsPanel";
import { useMapData } from "../hooks/useMapData";
import { useAlerts } from "../hooks/useAlerts";
import { useAuth } from "../features/authentication/AuthContext";
import type { ThermalEvent } from "../types/event";
import type { Facility } from "../types/facility";
import { Crosshair } from "lucide-react";

export function LiveMapPage() {
  const { user } = useAuth();
  const [map, setMap] = useState<maplibregl.Map | null>(null);
  const [basemap, setBasemap] = useState<BasemapType>("dark");
  const [layers, setLayers] = useState<ActiveMapLayers>(defaultActiveLayers);
  const [filters, setFilters] = useState<MapFilterState>(initialFilterState);

  const [selectedEvent, setSelectedEvent] = useState<ThermalEvent | null>(null);
  const [showDrawer, setShowDrawer] = useState(false);
  const [focusMode, setFocusMode] = useState(false);

  // Fetch live map events and facilities using custom hooks
  const { events, facilities } = useMapData();
  const { alerts } = useAlerts();

  // Role-specific scoping: if user is District, filter to their district
  const scopedEvents = useMemo(() => {
    let list = events;
    if (user?.role === "District" && user.scope.district) {
      list = list.filter((e) => e.district.toLowerCase() === user.scope.district?.toLowerCase());
    } else if (user?.role === "IndustrialSafety" && user.scope.facilityId) {
      list = list.filter((e) => e.facilityName?.includes("Ramagundam"));
    }
    return list;
  }, [events, user]);

  // Apply UI Filters
  const filteredEvents = useMemo(() => {
    return scopedEvents.filter((event) => {
      if (filters.risk !== "All" && event.risk !== filters.risk) return false;
      if (filters.classification !== "All" && event.classification !== filters.classification) return false;
      if (filters.minConfidence > 0 && event.confidence < filters.minConfidence) return false;
      if (filters.minFRP > 0 && event.frp < filters.minFRP) return false;
      if (filters.persistentOnly && !event.isPersistent) return false;
      return true;
    });
  }, [scopedEvents, filters]);

  const handleToggleLayer = (key: keyof ActiveMapLayers) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleSelectEvent = (event: ThermalEvent) => {
    setSelectedEvent(event);
    setShowDrawer(true);
    // If critical event clicked, suggest focus mode
    if (event.risk === "Critical") {
      setFocusMode(true);
    }
    if (map) {
      map.flyTo({
        center: [event.longitude, event.latitude],
        zoom: Math.max(map.getZoom(), 8.5),
        speed: 1.2,
      });
    }
  };

  const handleSelectAlertEvent = (eventId: string) => {
    const target = events.find((e) => e.id === eventId);
    if (target) {
      handleSelectEvent(target);
    }
  };

  const handleFacilityClick = (facility: Facility) => {
    if (map) {
      map.flyTo({
        center: [facility.longitude, facility.latitude],
        zoom: 9.5,
        speed: 1.2,
      });
    }
  };

  return (
    <div className="relative h-[calc(100vh-4rem)] w-full overflow-hidden bg-[#0b0f14]">
      {/* 1. Map Canvas */}
      <MapContainer
        basemap={basemap}
        onMapReady={setMap}
        center={user?.role === "District" ? [78.4867, 17.385] : [79.2, 18.2]}
        zoom={user?.role === "District" ? 8.5 : 6.8}
      />

      {/* 2. Top Unified Filter Bar */}
      <MapFilters
        filters={filters}
        onChangeFilters={setFilters}
        resultCount={filteredEvents.length}
      />

      {/* 3. Top-Right Map Controls: Layers & Basemap Switcher */}
      <div className="absolute right-4 top-16 z-20 flex items-center gap-2">
        {focusMode && (
          <button
            type="button"
            onClick={() => setFocusMode(false)}
            className="flex items-center gap-1.5 rounded-lg border border-red-500/50 bg-red-500/20 px-3 py-1.5 text-xs font-bold text-red-300 backdrop-blur-md hover:bg-red-500/30 transition shadow-lg"
          >
            <Crosshair size={13} />
            <span>Exit Focus Mode</span>
          </button>
        )}
        <BasemapSwitcher
          currentBasemap={basemap}
          onChangeBasemap={setBasemap}
        />
        <MapLayersPanel
          layers={layers}
          onToggleLayer={handleToggleLayer}
        />
      </div>

      {/* 4. Map Symbology Legend */}
      <MapLegend />

      {/* 6. GeoJSON Layers: Facilities & Boundaries */}
      <FacilityLayer
        map={map}
        facilities={facilities}
        visible={layers.facilities}
        showBoundaries={layers.facilityBoundaries}
        onFacilityClick={handleFacilityClick}
      />

      {/* 7. Thermal Events Marker Layer */}
      {layers.thermalEvents && (
        <ThermalEventLayer
          map={map}
          events={filteredEvents}
          selectedEventId={selectedEvent?.id}
          focusMode={focusMode}
          onEventClick={handleSelectEvent}
        />
      )}

      {/* 8. Event Popup (if clicked) */}
      {selectedEvent && !showDrawer && (
        <EventPopup
          event={selectedEvent}
          onClose={() => setSelectedEvent(null)}
          onOpenDrawer={() => setShowDrawer(true)}
        />
      )}

      {/* 9. Event Drawer (Deep Investigation) */}
      {showDrawer && selectedEvent && (
        <EventDrawer
          event={selectedEvent}
          onClose={() => {
            setShowDrawer(false);
            setSelectedEvent(null);
            setFocusMode(false);
          }}
          isFocusModeActive={focusMode}
          onToggleFocusMode={() => setFocusMode(!focusMode)}
        />
      )}

      {/* 10. Priority Alerts Floating Panel */}
      {!showDrawer && (
        <PriorityAlertsPanel
          alerts={alerts}
          onSelectAlertEvent={handleSelectAlertEvent}
        />
      )}
    </div>
  );
}
