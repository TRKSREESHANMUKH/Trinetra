import { useMemo, useState } from "react";
import { DashboardHeader } from "../components/dashboard/DashboardHeader";
import { KPICard } from "../components/dashboard/KPICard";
import { ThermalActivityChart } from "../components/dashboard/ThermalActivityChart";
import { RiskTrendChart } from "../components/dashboard/RiskTrendChart";
import { ClassificationChart } from "../components/dashboard/ClassificationChart";
import { useDashboard } from "../hooks/useDashboard";
import { useAlerts } from "../hooks/useAlerts";
import { useAuth } from "../features/authentication/AuthContext";
import { ShieldAlert, ArrowRight, ExternalLink } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

export function DashboardPage() {
  const { user } = useAuth();
  const [timeRange, setTimeRange] = useState("24h");
  const navigate = useNavigate();

  const {
    kpi,
    activityTrend,
    riskTrend,
    classificationDistribution,
    isLoading,
    refetchAll,
  } = useDashboard(user?.role === "National" ? "National" : "Telangana", timeRange);

  const { alerts } = useAlerts();
  const scopedAlerts = useMemo(() => {
    let list = alerts;
    if (user?.role === "District" && user.scope.district) {
      list = list.filter((a) => a.district.toLowerCase() === user.scope.district?.toLowerCase());
    } else if (user?.role === "IndustrialSafety" && user.scope.facilityName) {
      const facilityName = user.scope.facilityName?.toLowerCase();
      list = list.filter((a) => a.facilityName.toLowerCase().includes(facilityName ?? ""));
    }
    return list;
  }, [alerts, user]);

  const priorityAlerts = scopedAlerts.filter((a) => a.severity === "Critical" || a.severity === "High").slice(0, 4);

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Header with dynamic scope & freshness */}
      <DashboardHeader onRefresh={refetchAll} isRefreshing={isLoading} />

      {/* 2. KPI Cards */}
      {kpi && (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 sm:gap-4">
          <KPICard data={kpi.activeEvents} />
          <KPICard data={kpi.activeAlerts} highlight="high" />
          <KPICard data={kpi.criticalAlerts} highlight="critical" />
          <KPICard data={kpi.highRiskEvents} highlight="high" />
        </div>
      )}

      {/* 3. Core Chart Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <ThermalActivityChart
          data={activityTrend}
          activeRange={timeRange}
          onRangeChange={setTimeRange}
        />

        <RiskTrendChart data={riskTrend} />

        <ClassificationChart data={classificationDistribution} />
      </div>

      {/* 4. Priority Alerts */}
      <div className="grid grid-cols-1 gap-6">
        {/* Priority Alerts Card */}
        <div className="rounded-xl border border-[#26313d] bg-[#121821] p-5 shadow-lg flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <ShieldAlert size={16} className="text-red-400" />
                <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
                  Active Priority Alerts
                </h3>
              </div>
              <span className="text-[10px] font-bold text-red-400 bg-red-500/10 border border-red-500/30 px-2 py-0.5 rounded-full uppercase">
                {scopedAlerts.filter((a) => a.severity === "Critical").length} CRITICAL
              </span>
            </div>
            <p className="text-xs text-[#9aa7b4] mb-4">
              Alerts requiring operational acknowledgement and district deployment
            </p>

            <div className="space-y-2.5">
              {priorityAlerts.map((alert) => (
                <div
                  key={alert.id}
                  onClick={() => navigate(`/events/${alert.eventId}`)}
                  className="group cursor-pointer relative flex flex-col p-3 rounded-lg border border-[#26313d] bg-[#18212c]/60 hover:bg-[#18212c] hover:border-[#3a4755] transition"
                >
                  <div
                    className={`absolute left-0 top-0 bottom-0 w-1 rounded-l-lg ${
                      alert.severity === "Critical" ? "bg-red-500" : "bg-orange-500"
                    }`}
                  />
                  <div className="flex items-center justify-between pl-2">
                    <span className="text-xs font-bold text-[#f3f6f8] group-hover:text-cyan-400 transition truncate max-w-[220px]">
                      {alert.facilityName}
                    </span>
                    <span
                      className={`text-[9px] font-bold uppercase px-1.5 py-0.2 rounded border ${
                        alert.severity === "Critical"
                          ? "bg-red-500/10 text-red-400 border-red-500/30"
                          : "bg-orange-500/10 text-orange-400 border-orange-500/30"
                      }`}
                    >
                      {alert.severity}
                    </span>
                  </div>

                  <p className="mt-1 text-[11px] text-[#9aa7b4] line-clamp-1 pl-2">
                    {alert.whyBullets[0] || alert.title}
                  </p>

                  <div className="mt-2 flex items-center justify-between pl-2 text-[10px] text-[#64717f]">
                    <span>{alert.district}, {alert.state}</span>
                    <span className="flex items-center gap-1 text-cyan-400">
                      Investigate <ExternalLink size={10} />
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="border-t border-[#26313d] pt-3 mt-4 flex items-center justify-between text-xs">
            <span className="text-[#64717f]">All {scopedAlerts.length} active alerts monitored</span>
            <Link
              to="/alerts"
              className="flex items-center gap-1 font-semibold text-cyan-400 hover:text-cyan-300 transition"
            >
              <span>Go to Alert Center</span>
              <ArrowRight size={13} />
            </Link>
          </div>
        </div>

      </div>
    </div>
  );
}
