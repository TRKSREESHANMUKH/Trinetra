import type { ThermalEvent } from "../../types/event";
import { RiskBadge } from "../common/RiskBadge";
import { Badge } from "../common/Badge";
import { useNavigate } from "react-router-dom";
import { X, ExternalLink, Target, Clock, Zap, CheckCircle2, Crosshair } from "lucide-react";

interface EventDrawerProps {
  event: ThermalEvent | null;
  onClose: () => void;
  isFocusModeActive?: boolean;
  onToggleFocusMode?: () => void;
}

export function EventDrawer({
  event,
  onClose,
  isFocusModeActive = false,
  onToggleFocusMode,
}: EventDrawerProps) {
  const navigate = useNavigate();

  if (!event) return null;

  return (
    <div className="absolute right-4 top-20 bottom-16 z-30 w-84 sm:w-96 flex flex-col overflow-hidden rounded-xl border border-[#26313d] bg-[#121821]/98 shadow-2xl backdrop-blur-xl">
      {/* Header */}
      <div className="border-b border-[#26313d] p-4 bg-[#0b0f14]/60">
        <div className="flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
                Thermal Event
              </span>
              <span className="font-mono text-xs font-bold text-cyan-400">
                {event.id}
              </span>
            </div>
            <h2 className="mt-1 text-sm font-bold text-[#f3f6f8] line-clamp-1">
              {event.facilityName || `${event.classification} Combustion Event`}
            </h2>
          </div>

          <button
            onClick={onClose}
            aria-label="Close event drawer"
            className="rounded-lg p-1 text-[#64717f] transition hover:bg-[#18212c] hover:text-[#f3f6f8]"
          >
            <X size={16} />
          </button>
        </div>

        {/* Badges row & Incident Focus Mode Button */}
        <div className="mt-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <RiskBadge risk={event.risk} />
            <Badge variant="info">
              {event.classification} (●)
            </Badge>
          </div>

          {onToggleFocusMode && (
            <button
              type="button"
              onClick={onToggleFocusMode}
              className={`flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold transition border ${
                isFocusModeActive
                  ? "bg-red-500/20 text-red-400 border-red-500/50"
                  : "bg-[#18212c] text-[#9aa7b4] border-[#26313d] hover:text-[#f3f6f8]"
              }`}
              title="Subdue all unrelated markers on the map"
            >
              <Crosshair size={12} />
              <span>{isFocusModeActive ? "Focus: ON" : "Focus Mode"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
        {/* Core telemetry cards */}
        <div className="grid grid-cols-2 gap-2.5">
          <div className="rounded-lg border border-[#26313d] bg-[#18212c] p-2.5">
            <div className="flex items-center gap-1.5 text-[10px] font-semibold text-[#64717f] uppercase">
              <Zap size={11} className="text-orange-400" />
              <span>Peak Radiance</span>
            </div>
            <div className="mt-1 flex items-baseline gap-1">
              <span className="text-lg font-bold text-[#f3f6f8]">{event.frp}</span>
              <span className="text-[10px] text-[#64717f]">MW</span>
            </div>
          </div>

          <div className="rounded-lg border border-[#26313d] bg-[#18212c] p-2.5">
            <div className="flex items-center gap-1.5 text-[10px] font-semibold text-[#64717f] uppercase">
              <Target size={11} className="text-purple-400" />
              <span>AI Confidence</span>
            </div>
            <div className="mt-1 text-lg font-bold text-[#f3f6f8]">
              {event.confidence.toFixed(2)}%
            </div>
          </div>
        </div>

        {/* Spatial context */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3 space-y-2">
          {event.facilityName ? (
            <div>
              <div className="font-semibold text-[#f3f6f8] text-xs">{event.facilityName}</div>
              <div className="text-[11px] text-[#9aa7b4] mt-0.5">
                Proximity: <span className="text-amber-400 font-mono font-medium">{event.facilityDistanceM || 420}m</span> from boundary
              </div>
            </div>
          ) : (
            <div className="text-[#9aa7b4]">No immediate facility cadastral match</div>
          )}
          <div className="text-[10px] text-[#64717f]">
            Coordinates: {event.latitude.toFixed(4)}°N, {event.longitude.toFixed(4)}°E ({event.district}, {event.state})
          </div>
        </div>

        {/* Why this classification? */}
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3 space-y-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
            Why {event.classification}? (AI Evidence)
          </div>
          <div className="space-y-1.5">
            {(event.whyBullets && event.whyBullets.length > 0 ? event.whyBullets : [
              "Multi-orbit thermal continuity observed across satellite overpasses",
              "Radiance level significantly above typical agrarian combustion envelope",
              "Nighttime infrared detection aligns with continuous industrial operations",
            ]).map((bullet, idx) => (
              <div key={idx} className="flex items-start gap-2 text-[11px] text-[#d8dee4] leading-relaxed">
                <CheckCircle2 size={13} className="text-emerald-400 shrink-0 mt-0.5" />
                <span>{bullet}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Time & Satellite */}
        <div className="flex items-center justify-between text-[11px] text-[#9aa7b4] px-1">
          <div className="flex items-center gap-1.5">
            <Clock size={12} className="text-[#64717f]" />
            <span>Duration: {event.durationHours}h ({event.observationsCount} passes)</span>
          </div>
          <span className="font-mono text-[10px] text-cyan-400">{event.satellite}</span>
        </div>
      </div>

      {/* Footer CTA */}
      <div className="border-t border-[#26313d] bg-[#0b0f14]/80 p-3">
        <button
          type="button"
          onClick={() => navigate(`/events/${event.id}`)}
          className="w-full flex items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-orange-500 to-red-600 hover:from-orange-600 hover:to-red-700 px-4 py-2.5 text-xs font-bold text-white shadow-lg shadow-orange-500/20 transition"
        >
          <span>Open Full Analysis (16 Sections)</span>
          <ExternalLink size={13} />
        </button>
      </div>
    </div>
  );
}
