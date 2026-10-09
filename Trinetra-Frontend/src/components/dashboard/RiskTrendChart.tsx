import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";
import type { RiskTrendPoint } from "../../types/dashboard";
import { ShieldAlert } from "lucide-react";

interface RiskTrendChartProps {
  data: RiskTrendPoint[];
}

export function RiskTrendChart({ data }: RiskTrendChartProps) {
  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg">
      <div className="flex items-center justify-between mb-4">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert size={15} className="text-red-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Risk Trend (Severity Breakdown)
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Tracks whether dangerous thermal risk is escalating over time
          </p>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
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
            <Legend
              verticalAlign="top"
              height={36}
              iconType="circle"
              wrapperStyle={{ fontSize: "11px", paddingTop: "0px" }}
            />
            <Area
              type="monotone"
              dataKey="Critical"
              stackId="1"
              stroke="#ef4444"
              fill="#ef4444"
              fillOpacity={0.8}
            />
            <Area
              type="monotone"
              dataKey="High"
              stackId="1"
              stroke="#f97316"
              fill="#f97316"
              fillOpacity={0.65}
            />
            <Area
              type="monotone"
              dataKey="Moderate"
              stackId="1"
              stroke="#eab308"
              fill="#eab308"
              fillOpacity={0.5}
            />
            <Area
              type="monotone"
              dataKey="Low"
              stackId="1"
              stroke="#22c55e"
              fill="#22c55e"
              fillOpacity={0.35}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
