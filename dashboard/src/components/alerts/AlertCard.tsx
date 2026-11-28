import type { ThermalAlert } from "../../types/alert";
import { RiskBadge } from "../common/RiskBadge";
import { StatusBadge } from "../common/StatusBadge";
import { ArrowRight, CheckCircle2, Factory, Flame, Clock, MapPin, Check } from "lucide-react";
import { useNavigate } from "react-router-dom";

interface AlertCardProps {
  alert: ThermalAlert;
  onAcknowledgeClick: (alert: ThermalAlert) => void;
}

export function AlertCard({ alert, onAcknowledgeClick }: AlertCardProps) {
  const navigate = useNavigate();

  const stripColor =
    alert.severity === "Critical"
      ? "bg-red-500"
      : alert.severity === "High"
      ? "bg-orange-500"
      : alert.severity === "Moderate"
      ? "bg-amber-500"
      : "bg-emerald-500";

  return (
    <div className="group relative flex flex-col rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg transition-all hover:border-[#3a4755] hover:shadow-2xl">
      {/* Left severity color strip (locked requirement: never full card coloring) */}
      <div className={`absolute left-0 top-0 bottom-0 w-1.5 rounded-l-xl ${stripColor}`} />

      {/* Top row: Badges, Event ID & Time */}
      <div className="flex flex-wrap items-center justify-between gap-2 pl-2">
        <div className="flex items-center gap-2">
          {/* Severity and Status kept strictly separate */}
          <RiskBadge risk={alert.severity} size="sm" />
          <StatusBadge status={alert.status} size="sm" />
          <span className="rounded bg-[#18212c] px-2 py-0.5 text-[11px] font-medium text-[#9aa7b4] border border-[#26313d]">
            {alert.classification} (●)
          </span>
        </div>

        <div className="flex items-center gap-3 text-xs text-[#64717f] font-mono">
          <span className="font-semibold text-cyan-400">{alert.id}</span>
          <span>·</span>
          <span>EVT: {alert.eventId}</span>
          <span>·</span>
          <span className="flex items-center gap-1 text-[#9aa7b4]">
            <Clock size={12} /> 14m ago
          </span>
        </div>
      </div>

      {/* Title and Facility Info */}
      <div className="mt-3 pl-2">
        <h3 className="text-base font-bold text-[#f3f6f8] group-hover:text-cyan-400 transition">
          {alert.title}
        </h3>

        <div className="mt-1.5 flex flex-wrap items-center gap-4 text-xs text-[#9aa7b4]">
          <span className="flex items-center gap-1 font-semibold text-[#f3f6f8]">
            <Factory size={14} className="text-amber-400" />
            {alert.facilityName}
          </span>
          <span className="flex items-center gap-1">
            <MapPin size={13} className="text-[#64717f]" />
            {alert.district}, {alert.state}
          </span>
          <span className="flex items-center gap-1 font-mono text-orange-400 font-bold">
            <Flame size={13} /> {alert.frp} MW FRP
          </span>
        </div>
      </div>

      {/* "Why this alert?" evidence checklist */}
      <div className="mt-4 rounded-lg border border-[#26313d]/60 bg-[#0b0f14]/50 p-3 pl-4 ml-2">
        <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 mb-1.5">
          Why this alert? (Evidence Checklist)
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {alert.whyBullets.map((bullet, idx) => (
            <div key={idx} className="flex items-start gap-2 text-xs text-[#d8dee4] leading-relaxed">
              <CheckCircle2 size={13} className="text-emerald-400 shrink-0 mt-0.5" />
              <span>{bullet}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Footer Actions */}
      <div className="mt-4 border-t border-[#26313d] pt-3.5 pl-2 flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-[#64717f]">
          {alert.status === "Acknowledged" && alert.acknowledgment ? (
            <span className="text-emerald-400 font-medium">
              ✓ Acknowledged by {alert.acknowledgment.officer} ({alert.acknowledgment.role})
            </span>
          ) : (
            <span>Assigned: {alert.assignedTo || "Unassigned District Unit"}</span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {alert.status === "New" && (
            <button
              type="button"
              onClick={() => onAcknowledgeClick(alert)}
              className="flex items-center gap-1.5 rounded-lg border border-purple-500/40 bg-purple-500/10 px-3 py-1.5 text-xs font-semibold text-purple-300 hover:bg-purple-500/20 transition"
            >
              <Check size={13} />
              <span>Acknowledge</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => navigate(`/events/${alert.eventId}`)}
            className="flex items-center gap-1.5 rounded-lg bg-orange-500 hover:bg-orange-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-md shadow-orange-500/20 transition"
          >
            <span>View Alert Details</span>
            <ArrowRight size={13} />
          </button>
        </div>
      </div>
    </div>
  );
}
