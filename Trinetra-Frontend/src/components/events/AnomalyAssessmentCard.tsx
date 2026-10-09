import type { AnomalyAssessment } from "../../types/event";
import { AlertCircle } from "lucide-react";

interface AnomalyAssessmentCardProps {
  anomaly: AnomalyAssessment;
}

export function AnomalyAssessmentCard({ anomaly }: AnomalyAssessmentCardProps) {
  const getBadgeStyle = (rating: string) => {
    if (rating === "CRITICAL" || rating === "HIGH") {
      return "bg-red-500/10 text-red-400 border-red-500/30";
    }
    if (rating === "MODERATE") {
      return "bg-amber-500/10 text-amber-400 border-amber-500/30";
    }
    return "bg-emerald-500/10 text-emerald-400 border-emerald-500/30";
  };

  const dimensions = [
    {
      dim: "Persistence",
      rating: anomaly.persistence,
      desc: "Multi-orbit duration vs diurnal cooldown",
    },
    {
      dim: "Intensity",
      rating: anomaly.intensity,
      desc: "Peak radiative power exceedance ratio",
    },
    {
      dim: "Temporal",
      rating: anomaly.temporal,
      desc: "Off-cycle / nighttime combustion profile",
    },
    {
      dim: "Spatial",
      rating: anomaly.spatial,
      desc: "Footprint dispersion vs point emission",
    },
  ];

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <AlertCircle size={16} className="text-amber-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Anomaly Assessment (Dimensional Matrix)
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Evaluated independently from classification to assess deviation severity
          </p>
        </div>

        {/* Overall Rolled Rating Badge */}
        <div className="flex items-center gap-2">
          <span className="text-xs text-[#9aa7b4]">Overall Rolled Rating:</span>
          <span
            className={`rounded-lg border px-3 py-1 text-xs font-black uppercase tracking-wider ${getBadgeStyle(
              anomaly.overallRating
            )}`}
          >
            {anomaly.overallRating} ANOMALY
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {dimensions.map((d) => (
          <div
            key={d.dim}
            className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3 flex flex-col justify-between"
          >
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
                {d.dim}
              </div>
              <div className="mt-2">
                <span
                  className={`inline-block rounded border px-2.5 py-1 text-xs font-black uppercase tracking-wider ${getBadgeStyle(
                    d.rating
                  )}`}
                >
                  {d.rating}
                </span>
              </div>
            </div>
            <div className="mt-3 border-t border-[#26313d]/60 pt-1.5 text-[10px] text-[#9aa7b4]">
              {d.desc}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
