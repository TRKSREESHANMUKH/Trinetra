import type { RiskAssessment } from "../../types/event";
import { RiskBadge } from "../common/RiskBadge";
import { ShieldAlert, TrendingUp, AlertTriangle } from "lucide-react";

interface RiskAssessmentCardProps {
  risk: RiskAssessment;
}

export function RiskAssessmentCard({ risk }: RiskAssessmentCardProps) {
  return (
    <div className="rounded-xl border border-red-500/30 bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert size={16} className="text-red-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Risk Assessment & Escalation Factors
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Composite threat rating weighting intensity, vulnerability exposure, and facility criticality
          </p>
        </div>

        <div className="flex items-center gap-3">
          <RiskBadge risk={risk.level} />
          <div className="flex items-center gap-1 text-xs font-mono text-red-400 font-bold">
            <TrendingUp size={13} />
            <span>Trend: {risk.trend}</span>
          </div>
        </div>
      </div>

      {/* Score gauge & Factors checklist */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Left score callout */}
        <div className="rounded-lg border border-[#26313d] bg-[#0b0f14]/60 p-4 flex flex-col items-center justify-center text-center">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Calculated Risk Index
          </div>
          <div className="mt-2 text-4xl sm:text-5xl font-black text-red-400 font-mono">
            {risk.score.toFixed(2)}
            <span className="text-sm font-normal text-[#64717f]">/100</span>
          </div>
          <div className="mt-2 text-xs font-bold text-[#f3f6f8] uppercase tracking-wider">
            {risk.level} Incident Priority
          </div>
          <p className="mt-1 text-[10px] text-[#9aa7b4] max-w-[200px]">
            Requires district emergency protocol coordination
          </p>
        </div>

        {/* Right checklist */}
        <div className="lg:col-span-2 space-y-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f] mb-1">
            Contributing Risk Factors (Weighted Checklist)
          </div>
          <div className="space-y-2">
            {risk.factors.map((factor, idx) => (
              <div
                key={idx}
                className="flex items-start justify-between gap-3 rounded-lg border border-[#26313d] bg-[#18212c]/60 p-2.5"
              >
                <div className="flex items-start gap-2.5">
                  <AlertTriangle
                    size={15}
                    className={
                      factor.severity === "HIGH"
                        ? "text-red-400 shrink-0 mt-0.5"
                        : "text-amber-400 shrink-0 mt-0.5"
                    }
                  />
                  <div>
                    <div className="text-xs font-bold text-[#f3f6f8]">{factor.label}</div>
                    <div className="text-[11px] text-[#9aa7b4] mt-0.5">{factor.description}</div>
                  </div>
                </div>
                <span
                  className={`text-[9px] font-black uppercase px-2 py-0.5 rounded border shrink-0 ${
                    factor.severity === "HIGH"
                      ? "border-red-500/30 bg-red-500/10 text-red-400"
                      : "border-amber-500/30 bg-amber-500/10 text-amber-400"
                  }`}
                >
                  {factor.severity}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
