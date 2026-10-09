import type { ThermalAlert } from "../../types/alert";
import { AlertOctagon, Flame, ShieldAlert, CheckCircle2 } from "lucide-react";

interface AlertKPIStripProps {
  alerts: ThermalAlert[];
}

export function AlertKPIStrip({ alerts }: AlertKPIStripProps) {
  const criticalCount = alerts.filter((a) => a.severity === "Critical").length;
  const highCount = alerts.filter((a) => a.severity === "High").length;
  const activeCount = alerts.filter((a) => a.status !== "Resolved" && a.status !== "Dismissed").length;
  const unackCount = alerts.filter((a) => a.status === "New").length;

  const cards = [
    {
      label: "Critical Severity",
      value: criticalCount,
      color: "text-red-400 border-red-500/40 bg-red-500/10",
      icon: AlertOctagon,
      sub: "Immediate dispatch required",
    },
    {
      label: "High Severity",
      value: highCount,
      color: "text-orange-400 border-orange-500/40 bg-orange-500/10",
      icon: Flame,
      sub: "Active monitoring envelope",
    },
    {
      label: "Active Incidents",
      value: activeCount,
      color: "text-amber-400 border-amber-500/30 bg-amber-500/10",
      icon: ShieldAlert,
      sub: "Under investigation / response",
    },
    {
      label: "Unacknowledged",
      value: unackCount,
      color: "text-purple-400 border-purple-500/30 bg-purple-500/10",
      icon: CheckCircle2,
      sub: "Awaiting officer review",
    },
  ];

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.label}
            className={`flex items-center justify-between rounded-xl border p-4 shadow-lg transition hover:scale-[1.01] ${card.color}`}
          >
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wider opacity-80">
                {card.label}
              </div>
              <div className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#f3f6f8]">
                {card.value}
              </div>
              <div className="mt-0.5 text-[10px] text-[#9aa7b4]">{card.sub}</div>
            </div>
            <div className="rounded-lg bg-[#121821]/80 p-2.5 shadow-inner">
              <Icon size={22} className="opacity-90" />
            </div>
          </div>
        );
      })}
    </div>
  );
}
