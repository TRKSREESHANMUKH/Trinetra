/* eslint-disable react-refresh/only-export-components */
import type { RiskLevel, Classification } from "../../types/event";
import { Filter, X, RotateCcw } from "lucide-react";

export interface MapFilterState {
  risk: RiskLevel | "All";
  classification: Classification | "All";
  facilityType: string | "All";
  minConfidence: number;
  minFRP: number;
  persistentOnly: boolean;
}

export const initialFilterState: MapFilterState = {
  risk: "All",
  classification: "All",
  facilityType: "All",
  minConfidence: 0,
  minFRP: 0,
  persistentOnly: false,
};

interface MapFiltersProps {
  filters: MapFilterState;
  onChangeFilters: (newFilters: MapFilterState) => void;
  resultCount: number;
}

export function MapFilters({
  filters,
  onChangeFilters,
  resultCount,
}: MapFiltersProps) {
  const update = <K extends keyof MapFilterState>(key: K, value: MapFilterState[K]) => {
    onChangeFilters({ ...filters, [key]: value });
  };

  const clearAll = () => {
    onChangeFilters(initialFilterState);
  };

  // Count active non-default filters
  const activeChips: { key: keyof MapFilterState; label: string }[] = [];
  if (filters.risk !== "All") activeChips.push({ key: "risk", label: `Risk: ${filters.risk}` });
  if (filters.classification !== "All") activeChips.push({ key: "classification", label: `Class: ${filters.classification}` });
  if (filters.facilityType !== "All") activeChips.push({ key: "facilityType", label: `Facility: ${filters.facilityType}` });
  if (filters.minConfidence > 0) activeChips.push({ key: "minConfidence", label: `Conf >= ${filters.minConfidence}%` });
  if (filters.minFRP > 0) activeChips.push({ key: "minFRP", label: `FRP >= ${filters.minFRP} MW` });
  if (filters.persistentOnly) activeChips.push({ key: "persistentOnly", label: "Persistent Only" });

  return (
    <div className="absolute left-4 right-4 top-3 z-50">
      <div className="rounded-xl border border-[#26313d] bg-[#121821]/95 p-2.5 shadow-2xl backdrop-blur-md">
        {/* Main Filter Row */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="hidden lg:flex items-center gap-1.5 px-2 text-xs font-bold text-[#64717f] uppercase tracking-wider">
            <Filter size={13} className="text-cyan-400" />
            <span>Filters</span>
          </div>

          {/* Risk Filter */}
          <select
            value={filters.risk}
            onChange={(e) => update("risk", e.target.value as RiskLevel | "All")}
            className="h-8 rounded-lg border border-[#26313d] bg-[#18212c] px-2.5 text-xs font-medium text-[#f3f6f8] outline-none transition hover:border-[#3a4755] focus:border-[#64717f]"
          >
            <option value="All">Risk: All</option>
            <option value="Critical">Risk: Critical</option>
            <option value="High">Risk: High</option>
            <option value="Moderate">Risk: Moderate</option>
            <option value="Low">Risk: Low</option>
          </select>

          {/* Classification Filter */}
          <select
            value={filters.classification}
            onChange={(e) => update("classification", e.target.value as Classification | "All")}
            className="h-8 rounded-lg border border-[#26313d] bg-[#18212c] px-2.5 text-xs font-medium text-[#f3f6f8] outline-none transition hover:border-[#3a4755] focus:border-[#64717f]"
          >
            <option value="All">Class: All</option>
            <option value="Industrial">Industrial (●)</option>
            <option value="Wildfire">Wildfire (▲)</option>
            <option value="Agricultural">Agricultural (■)</option>
            <option value="Unknown">Unknown (◆)</option>
          </select>

          {/* Facility Type Filter */}
          <select
            value={filters.facilityType}
            onChange={(e) => update("facilityType", e.target.value)}
            className="h-8 rounded-lg border border-[#26313d] bg-[#18212c] px-2.5 text-xs font-medium text-[#f3f6f8] outline-none transition hover:border-[#3a4755] focus:border-[#64717f]"
          >
            <option value="All">Facility Type: All</option>
            <option value="Thermal Power">Thermal Power</option>
            <option value="Steel & Metallurgy">Steel & Metallurgy</option>
            <option value="Pharmaceutical">Pharmaceutical</option>
            <option value="Cement & Minerals">Cement & Minerals</option>
          </select>

          {/* Confidence */}
          <select
            value={filters.minConfidence}
            onChange={(e) => update("minConfidence", Number(e.target.value))}
            className="h-8 rounded-lg border border-[#26313d] bg-[#18212c] px-2 text-xs font-medium text-[#f3f6f8] outline-none"
          >
            <option value={0}>Confidence: Any</option>
            <option value={75}>Confidence &gt;= 75%</option>
            <option value={90}>Confidence &gt;= 90%</option>
          </select>

          {/* FRP */}
          <select
            value={filters.minFRP}
            onChange={(e) => update("minFRP", Number(e.target.value))}
            className="h-8 rounded-lg border border-[#26313d] bg-[#18212c] px-2 text-xs font-medium text-[#f3f6f8] outline-none"
          >
            <option value={0}>FRP: Any</option>
            <option value={30}>FRP &gt;= 30 MW</option>
            <option value={80}>FRP &gt;= 80 MW</option>
            <option value={150}>FRP &gt;= 150 MW</option>
          </select>

          {/* Persistent checkbox */}
          <label className="flex items-center gap-1.5 text-xs text-[#9aa7b4] cursor-pointer px-1">
            <input
              type="checkbox"
              checked={filters.persistentOnly}
              onChange={(e) => update("persistentOnly", e.target.checked)}
              className="rounded border-[#26313d] bg-[#18212c] text-cyan-500 focus:ring-0"
            />
            <span>Persistent Only</span>
          </label>

          {/* Right Status Result Counter */}
          <div className="ml-auto flex items-center gap-2">
            <span className="rounded-md bg-[#18212c] border border-[#26313d] px-2.5 py-1 text-xs font-semibold text-[#f3f6f8]">
              Showing {resultCount} events
            </span>
          </div>
        </div>

        {/* Active Filter Chips */}
        {activeChips.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-[#26313d] pt-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-[#64717f] mr-1">
              Active:
            </span>
            {activeChips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() => update(chip.key, initialFilterState[chip.key])}
                className="flex items-center gap-1 rounded-md border border-[#26313d] bg-[#18212c] px-2 py-0.5 text-[11px] font-medium text-[#f3f6f8] hover:border-red-500/50 hover:bg-red-500/10 transition"
              >
                <span>{chip.label}</span>
                <X size={11} className="text-[#64717f] hover:text-red-400" />
              </button>
            ))}
            <button
              type="button"
              onClick={clearAll}
              className="flex items-center gap-1 px-2 py-0.5 text-[11px] text-[#9aa7b4] hover:text-white transition ml-1"
            >
              <RotateCcw size={10} />
              <span>Clear all</span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
