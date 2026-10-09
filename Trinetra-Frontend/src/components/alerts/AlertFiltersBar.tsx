import { Search, RotateCcw } from "lucide-react";
import type { AlertFilters, AlertSeverity, AlertStatus } from "../../types/alert";
import type { Classification } from "../../types/event";

interface AlertFiltersBarProps {
  filters: AlertFilters;
  onChangeFilters: (newFilters: AlertFilters) => void;
  severityCounts: Record<string, number>;
}

export function AlertFiltersBar({
  filters,
  onChangeFilters,
  severityCounts,
}: AlertFiltersBarProps) {
  const update = <K extends keyof AlertFilters>(key: K, value: AlertFilters[K]) => {
    onChangeFilters({ ...filters, [key]: value });
  };

  const clearFilters = () => {
    onChangeFilters({
      search: "",
      severity: "All",
      status: "All",
      classification: "All",
      facilityType: "All",
      age: "All",
    });
  };

  const severityTabs: (AlertSeverity | "All")[] = ["All", "Critical", "High", "Moderate", "Low"];

  return (
    <div className="space-y-3">
      {/* Top Search Bar */}
      <div className="relative w-full">
        <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#64717f]" />
        <input
          type="text"
          value={filters.search || ""}
          onChange={(e) => update("search", e.target.value)}
          placeholder="Search alert ID, event ID, facility or location..."
          className="w-full rounded-xl border border-[#26313d] bg-[#121821] py-3 pl-10 pr-4 text-xs sm:text-sm text-[#f3f6f8] placeholder:text-[#64717f] outline-none transition focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
        />
      </div>

      {/* Severity Tabs Row */}
      <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-wrap items-center bg-[#0b0f14] p-1 rounded-xl border border-[#26313d] gap-1">
          {severityTabs.map((sev) => {
            const isSelected = (filters.severity || "All") === sev;
            const count = severityCounts[sev] || 0;

            const tabColors = {
              All: "text-[#f3f6f8]",
              Critical: "text-red-400",
              High: "text-orange-400",
              Moderate: "text-amber-400",
              Low: "text-emerald-400",
            };

            return (
              <button
                key={sev}
                type="button"
                onClick={() => update("severity", sev)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                  isSelected
                    ? "bg-[#18212c] shadow-md border border-[#3a4755]"
                    : "text-[#9aa7b4] hover:text-[#f3f6f8]"
                } ${tabColors[sev]}`}
              >
                <span>{sev}</span>
                <span className="rounded bg-[#0b0f14] px-1.5 py-0.2 text-[10px] text-[#9aa7b4] font-mono">
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        {/* Secondary Filter Dropdowns */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={filters.status || "All"}
            onChange={(e) => update("status", e.target.value as AlertStatus | "All")}
            className="h-9 min-w-[136px] rounded-lg border border-[#26313d] bg-[#18212c] px-2.5 text-xs text-[#f3f6f8] outline-none"
          >
            <option value="All">All</option>
            <option value="New">New</option>
            <option value="Acknowledged">Acknowledged</option>
          </select>

          <select
            value={filters.classification || "All"}
            onChange={(e) => {
              const nextValue = e.target.value as Classification | "All";
              update("classification", nextValue === "Unknown" ? "Unknown" : nextValue);
            }}
            className="h-9 min-w-[140px] rounded-lg border border-[#26313d] bg-[#18212c] px-2.5 text-xs text-[#f3f6f8] outline-none"
          >
            <option value="All">All</option>
            <option value="Industrial">Industry</option>
            <option value="Agricultural">Agri</option>
            <option value="Wildfire">Wild</option>
            <option value="Unknown">Others</option>
          </select>

          <button
            type="button"
            onClick={clearFilters}
            className="flex items-center gap-1 text-xs text-[#64717f] hover:text-[#f3f6f8] px-2 py-1"
            title="Reset Filters"
          >
            <RotateCcw size={12} />
            <span>Reset</span>
          </button>
        </div>
      </div>
    </div>
  );
}
