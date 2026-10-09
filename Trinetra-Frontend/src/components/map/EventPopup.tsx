import type { ThermalEvent } from "../../types/event";
import { RiskBadge } from "../common/RiskBadge";
import { Badge } from "../common/Badge";
import { ArrowRight, X } from "lucide-react";
import { useNavigate } from "react-router-dom";

interface EventPopupProps {
  event: ThermalEvent | null;
  onClose: () => void;
  onOpenDrawer: () => void;
}

export function EventPopup({
  event,
  onClose,
  onOpenDrawer,
}: EventPopupProps) {
  const navigate = useNavigate();

  if (!event) return null;

  return (
    <div className="absolute left-1/2 top-24 -translate-x-1/2 z-30 w-72 rounded-xl border border-[#26313d] bg-[#121821]/95 p-3 shadow-2xl backdrop-blur-md">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-2">
          <RiskBadge risk={event.risk} size="sm" />
          <Badge size="sm">{event.classification}</Badge>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-0.5 text-[#64717f] hover:text-[#f3f6f8]"
        >
          <X size={14} />
        </button>
      </div>

      <div className="mt-2">
        <div className="flex items-center justify-between">
          <span className="font-mono text-xs font-bold text-cyan-400">{event.id}</span>
          <span className="text-xs font-bold text-orange-400">{event.frp} MW</span>
        </div>
        <div className="mt-0.5 text-xs font-semibold text-[#f3f6f8] truncate">
          {event.facilityName || "Unassigned Location"}
        </div>
        <div className="mt-1 text-[10px] text-[#9aa7b4] flex items-center justify-between">
          <span>Confidence: {event.confidence}%</span>
          <span>{event.facilityDistanceM ? `${event.facilityDistanceM}m from plant` : "Regional"}</span>
        </div>
      </div>

      <div className="mt-3 flex items-center gap-2 border-t border-[#26313d] pt-2">
        <button
          type="button"
          onClick={onOpenDrawer}
          className="flex-1 rounded-lg border border-[#26313d] bg-[#18212c] py-1 text-center text-[11px] font-semibold text-[#f3f6f8] hover:bg-[#202b37]"
        >
          Quick View
        </button>
        <button
          type="button"
          onClick={() => navigate(`/events/${event.id}`)}
          className="flex-1 flex items-center justify-center gap-1 rounded-lg bg-orange-500 hover:bg-orange-600 py-1 text-center text-[11px] font-bold text-white transition"
        >
          <span>Analysis</span>
          <ArrowRight size={11} />
        </button>
      </div>
    </div>
  );
}
