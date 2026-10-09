import { useNavigate } from "react-router-dom";
import type { RegionalRiskEntry } from "../../types/dashboard";
import { BarChart2, ArrowRight } from "lucide-react";

interface RegionalRiskRankingProps {
  data: RegionalRiskEntry[];
}

export function RegionalRiskRanking({ data }: RegionalRiskRankingProps) {
  const navigate = useNavigate();

  const getRiskColor = (level: string) => {
    if (level === "Critical") return "bg-red-500 text-red-400";
    if (level === "High") return "bg-orange-500 text-orange-400";
    if (level === "Moderate") return "bg-amber-500 text-amber-400";
    return "bg-emerald-500 text-emerald-400";
  };

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg flex flex-col justify-between">
      <div>
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <BarChart2 size={15} className="text-amber-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Regional Risk Ranking
            </h3>
          </div>
          <span className="text-[10px] uppercase font-bold text-[#64717f]">
            Telangana Districts
          </span>
        </div>
        <p className="text-xs text-[#9aa7b4] mb-4">
          Click district to drill-down into local incident hotspots
        </p>

        {/* Ranked Bar List */}
        <div className="space-y-3">
          {data.map((entry, index) => {
            const riskColor = getRiskColor(entry.riskLevel);
            const barWidth = `${Math.min(100, Math.max(15, (entry.riskScore / 100) * 100))}%`;

            return (
              <div
                key={entry.id}
                onClick={() => navigate(`/map?district=${entry.name}`)}
                className="group cursor-pointer space-y-1 rounded-lg p-1.5 hover:bg-[#18212c] transition"
              >
                <div className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] font-bold text-[#64717f]">
                      0{index + 1}
                    </span>
                    <span className="font-semibold text-[#f3f6f8] group-hover:text-cyan-400 transition">
                      {entry.name}
                    </span>
                    <span className={`text-[9px] font-bold uppercase px-1 py-0.1 rounded ${riskColor} bg-opacity-10 border border-current`}>
                      {entry.riskLevel}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 font-mono text-[11px] text-[#9aa7b4]">
                    <span>{entry.activeEvents} events</span>
                    <span>·</span>
                    <span className="text-[#f3f6f8] font-bold">{entry.totalFRP} MW</span>
                  </div>
                </div>

                {/* Progress Bar */}
                <div className="h-2 w-full overflow-hidden rounded-full bg-[#0b0f14] border border-[#26313d]">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${riskColor.split(" ")[0]}`}
                    style={{ width: barWidth }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="border-t border-[#26313d] pt-3 mt-4 flex items-center justify-between text-[11px] text-[#64717f]">
        <span>Drill-down: District → Facility → Events</span>
        <span className="flex items-center gap-1 text-cyan-400 hover:text-cyan-300 font-medium cursor-pointer" onClick={() => navigate("/map")}>
          View on Live Map <ArrowRight size={11} />
        </span>
      </div>
    </div>
  );
}
