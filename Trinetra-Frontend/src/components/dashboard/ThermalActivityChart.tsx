import { useState } from "react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import type { ThermalActivityPoint } from "../../types/dashboard";
import { Activity } from "lucide-react";

interface ThermalActivityChartProps {
  data: ThermalActivityPoint[];
  activeRange: string;
  onRangeChange: (range: string) => void;
}

export function ThermalActivityChart({
  data,
  activeRange,
  onRangeChange,
}: ThermalActivityChartProps) {
  const [metric, setMetric] = useState<"events" | "frp">("events");

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <Activity size={15} className="text-orange-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Thermal Activity Trend
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Radiative power and event frequencies detected by VIIRS sensor
          </p>
        </div>

        {/* Range switcher (24h / 7d / 30d / 90d) */}
        <div className="flex items-center gap-2">
          <div className="flex bg-[#0b0f14] p-0.5 rounded-lg border border-[#26313d]">
            <button
              onClick={() => setMetric("events")}
              className={`px-2 py-1 rounded text-[10px] font-semibold transition ${
                metric === "events" ? "bg-[#18212c] text-[#f3f6f8]" : "text-[#64717f]"
              }`}
            >
              Events
            </button>
            <button
              onClick={() => setMetric("frp")}
              className={`px-2 py-1 rounded text-[10px] font-semibold transition ${
                metric === "frp" ? "bg-[#18212c] text-[#f3f6f8]" : "text-[#64717f]"
              }`}
            >
              FRP (MW)
            </button>
          </div>

          <div className="flex bg-[#0b0f14] p-0.5 rounded-lg border border-[#26313d]">
            {(["24h", "7d", "30d", "90d"] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => onRangeChange(r)}
                className={`px-2 py-1 rounded text-[10px] font-bold uppercase transition ${
                  activeRange === r
                    ? "bg-orange-500/20 text-orange-400 border border-orange-500/30"
                    : "text-[#64717f] hover:text-[#f3f6f8]"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="thermalActivityGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#f97316" stopOpacity={0.4} />
                <stop offset="95%" stopColor="#f97316" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#26313d" vertical={false} />
            <XAxis
              dataKey="time"
              stroke="#64717f"
              fontSize={11}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              stroke="#64717f"
              fontSize={11}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: "#121821",
                borderColor: "#26313d",
                borderRadius: "8px",
                fontSize: "12px",
                color: "#f3f6f8",
              }}
            />
            <Area
              type="monotone"
              dataKey={metric === "events" ? "eventsCount" : "peakFRP"}
              name={metric === "events" ? "Active Events" : "Peak Radiance (MW)"}
              stroke="#f97316"
              strokeWidth={2}
              fillOpacity={1}
              fill="url(#thermalActivityGradient)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
