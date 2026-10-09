import type { ExposureMetrics } from "../../types/event";
import { Users, Hospital, Navigation, ShieldCheck, Home } from "lucide-react";

interface ExposureMetricsCardProps {
  exposure: ExposureMetrics;
}

export function ExposureMetricsCard({ exposure }: ExposureMetricsCardProps) {
  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Users size={16} className="text-cyan-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Public & Infrastructure Exposure Metrics
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Demographic, healthcare, and critical transit corridors within potential exposure zone
          </p>
        </div>

        <span className="rounded bg-[#18212c] px-2.5 py-1 text-[10px] font-mono text-cyan-400 border border-[#26313d]">
          Buffer Radius: 5.0 km
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {/* Population */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3.5">
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <Users size={12} className="text-cyan-400" />
            <span>Population (5km)</span>
          </div>
          <div className="mt-1 text-2xl font-black text-[#f3f6f8] font-mono">
            {exposure.populationWithin5km.toLocaleString()}
          </div>
          <div className="mt-1 text-[10px] text-[#9aa7b4]">Census 2021 Geogrid</div>
        </div>

        {/* Nearest Hospital */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3.5">
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <Hospital size={12} className="text-red-400" />
            <span>Nearest Hospital</span>
          </div>
          <div className="mt-1 text-2xl font-black text-red-400 font-mono">
            {exposure.nearestHospitalKm} <span className="text-xs font-normal text-[#64717f]">km</span>
          </div>
          <div className="mt-1 text-[10px] text-[#9aa7b4] truncate" title={exposure.hospitalName}>
            {exposure.hospitalName}
          </div>
        </div>

        {/* Nearest Highway */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3.5">
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <Navigation size={12} className="text-amber-400" />
            <span>Transit Corridor</span>
          </div>
          <div className="mt-1 text-2xl font-black text-amber-400 font-mono">
            {exposure.nearestHighwayM} <span className="text-xs font-normal text-[#64717f]">m</span>
          </div>
          <div className="mt-1 text-[10px] text-[#9aa7b4] truncate" title={exposure.highwayName}>
            {exposure.highwayName}
          </div>
        </div>

        {/* Critical Infra */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3.5">
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <ShieldCheck size={12} className="text-emerald-400" />
            <span>Critical Assets</span>
          </div>
          <div className="mt-1 text-2xl font-black text-[#f3f6f8] font-mono">
            {exposure.criticalInfraCount}
          </div>
          <div className="mt-1 text-[10px] text-[#9aa7b4]">Substations / Water / Gas</div>
        </div>
      </div>

      {/* Settlements tag row */}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <span className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
          <Home size={11} /> Nearby Settlements:
        </span>
        {exposure.nearbySettlements.map((s) => (
          <span
            key={s}
            className="rounded-md border border-[#26313d] bg-[#18212c] px-2 py-0.5 text-xs text-[#d8dee4]"
          >
            {s}
          </span>
        ))}
      </div>
    </div>
  );
}
