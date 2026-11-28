import { Link } from "react-router-dom";
import { RiskBadge } from "../common/RiskBadge";
import { StatusBadge } from "../common/StatusBadge";
import type { EventDetail } from "../../types/event";
import { ArrowLeft, MapPin, Calendar, Clock, Printer, Shield } from "lucide-react";

interface EventHeaderProps {
  event: EventDetail;
}

export function EventHeader({ event }: EventHeaderProps) {
  return (
    <div className="space-y-3 border-b border-[#26313d] pb-5">
      {/* Back button and operational metadata */}
      <div className="flex items-center justify-between">
        <Link
          to="/map"
          className="flex items-center gap-1.5 text-xs font-semibold text-[#9aa7b4] hover:text-cyan-400 transition"
        >
          <ArrowLeft size={14} />
          <span>Return to Live Map</span>
        </Link>

        <button
          type="button"
          onClick={() => window.print()}
          className="flex items-center gap-1 rounded-lg border border-[#26313d] bg-[#121821] px-2.5 py-1 text-xs text-[#9aa7b4] hover:text-[#f3f6f8]"
          title="Print Investigation Report"
        >
          <Printer size={13} />
          <span className="hidden sm:inline">Print</span>
        </button>
      </div>

      {/* Main Title, Badges & Timestamps */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-[#f3f6f8]">
              EVENT {event.id}
            </h1>
            {/* Risk badge + Status badge shown separately per locked rule */}
            <div className="flex items-center gap-2">
              <RiskBadge risk={event.risk} />
              <StatusBadge status={event.status} />
            </div>
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-[#9aa7b4]">
            <span className="flex items-center gap-1 text-[#f3f6f8] font-medium">
              <MapPin size={13} className="text-cyan-400" />
              <span>{event.district}, {event.state}</span>
              {event.facilityName && (
                <span className="text-[#64717f]">({event.facilityName})</span>
              )}
            </span>
            <span>·</span>
            <span className="flex items-center gap-1">
              <Calendar size={13} className="text-[#64717f]" />
              <span>Detected: {new Date(event.detectedAt).toUTCString()}</span>
            </span>
            <span>·</span>
            <span className="flex items-center gap-1">
              <Clock size={13} className="text-[#64717f]" />
              <span>Telemetry Updated: {new Date(event.updatedAt).toLocaleTimeString()}</span>
            </span>
          </div>
        </div>

        {/* Verification badge */}
        <div className="flex items-center gap-2 rounded-xl border border-cyan-500/30 bg-cyan-500/5 px-3.5 py-2">
          <Shield size={16} className="text-cyan-400" />
          <div className="text-left">
            <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
              TRINETRA Geospatial Verification
            </div>
            <div className="text-xs font-semibold text-[#f3f6f8]">
              Level 2 Calibrated Pipeline · VIIRS NRT
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
