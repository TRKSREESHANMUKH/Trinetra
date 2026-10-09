import { TrendingUp, TrendingDown } from "lucide-react";
import type { KPICardData } from "../../types/dashboard";

interface KPICardProps {
  data: KPICardData;
  highlight?: "critical" | "high" | "normal";
}

export function KPICard({ data, highlight = "normal" }: KPICardProps) {
  const isUp = data.change >= 0;
  const isGood = data.isPositiveGood ? isUp : !isUp;

  const highlightBorder =
    highlight === "critical"
      ? "border-red-500/40 bg-red-500/5"
      : highlight === "high"
      ? "border-orange-500/30 bg-orange-500/5"
      : "border-[#26313d] bg-[#121821]";

  return (
    <div
      className={`relative flex flex-col justify-between rounded-xl border p-4 shadow-lg transition-all hover:border-[#3a4755] ${highlightBorder}`}
    >
      <div>
        <div className="text-[11px] font-bold uppercase tracking-wider text-[#9aa7b4]">
          {data.label}
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl sm:text-3xl font-extrabold tracking-tight text-[#f3f6f8]">
            {data.value.toLocaleString()}
          </span>
          {data.unit && (
            <span className="text-xs text-[#64717f] font-mono">{data.unit}</span>
          )}
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between border-t border-[#26313d]/60 pt-2 text-xs">
        <div
          className={`flex items-center gap-1 font-bold ${
            isGood ? "text-emerald-400" : "text-red-400"
          }`}
        >
          {isUp ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
          <span>
            {isUp ? "+" : ""}
            {data.change}%
          </span>
        </div>
        <span className="text-[10px] text-[#64717f] truncate max-w-[130px]">
          {data.sublabel}
        </span>
      </div>
    </div>
  );
}
