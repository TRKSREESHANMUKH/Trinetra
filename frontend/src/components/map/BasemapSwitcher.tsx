/* eslint-disable react-refresh/only-export-components */
import { useState, useRef, useEffect } from "react";
import {
  Layers,
  Moon,
  Globe,
  Mountain,
  Map as MapIcon,
  ChevronDown,
} from "lucide-react";

export type BasemapType =
  | "dark"
  | "satellite"
  | "terrain"
  | "standard";

export interface BasemapOption {
  id: BasemapType;
  label: string;
  tileUrl: string;
  icon: typeof Moon;
  attribution: string;
}

export const BASEMAP_OPTIONS: BasemapOption[] = [
  {
    id: "dark",
    label: "Dark (Default)",
    tileUrl:
      "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    icon: Moon,
    attribution:
      "Esri, HERE, Garmin, © OpenStreetMap contributors, GIS User Community",
  },
  {
    id: "satellite",
    label: "Satellite Imagery",
    tileUrl:
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    icon: Globe,
    attribution:
      "© Esri, Maxar, Earthstar Geographics",
  },
  {
    id: "terrain",
    label: "Terrain / Elevation",
    tileUrl:
      "https://tile.opentopomap.org/{z}/{x}/{y}.png",
    icon: Mountain,
    attribution:
      "© OpenTopoMap, © OpenStreetMap contributors",
  },
  {
    id: "standard",
    label: "Standard OSM",
    tileUrl:
      "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    icon: MapIcon,
    attribution:
      "© OpenStreetMap contributors",
  },
];

interface BasemapSwitcherProps {
  currentBasemap: BasemapType;
  onChangeBasemap: (type: BasemapType) => void;
}

export function BasemapSwitcher({
  currentBasemap,
  onChangeBasemap,
}: BasemapSwitcherProps) {
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (
        ref.current &&
        !ref.current.contains(e.target as Node)
      ) {
        setIsOpen(false);
      }
    }

    document.addEventListener(
      "mousedown",
      handleClickOutside
    );

    return () => {
      document.removeEventListener(
        "mousedown",
        handleClickOutside
      );
    };
  }, []);

  const currentOption =
    BASEMAP_OPTIONS.find(
      (b) => b.id === currentBasemap
    ) || BASEMAP_OPTIONS[0];

  const Icon = currentOption.icon;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 rounded-lg border border-[#26313d] bg-[#121821]/95 px-3 py-1.5 text-xs font-medium text-[#f3f6f8] shadow-lg backdrop-blur-md transition hover:border-[#3a4755] hover:bg-[#18212c]"
        title="Switch Basemap Style"
      >
        <Icon
          size={14}
          className="text-cyan-400"
        />

        <span className="hidden sm:inline">
          {currentOption.label}
        </span>

        <ChevronDown
          size={12}
          className={`text-[#64717f] transition-transform ${
            isOpen ? "rotate-180" : ""
          }`}
        />
      </button>

      {isOpen && (
        <div className="absolute right-0 top-full mt-2 w-48 rounded-xl border border-[#26313d] bg-[#121821] p-1.5 shadow-2xl backdrop-blur-xl z-50">
          <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#64717f] flex items-center gap-1.5">
            <Layers size={11} />
            Basemap Engine
          </div>

          <div className="mt-1 space-y-0.5">
            {BASEMAP_OPTIONS.map((opt) => {
              const OptIcon = opt.icon;
              const isSelected =
                opt.id === currentBasemap;

              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    onChangeBasemap(opt.id);
                    setIsOpen(false);
                  }}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                    isSelected
                      ? "bg-[#18212c] font-semibold text-[#f3f6f8] border border-[#3a4755]"
                      : "text-[#9aa7b4] hover:bg-[#18212c]/60 hover:text-[#f3f6f8]"
                  }`}
                >
                  <OptIcon
                    size={14}
                    className={
                      isSelected
                        ? "text-cyan-400"
                        : "text-[#64717f]"
                    }
                  />

                  <span>{opt.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}