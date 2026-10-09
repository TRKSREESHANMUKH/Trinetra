import type { EmergingRiskItem } from "../../types/dashboard";
import { TrendingUp, AlertOctagon, ArrowUpRight } from "lucide-react";
import { useNavigate } from "react-router-dom";

interface EmergingRiskCardProps {
  items: EmergingRiskItem[];
}

export function EmergingRiskCard({ items }: EmergingRiskCardProps) {
  const navigate = useNavigate();

  return (
    <div className="rounded-xl border border-orange-500/30 bg-[#121821] p-5 shadow-xl relative overflow-hidden">
      {/* Subtle top amber glow strip */}
      <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-amber-500 via-orange-500 to-red-600" />

      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2">
          <AlertOctagon size={16} className="text-orange-400" />
          <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
            Emerging Thermal Risks
          </h3>
        </div>
        <span className="rounded-full bg-orange-500/10 border border-orange-500/30 px-2 py-0.5 text-[10px] font-bold text-orange-400 uppercase">
          AI Predictive Trend
        </span>
      </div>
      <p className="text-xs text-[#9aa7b4] mb-4">
        Facilities and sectors trending upward (MODERATE → HIGH ↑↑) before disaster escalation
      </p>

      <div className="space-y-3">
        {items.map((item) => (
          <div
            key={item.id}
            onClick={() => navigate(`/map?search=${encodeURIComponent(item.district)}`)}
            className="group cursor-pointer rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3 hover:border-orange-500/50 hover:bg-[#18212c] transition"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-[#f3f6f8] group-hover:text-orange-300 transition">
                    {item.facilityOrRegion}
                  </span>
                </div>
                <div className="text-[11px] text-[#9aa7b4] mt-0.5">
                  District: {item.district} · Radiance: <strong className="text-orange-400 font-mono">{item.frp} MW</strong>
                </div>
              </div>

              {/* Transition Pill */}
              <div className="flex items-center gap-1.5 shrink-0 rounded bg-[#0b0f14] px-2 py-1 text-[10px] font-bold border border-[#26313d]">
                <span className="text-amber-400">{item.previousRisk}</span>
                <span className="text-[#64717f]">→</span>
                <span className="text-red-400 font-extrabold flex items-center">
                  {item.currentRisk} <TrendingUp size={11} className="ml-0.5" />
                </span>
              </div>
            </div>

            <p className="mt-2 text-[11px] text-[#d8dee4] leading-relaxed line-clamp-2 pl-2 border-l-2 border-orange-500/50">
              {item.trendReason}
            </p>

            <div className="mt-2 flex items-center justify-between text-[10px] text-[#64717f]">
              <span>Flagged {item.timeAgo}</span>
              <span className="flex items-center gap-1 text-cyan-400 group-hover:underline">
                Investigate <ArrowUpRight size={11} />
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
