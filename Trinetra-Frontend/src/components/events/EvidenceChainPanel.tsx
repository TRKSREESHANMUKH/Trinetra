import { Link2 } from "lucide-react";

const stages = [
  "Detection",
  "Classification",
  "Facility Match",
  "Historical Baseline",
  "Anomaly Rating",
  "Risk Score",
  "Alert Broadcast",
];

export function EvidenceChainPanel() {
  return (
    <div className="w-full min-w-0 rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg">
      {/* Header */}
      <div className="border-b border-[#26313d] pb-3">
        <div className="flex items-center gap-2">
          <Link2 size={16} className="shrink-0 text-cyan-400" />

          <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
            Multi-Modal Evidence Chain
          </h3>
        </div>

        <p className="mt-1 text-xs text-[#9aa7b4]">
          End-to-end evidence pipeline: Detection → Classification → Facility
          → Historical → Anomaly → Risk → Alert
        </p>
      </div>

      {/* Evidence Chain */}
      <div className="mt-4 w-full min-w-0 rounded-xl border border-[#26313d] bg-[#0b0f14] p-3">
        <div className="flex w-full min-w-0 flex-wrap items-center gap-y-3">
          {stages.map((stage, index) => (
            <div
              key={stage}
              className="flex min-w-0 items-center"
            >
              <div className="flex min-w-0 items-center gap-1.5">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-cyan-500/20 font-mono text-[10px] font-bold text-cyan-400">
                  {index + 1}
                </span>

                <span className="whitespace-nowrap text-[11px] font-bold text-[#f3f6f8]">
                  {stage}
                </span>
              </div>

              {index < stages.length - 1 && (
                <span className="mx-2 shrink-0 text-xs text-[#64717f]">
                  →
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}