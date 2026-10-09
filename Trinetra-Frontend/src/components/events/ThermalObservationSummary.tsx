import type { EventDetail } from "../../types/event";
import { RiskBadge } from "../common/RiskBadge";
import { Zap, CalendarClock, Activity, ShieldAlert } from "lucide-react";

interface ThermalObservationSummaryProps {
  event: EventDetail;
}

export function ThermalObservationSummary({ event }: ThermalObservationSummaryProps) {
  const metrics = [
    {
      label: "Event ID",
      value: event.id,
      unit: "",
      icon: Activity,
      color: "text-cyan-400",
      detail: "Operational identifier",
    },
    {
      label: "Status",
      value: event.status,
      unit: "",
      icon: ShieldAlert,
      color: "text-emerald-400",
      detail: "Current event status",
    },
    {
      label: "Detection Time",
      value: new Date(event.detectedAt).toLocaleString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "UTC",
      }),
      unit: "",
      icon: CalendarClock,
      color: "text-cyan-400",
      detail: "UTC timestamp",
    },
    {
      label: "FRP",
      value: event.frp,
      unit: "MW",
      icon: Zap,
      color: "text-red-400",
      detail: "Peak radiative power",
    },
    {
      label: "Risk Level",
      value: "Risk",
      unit: "",
      icon: Activity,
      color: "text-amber-400",
      detail: "Current risk classification",
      badge: true,
    },
  ];

  return (
    <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {metrics.map((m) => {
          const Icon = m.icon;
          const isTextValue = typeof m.value === "string" && m.value.length > 12;

          return (
            <div
              key={m.label}
              className="flex min-h-[126px] flex-col justify-between rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3.5"
            >
              <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
                <Icon size={12} className={m.color} />
                <span>{m.label}</span>
              </div>

              <div className="mt-3 flex min-w-0 items-center justify-center sm:justify-start">
                {m.badge ? (
                  <RiskBadge risk={event.risk} size="md" className="justify-center" />
                ) : (
                  <span
                    className={`min-w-0 break-words font-black text-[#f3f6f8] ${
                      isTextValue ? "text-sm sm:text-base" : "text-xl sm:text-2xl"
                    }`}
                  >
                    {m.value}
                  </span>
                )}
                {!m.badge && m.unit ? (
                  <span className="ml-1 text-[10px] font-mono text-[#64717f]">{m.unit}</span>
                ) : null}
              </div>

              <div className="mt-2 border-t border-[#26313d]/60 pt-1.5 text-[10px] text-[#9aa7b4]">
                {m.detail}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
