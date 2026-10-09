import { useAuth } from "../../features/authentication/AuthContext";
import { TrendingUp, Radio, RefreshCw, Compass } from "lucide-react";

interface DashboardHeaderProps {
  onRefresh?: () => void;
  isRefreshing?: boolean;
}

export function DashboardHeader({ onRefresh, isRefreshing }: DashboardHeaderProps) {
  const { user } = useAuth();

  const getScopeTitle = () => {
    if (user?.role === "National") return "NATIONAL SITUATION ROOM / India";
    if (user?.role === "District") return `INCIDENT COMMAND / ${user.scope.district || "Hyderabad"}`;
    if (user?.role === "IndustrialSafety") return `FACILITY OPERATIONS / ${user.scope.facilityName || "Ramagundam"}`;
    return "STATE OPERATIONS / Telangana";
  };

  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#26313d] pb-5">
      <div>
        <div className="flex items-center gap-2">
          <span className="flex h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
          <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 font-mono">
            {getScopeTitle()}
          </span>
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-[#f3f6f8]">
          Geospatial Thermal Risk Overview
        </h1>
        <div className="mt-1 flex items-center gap-3 text-xs text-[#9aa7b4]">
          <span className="flex items-center gap-1">
            <Compass size={13} className="text-[#64717f]" />
            <span>State Risk Level: <strong className="text-orange-400">HIGH (78/100)</strong></span>
          </span>
          <span className="text-[#64717f]">·</span>
          <span className="flex items-center gap-1 text-red-400 font-medium">
            <TrendingUp size={13} />
            <span>+8.4% thermal load vs previous 24h</span>
          </span>
        </div>
      </div>

      {/* Freshness Indicator & Manual Refresh */}
      <div className="flex items-center gap-3 self-start sm:self-auto">
        <div className="flex items-center gap-2 rounded-lg border border-[#26313d] bg-[#121821] px-3 py-1.5 text-xs text-[#9aa7b4]">
          <span className="flex items-center gap-1.5 font-bold text-emerald-400">
            <Radio size={12} className="animate-pulse" /> LIVE
          </span>
          <span className="text-[#64717f]">|</span>
          <span>Updated 2m ago</span>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing}
          className="flex items-center gap-1.5 rounded-lg border border-[#26313d] bg-[#18212c] px-3 py-1.5 text-xs font-semibold text-[#f3f6f8] transition hover:border-[#3a4755] hover:bg-[#202b37] disabled:opacity-50"
        >
          <RefreshCw size={12} className={isRefreshing ? "animate-spin text-cyan-400" : ""} />
          <span>Refresh</span>
        </button>
      </div>
    </div>
  );
}
