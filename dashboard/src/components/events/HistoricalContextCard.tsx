import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import type { HistoricalContext } from "../../types/event";
import { History, Info, AlertTriangle } from "lucide-react";
import { Tooltip } from "../common/Tooltip";

interface HistoricalContextCardProps {
  historical: HistoricalContext;
}

export function HistoricalContextCard({ historical }: HistoricalContextCardProps) {
  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <History size={16} className="text-cyan-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Historical Context & Baseline Deviation
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            90-day facility historical baseline comparison vs current thermal anomaly
          </p>
        </div>

        {/* Mandatory Assessment Badge with Tooltip */}
        <div className="flex items-center gap-2">
          <Tooltip
            content="Unusual does not automatically mean dangerous; baseline deviation reflects abnormal thermal output requiring investigation."
            position="left"
          >
            <div className="flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1 text-xs font-bold text-amber-300 cursor-help">
              <AlertTriangle size={13} />
              <span>Historical assessment: {historical.assessment}</span>
              <Info size={12} className="text-[#9aa7b4]" />
            </div>
          </Tooltip>
        </div>
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Baseline Deviation
          </div>
          <div className="mt-1 text-2xl font-black text-red-400 font-mono">
            {historical.deviationMultiple}x
          </div>
          <div className="text-[10px] text-[#9aa7b4] mt-0.5">Above typical envelope</div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Current vs Typical FRP
          </div>
          <div className="mt-1 text-base font-bold text-[#f3f6f8] font-mono">
            <span className="text-red-400">{historical.currentPeakFRP} MW</span>
            <span className="text-[#64717f] mx-1">/</span>
            <span className="text-[#9aa7b4]">{historical.typicalFRP} MW</span>
          </div>
          <div className="text-[10px] text-[#9aa7b4] mt-0.5">Peak vs Historical Mean</div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Current vs Typical Duration
          </div>
          <div className="mt-1 text-base font-bold text-[#f3f6f8] font-mono">
            <span className="text-orange-400">{historical.currentDurationHours}h</span>
            <span className="text-[#64717f] mx-1">/</span>
            <span className="text-[#9aa7b4]">{historical.typicalDurationHours}h</span>
          </div>
          <div className="text-[10px] text-[#9aa7b4] mt-0.5">Continuous hours</div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Similar Events (90d)
          </div>
          <div className="mt-1 text-2xl font-black text-cyan-400 font-mono">
            {historical.similarEvents90d}
          </div>
          <div className="text-[10px] text-[#9aa7b4] mt-0.5">Logged in parcel history</div>
        </div>
      </div>

      {/* Shaded Baseline Comparison Chart */}
      <div className="h-52 w-full pt-2">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={historical.baselinePoints} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#26313d" vertical={false} />
            <XAxis dataKey="hour" stroke="#64717f" fontSize={11} tickFormatter={(h) => `T+${h}h`} />
            <YAxis stroke="#64717f" fontSize={11} />
            <RechartsTooltip
              contentStyle={{
                backgroundColor: "#121821",
                borderColor: "#26313d",
                borderRadius: "8px",
                fontSize: "12px",
                color: "#f3f6f8",
              }}
            />
            {/* Shaded baseline band */}
            <Area
              type="monotone"
              dataKey="baselineFRP"
              name="90d Baseline Envelope (MW)"
              stroke="#64717f"
              strokeDasharray="4 4"
              fill="#64717f"
              fillOpacity={0.15}
            />
            {/* Observed Spike */}
            <Area
              type="monotone"
              dataKey="observedFRP"
              name="Observed Radiance (MW)"
              stroke="#ef4444"
              strokeWidth={2.5}
              fill="#ef4444"
              fillOpacity={0.3}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
