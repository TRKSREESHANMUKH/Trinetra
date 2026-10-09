import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";
import type { ClassificationDistributionPoint } from "../../types/dashboard";
import { PieChart as PieIcon } from "lucide-react";

interface ClassificationChartProps {
  data: ClassificationDistributionPoint[];
}

export function ClassificationChart({ data }: ClassificationChartProps) {
  const totalEvents = data.reduce((sum, item) => sum + item.count, 0);

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg flex flex-col justify-between">
      <div className="mb-2">
        <div className="flex items-center gap-2">
          <PieIcon size={15} className="text-cyan-400" />
          <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
            Events by Classification
          </h3>
        </div>
        <p className="mt-0.5 text-xs text-[#9aa7b4]">
          AI classification of active thermal anomalies
        </p>
      </div>

      <div className="relative h-48 w-full flex items-center justify-center">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              innerRadius={55}
              outerRadius={75}
              paddingAngle={4}
              dataKey="count"
            >
              {data.map((entry) => (
                <Cell key={`cell-${entry.name}`} fill={entry.color} stroke="#121821" strokeWidth={2} />
              ))}
            </Pie>
            <Tooltip
              contentStyle={{
                backgroundColor: "#121821",
                borderColor: "#26313d",
                borderRadius: "8px",
                fontSize: "12px",
                color: "#f3f6f8",
              }}
            />
          </PieChart>
        </ResponsiveContainer>

        {/* Center Total Count Callout */}
        <div className="absolute flex flex-col items-center justify-center pointer-events-none">
          <span className="text-xl font-extrabold text-[#f3f6f8]">
            {totalEvents.toLocaleString()}
          </span>
          <span className="text-[10px] uppercase font-bold text-[#64717f]">
            Total Events
          </span>
        </div>
      </div>

      {/* Breakdown Legend */}
      <div className="grid grid-cols-2 gap-2 border-t border-[#26313d] pt-3 text-xs">
        {data.map((item) => (
          <div key={item.name} className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: item.color }} />
              <span className="text-[#d8dee4] text-[11px] truncate">{item.name}</span>
            </div>
            <span className="font-semibold text-[#f3f6f8] text-[11px]">
              {item.percentage}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
