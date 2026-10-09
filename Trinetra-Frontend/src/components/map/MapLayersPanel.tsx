/* eslint-disable react-refresh/only-export-components */
import { useState, useRef, useEffect } from "react";
import { Layers, Flame, Factory, Users, ShieldAlert, Map, Check, ChevronDown } from "lucide-react";

export interface ActiveMapLayers {
  // THERMAL
  thermalEvents: boolean;
  thermalHeatmap: boolean;
  eventHistory: boolean;
  // INDUSTRIAL
  facilities: boolean;
  facilityBoundaries: boolean;
  facilityCategories: boolean;
  // EXPOSURE
  settlements: boolean;
  assessmentZone: boolean;
  // INFRASTRUCTURE
  highways: boolean;
  railways: boolean;
  hospitals: boolean;
  // REFERENCE
  waterForest: boolean;
}

export const defaultActiveLayers: ActiveMapLayers = {
  thermalEvents: true,
  thermalHeatmap: false,
  eventHistory: true,
  facilities: true,
  facilityBoundaries: true,
  facilityCategories: false,
  settlements: true,
  assessmentZone: true,
  highways: true,
  railways: false,
  hospitals: true,
  waterForest: false,
};

interface MapLayersPanelProps {
  layers: ActiveMapLayers;
  onToggleLayer: (key: keyof ActiveMapLayers) => void;
}

export function MapLayersPanel({ layers, onToggleLayer }: MapLayersPanelProps) {
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const groups = [
    {
      title: "THERMAL",
      icon: Flame,
      color: "text-orange-400",
      items: [
        { key: "thermalEvents" as const, label: "Thermal Events" },
        { key: "thermalHeatmap" as const, label: "Thermal Intensity / Heatmap" },
        { key: "eventHistory" as const, label: "24h Event History" },
      ],
    },
    {
      title: "INDUSTRIAL",
      icon: Factory,
      color: "text-amber-400",
      items: [
        { key: "facilities" as const, label: "Industrial Facilities" },
        { key: "facilityBoundaries" as const, label: "Facility Boundaries" },
        { key: "facilityCategories" as const, label: "Facility Categories" },
      ],
    },
    {
      title: "EXPOSURE",
      icon: Users,
      color: "text-cyan-400",
      items: [
        { key: "settlements" as const, label: "Nearby Settlements" },
        { key: "assessmentZone" as const, label: "Potential Exposure Zones" },
      ],
    },
    {
      title: "INFRASTRUCTURE",
      icon: ShieldAlert,
      color: "text-red-400",
      items: [
        { key: "highways" as const, label: "National & State Highways" },
        { key: "railways" as const, label: "Railways & Freight Corridors" },
        { key: "hospitals" as const, label: "Emergency Hospitals" },
      ],
    },
    {
      title: "REFERENCE",
      icon: Map,
      color: "text-emerald-400",
      items: [{ key: "waterForest" as const, label: "Forest & Water Reserves" }],
    },
  ];

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 rounded-lg border border-[#26313d] bg-[#121821]/95 px-3 py-1.5 text-xs font-medium text-[#f3f6f8] shadow-lg backdrop-blur-md transition hover:border-[#3a4755] hover:bg-[#18212c]"
        title="Toggle Map Layers"
      >
        <Layers size={14} className="text-cyan-400" />
        <span>Layers</span>
        <ChevronDown size={12} className={`text-[#64717f] transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {isOpen && (
        <div className="absolute right-0 top-full mt-2 w-72 rounded-xl border border-[#26313d] bg-[#121821] p-3 shadow-2xl backdrop-blur-xl z-50 max-h-[75vh] overflow-y-auto">
          <div className="flex items-center justify-between border-b border-[#26313d] pb-2 mb-2">
            <span className="text-xs font-bold uppercase tracking-wider text-[#f3f6f8] flex items-center gap-1.5">
              <Layers size={13} className="text-cyan-400" /> Geospatial Layers
            </span>
          </div>

          <div className="space-y-3.5">
            {groups.map((group) => {
              const GroupIcon = group.icon;
              return (
                <div key={group.title} className="space-y-1.5">
                  <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
                    <GroupIcon size={12} className={group.color} />
                    <span>{group.title}</span>
                  </div>
                  <div className="space-y-1 pl-1">
                    {group.items.map((item) => {
                      const isActive = layers[item.key];
                      return (
                        <button
                          key={item.key}
                          type="button"
                          onClick={() => onToggleLayer(item.key)}
                          className={`flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-xs transition ${
                            isActive
                              ? "bg-[#18212c] text-[#f3f6f8] font-medium"
                              : "text-[#9aa7b4] hover:bg-[#18212c]/40 hover:text-[#f3f6f8]"
                          }`}
                        >
                          <span>{item.label}</span>
                          <div
                            className={`flex h-4 w-4 items-center justify-center rounded border transition ${
                              isActive
                                ? "border-cyan-500 bg-cyan-500 text-black"
                                : "border-[#26313d] bg-[#0b0f14]"
                            }`}
                          >
                            {isActive && <Check size={11} strokeWidth={3} />}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
