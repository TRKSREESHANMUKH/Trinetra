import { useState } from "react";
import type { ThermalAlert } from "../../types/alert";
import {  ChevronRight, ChevronLeft, ShieldAlert, ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";

interface PriorityAlertsPanelProps {
  alerts: ThermalAlert[];
  onSelectAlertEvent: (eventId: string) => void;
}

export function PriorityAlertsPanel({
  alerts,
  onSelectAlertEvent,
}: PriorityAlertsPanelProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [filterTab, setFilterTab] = useState<"All" | "Critical" | "High">("All");

  const filtered = alerts.filter((a) => {
    if (filterTab === "Critical") return a.severity === "Critical";
    if (filterTab === "High") return a.severity === "High";
    return true;
  });

  return (
    <div
      className={`absolute right-4 top-[7.25rem] z-50 transition-all duration-200 ${collapsed ? "w-11" : "w-80 sm:w-96"
        }`}
    >
      <div className="rounded-xl border border-[#26313d] bg-[#121821]/95 shadow-2xl backdrop-blur-md overflow-hidden">
        {/* Header Strip */}
        <div
          className={`border-b border-[#26313d] bg-[#0b0f14]/50 ${collapsed
              ? "flex h-11 items-center justify-center"
              : "flex items-center justify-between px-3.5 py-2.5"
            }`}
        >
          {collapsed ? (
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              className="flex h-8 w-8 items-center justify-center rounded-md text-[#64717f] hover:bg-[#18212c] hover:text-[#f3f6f8] transition"
              title="Expand alerts panel"
            >
              <ChevronLeft size={18} />
            </button>
          ) : (
            <>
              <div className="flex items-center gap-2">
                <ShieldAlert size={15} className="text-red-400" />

                <span className="text-xs font-bold uppercase tracking-wider text-[#f3f6f8]">
                  Priority Alerts
                </span>

                <span className="rounded bg-red-500/20 px-1.5 py-0.5 text-[10px] font-bold text-red-400 border border-red-500/30">
                  {alerts.filter((a) => a.severity === "Critical").length} CRITICAL
                </span>
              </div>

              <button
                type="button"
                onClick={() => setCollapsed(true)}
                className="flex h-7 w-7 items-center justify-center rounded-md text-[#64717f] hover:bg-[#18212c] hover:text-[#f3f6f8] transition"
                title="Collapse alerts panel"
              >
                <ChevronRight size={16} />
              </button>
            </>
          )}
        </div>

        {!collapsed && (
          <div>
            {/* Tabs Row */}
            <div className="flex border-b border-[#26313d] bg-[#0b0f14]/30 px-3 py-1.5 text-xs">
              {(["All", "Critical", "High"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setFilterTab(tab)}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition ${filterTab === tab
                      ? "bg-[#18212c] text-[#f3f6f8] border border-[#3a4755]"
                      : "text-[#9aa7b4] hover:text-[#f3f6f8]"
                    }`}
                >
                  {tab}
                </button>
              ))}
            </div>

            {/* List */}
            <div className="max-h-80 overflow-y-auto p-2.5 space-y-2">
              {filtered.slice(0, 5).map((alert) => (
                <div
                  key={alert.id}
                  onClick={() => {
                    onSelectAlertEvent(alert.eventId);
                  }}
                  className="group relative flex flex-col p-2.5 rounded-lg border border-[#26313d] bg-[#18212c]/60 hover:bg-[#18212c] hover:border-[#3a4755] transition cursor-pointer"
                >
                  {/* Left severity indicator border */}
                  <div
                    className={`absolute left-0 top-0 bottom-0 w-1 rounded-l-lg ${alert.severity === "Critical" ? "bg-red-500" : "bg-orange-500"
                      }`}
                  />

                  <div className="flex items-center justify-between text-[11px] mb-1 pl-1.5">
                    <span className="font-bold text-[#f3f6f8] truncate max-w-[200px]">
                      {alert.facilityName}
                    </span>
                    <span
                      className={`text-[9px] font-bold uppercase px-1.5 py-0.2 rounded border ${alert.severity === "Critical"
                          ? "bg-red-500/10 text-red-400 border-red-500/30"
                          : "bg-orange-500/10 text-orange-400 border-orange-500/30"
                        }`}
                    >
                      {alert.severity}
                    </span>
                  </div>

                  <p className="text-[11px] text-[#9aa7b4] line-clamp-1 pl-1.5">
                    {alert.whyBullets[0] || alert.title}
                  </p>

                  <div className="mt-2 flex items-center justify-between pl-1.5 text-[10px] text-[#64717f]">
                    <span>{alert.district}, {alert.state}</span>
                    <span className="font-mono text-orange-400 font-semibold">{alert.frp} MW</span>
                  </div>
                </div>
              ))}
            </div>

            {/* Footer View All Link */}
            <div className="border-t border-[#26313d] bg-[#0b0f14]/50 p-2 text-center">
              <Link
                to="/alerts"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-400 hover:text-cyan-300 transition"
              >
                <span>Open Full Alert Center ({alerts.length})</span>
                <ArrowRight size={12} />
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
