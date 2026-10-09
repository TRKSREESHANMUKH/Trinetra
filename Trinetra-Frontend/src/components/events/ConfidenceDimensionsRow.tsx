import type { ConfidenceDimensions } from "../../types/event";
import { Brain, Factory, Gauge, ShieldAlert } from "lucide-react";

interface ConfidenceDimensionsRowProps {
  dimensions: ConfidenceDimensions;
}

export function ConfidenceDimensionsRow({ dimensions }: ConfidenceDimensionsRowProps) {
  const cards = [
    {
      label: "Classification Confidence",
      value: dimensions.classification,
      icon: Brain,
      color: "text-purple-400 border-purple-500/30 bg-purple-500/5",
      detail: "ML posterior probability",
    },
    {
      label: "Facility Match Confidence",
      value: dimensions.facilityMatch,
      icon: Factory,
      color: "text-cyan-400 border-cyan-500/30 bg-cyan-500/5",
      detail: "Cadastral polygon intersect",
    },
    {
      label: "Anomaly Assessment",
      value: dimensions.anomalyAssessment,
      icon: Gauge,
      color: "text-amber-400 border-amber-500/30 bg-amber-500/5",
      detail: "Deviation from seasonal mean",
    },
    {
      label: "Risk Assessment Confidence",
      value: dimensions.riskAssessment,
      icon: ShieldAlert,
      color: "text-red-400 border-red-500/30 bg-red-500/5",
      detail: "Vulnerability & exposure matrix",
    },
  ];

  return (
    <div className="space-y-2">
      <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
        Separated Confidence Dimensions (Multi-Index Evaluation)
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <div
              key={c.label}
              className={`rounded-xl border p-4 shadow-lg flex flex-col justify-between ${c.color}`}
            >
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#9aa7b4]">
                  {c.label}
                </span>
                <Icon size={16} />
              </div>

              <div className="mt-3">
                <div className="text-2xl sm:text-3xl font-black text-[#f3f6f8] font-mono">
                  {c.value}%
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[#0b0f14]">
                  <div
                    className="h-full rounded-full bg-current opacity-80"
                    style={{ width: `${c.value}%` }}
                  />
                </div>
              </div>

              <div className="mt-2 text-[10px] text-[#64717f] truncate">{c.detail}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
