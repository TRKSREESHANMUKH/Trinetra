import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  ReferenceLine,
} from "recharts";
import type { EventDetail } from "../../types/event";
import { TrendingUp, Flame } from "lucide-react";

interface ThermalTimelineChartProps {
  event: EventDetail;
  activeObservationIndex?: number;
}

export function ThermalTimelineChart({
  event,
  activeObservationIndex = event.observations.length - 1,
}: ThermalTimelineChartProps) {
  const chartData = event.observations.map((obs, idx) => ({
    time: obs.timestamp,
    frp: obs.frp,
    temp: obs.brightnessTempK,
    satellite: obs.satellite,
    isActive: idx === activeObservationIndex,
  }));

  const activeObs = event.observations[activeObservationIndex] || event.observations[event.observations.length - 1];

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Flame size={16} className="text-orange-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Thermal Radiative Power (FRP) Timeline
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Chronological infrared radiative energy progression across satellite passes
          </p>
        </div>

        {/* Current Scrubber Value */}
        <div className="flex items-center gap-2">
          <span className="rounded bg-[#18212c] px-3 py-1 text-xs font-mono text-[#f3f6f8] border border-[#26313d]">
            Pass {activeObservationIndex + 1}/{event.observations.length}: <strong className="text-orange-400">{activeObs.frp} MW</strong> ({activeObs.timestamp} UTC)
          </span>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData} margin={{ top: 10, right: 20, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#26313d" vertical={false} />
            <XAxis dataKey="time" stroke="#64717f" fontSize={11} tickLine={false} />
            <YAxis stroke="#64717f" fontSize={11} tickLine={false} />
            <Tooltip
              contentStyle={{
                backgroundColor: "#121821",
                borderColor: "#26313d",
                borderRadius: "8px",
                fontSize: "12px",
                color: "#f3f6f8",
              }}
            />
            <ReferenceLine y={event.historicalContext.typicalFRP} stroke="#64717f" strokeDasharray="3 3" label={{ value: `Typical Baseline (${event.historicalContext.typicalFRP} MW)`, fill: "#9aa7b4", fontSize: 10, position: "top" }} />
            <Line
              type="monotone"
              dataKey="frp"
              name="Radiance (MW)"
              stroke="#f97316"
              strokeWidth={3}
              dot={{ fill: "#f97316", r: 4 }}
              activeDot={{ r: 7, stroke: "#ffffff", strokeWidth: 2 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Observation Stats Row */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 border-t border-[#26313d] pt-3 text-xs">
        <div className="p-2 rounded bg-[#18212c]/50">
          <div className="text-[10px] text-[#64717f] uppercase font-bold">Total Observations</div>
          <div className="text-sm font-bold text-[#f3f6f8] mt-0.5">{event.observationsCount}</div>
        </div>
        <div className="p-2 rounded bg-[#18212c]/50">
          <div className="text-[10px] text-[#64717f] uppercase font-bold">Peak Radiance</div>
          <div className="text-sm font-bold text-red-400 mt-0.5">{event.frp} MW</div>
        </div>
        <div className="p-2 rounded bg-[#18212c]/50">
          <div className="text-[10px] text-[#64717f] uppercase font-bold">Mean Intensity</div>
          <div className="text-sm font-bold text-orange-400 mt-0.5">{event.meanFRP} MW</div>
        </div>
        <div className="p-2 rounded bg-[#18212c]/50">
          <div className="text-[10px] text-[#64717f] uppercase font-bold">Radiative Trend</div>
          <div className="text-sm font-bold text-red-400 mt-0.5 flex items-center gap-1">
            <TrendingUp size={13} /> Increasing (+22%)
          </div>
        </div>
      </div>
    </div>
  );
}
