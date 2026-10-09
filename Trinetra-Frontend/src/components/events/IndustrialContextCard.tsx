import type { FacilityRelation } from "../../types/event";
import { Factory, Info, Shield } from "lucide-react";
import { Tooltip } from "../common/Tooltip";

interface IndustrialContextCardProps {
  relation: FacilityRelation;
}

export function IndustrialContextCard({ relation }: IndustrialContextCardProps) {
  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div className="flex items-center gap-2">
          <Factory size={16} className="text-amber-400" />
          <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
            Industrial Cadastral Context
          </h3>
        </div>

        {/* Mandatory Spatial Tooltip per architecture requirement */}
        <Tooltip
          content="Proximity indicates spatial association only. It does not establish causation."
          position="left"
        >
          <div className="flex items-center gap-1.5 rounded-md border border-[#26313d] bg-[#18212c] px-2.5 py-1 text-[11px] text-[#9aa7b4] cursor-help">
            <Info size={13} className="text-cyan-400 shrink-0" />
            <span className="font-semibold text-cyan-300">Spatial Association Disclaimer</span>
          </div>
        </Tooltip>
      </div>

      {/* Grid of facility parameters */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Nearest Facility Name
          </div>
          <div className="mt-1 text-xs font-bold text-[#f3f6f8] truncate">
            {relation.facilityName}
          </div>
          <div className="mt-0.5 text-[10px] text-[#9aa7b4]">ID: {relation.facilityId}</div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Facility Category & Sector
          </div>
          <div className="mt-1 text-xs font-bold text-amber-400 truncate">
            {relation.category}
          </div>
          <div className="mt-0.5 text-[10px] text-[#9aa7b4]">Red Category Industrial Unit</div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Cadastral Boundary Distance
          </div>
          <div className="mt-1 flex items-baseline gap-1 text-xs font-bold text-[#f3f6f8] font-mono">
            <span className="text-base text-cyan-400">{relation.distance_m}</span>
            <span>meters</span>
          </div>
          <div className="mt-0.5 text-[10px] font-semibold text-emerald-400">
            {relation.insideBoundary ? "Inside Licensed Boundary (YES)" : "Outside Perimeter (NO)"}
          </div>
        </div>

        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Operating Agency & Cluster
          </div>
          <div className="mt-1 text-xs font-bold text-[#f3f6f8] truncate">
            {relation.operator}
          </div>
          <div className="mt-0.5 text-[10px] text-[#9aa7b4]">
            {relation.nearbyFacilityCount} nearby industrial parcels
          </div>
        </div>
      </div>

      {/* Mandatory explicit notice banner */}
      <div className="flex items-center gap-2 rounded-lg border border-[#26313d] bg-[#0b0f14] p-2.5 text-[11px] text-[#9aa7b4]">
        <Shield size={14} className="text-cyan-400 shrink-0" />
        <span>
          <strong>Official Notice:</strong> Proximity indicates spatial association only. It does not establish causation. Operational confirmation requires ground inspection or telemetry verification.
        </span>
      </div>
    </div>
  );
}
