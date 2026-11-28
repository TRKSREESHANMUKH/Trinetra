import { useState, useMemo } from "react";
import { AlertKPIStrip } from "../components/alerts/AlertKPIStrip";
import { AlertFiltersBar } from "../components/alerts/AlertFiltersBar";
import { AlertCard } from "../components/alerts/AlertCard";
import { AcknowledgeModal } from "../components/alerts/AcknowledgeModal";
import { EmptyState } from "../components/common/EmptyState";
import { useAlerts } from "../hooks/useAlerts";
import { useAuth } from "../features/authentication/AuthContext";
import type { AlertFilters, ThermalAlert } from "../types/alert";
import { ShieldAlert, AlertTriangle } from "lucide-react";

export function AlertsPage() {
  const { user } = useAuth();

  const [filters, setFilters] = useState<AlertFilters>({
    search: "",
    severity: "All",
    status: "All",
    classification: "All",
  });

  const [acknowledgingAlert, setAcknowledgingAlert] =
    useState<ThermalAlert | null>(null);

  const [currentPage, setCurrentPage] = useState(1);

  const pageSize = 5;

  /*
   * IMPORTANT:
   * Load the complete backend alert population without filters.
   *
   * This dataset is the source for:
   * - KPI strip
   * - Total Active
   * - severity tab counts
   *
   * The filters below are applied only to the alert list.
   */
  const {
    alerts,
    allAlerts,
    acknowledge,
  } = useAlerts(filters);

  /*
   * Role-specific scoping.
   *
   * This is intentionally applied BEFORE the UI filters so the KPI
   * values represent the user's operational scope, not the selected
   * filter.
   */
  const scopedAlerts = useMemo(() => {
    let list = alerts;

    if (user?.role === "District" && user.scope.district) {
      list = list.filter(
        (a) =>
          a.district.toLowerCase() ===
          user.scope.district!.toLowerCase()
      );
    } else if (
      user?.role === "IndustrialSafety" &&
      user.scope.facilityName
    ) {
      list = list.filter((a) =>
        a.facilityName
          .toLowerCase()
          .includes("ramagundam")
      );
    }

    return list;
  }, [alerts, user]);

  const scopedAllAlerts = useMemo(() => {
    let list = allAlerts;

    if (user?.role === "District" && user.scope.district) {
      list = list.filter(
        (a) =>
          a.district.toLowerCase() ===
          user.scope.district?.toLowerCase()
      );
    } else if (
      user?.role === "IndustrialSafety" &&
      user.scope.facilityName
    ) {
      list = list.filter((a) =>
        a.facilityName
          .toLowerCase()
          .includes("ramagundam")
      );
    }

    return list;
  }, [allAlerts, user]);

  /*
   * APPLY UI FILTERS ONLY TO THE ALERT LIST.
   *
   * This is deliberately separate from scopedAlerts.
   * Therefore the KPI strip never changes when filters change.
   */
  const filteredAlerts = useMemo(() => {
    let list = scopedAlerts;

    /*
     * Search
     */
    if (filters.search?.trim()) {
      const q = filters.search.trim().toLowerCase();

      list = list.filter(
        (a) =>
          a.id.toLowerCase().includes(q) ||
          a.eventId.toLowerCase().includes(q) ||
          a.facilityName.toLowerCase().includes(q) ||
          a.district.toLowerCase().includes(q) ||
          a.state.toLowerCase().includes(q)
      );
    }

    /*
     * Severity
     */
    if (filters.severity && filters.severity !== "All") {
      list = list.filter(
        (a) => a.severity === filters.severity
      );
    }

    /*
     * Status
     */
    if (filters.status && filters.status !== "All") {
      list = list.filter(
        (a) => a.status === filters.status
      );
    }

    /*
     * Classification
     *
     * Backend classifications have already been normalized by
     * alerts.ts into the existing four frontend classifications:
     *
     * Industrial
     * Wildfire
     * Agricultural
     * Unknown
     *
     * Therefore filtering here guarantees that:
     * Industrial + Wildfire + Agricultural + Unknown
     * partitions the complete frontend alert dataset.
     */
    if (
      filters.classification &&
      filters.classification !== "All"
    ) {
      list = list.filter(
        (a) =>
          a.classification === filters.classification
      );
    }

    return list;
  }, [scopedAlerts, filters]);

  /*
   * Severity counts MUST come from the unfiltered scoped dataset.
   *
   * Selecting a severity/classification/status filter therefore
   * does not change these counts.
   */
  const severityCounts = useMemo(() => {
    return {
      All: scopedAlerts.length,
      Critical: scopedAlerts.filter(
        (a) => a.severity === "Critical"
      ).length,
      High: scopedAlerts.filter(
        (a) => a.severity === "High"
      ).length,
      Moderate: scopedAlerts.filter(
        (a) => a.severity === "Moderate"
      ).length,
      Low: scopedAlerts.filter(
        (a) => a.severity === "Low"
      ).length,
    };
  }, [scopedAlerts]);

  /*
   * Pagination applies ONLY to the filtered alert list.
   */
  const totalPages =
    Math.ceil(filteredAlerts.length / pageSize) || 1;

  const paginatedAlerts = filteredAlerts.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize
  );

  const handleConfirmAcknowledge = async (
    alertId: string,
    notes: string
  ) => {
    if (!user) return;

    await acknowledge({
      alertId,
      officer: user.name,
      role: user.role,
      notes,
    });
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#26313d] pb-5">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert size={18} className="text-red-400" />
            <span className="text-xs font-bold uppercase tracking-wider text-red-400 font-mono">
              Operational Dispatch
            </span>
          </div>

          <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-[#f3f6f8]">
            Thermal Alert Center
          </h1>

          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            {user?.scope.label} · Prioritized anomaly alerts requiring response coordination
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto">
          <span className="rounded-lg border border-[#26313d] bg-[#121821] px-3 py-1.5 text-xs font-semibold text-[#f3f6f8]">
            Total Active:{" "}
            <strong className="text-cyan-400">
              {scopedAllAlerts.length}
            </strong>
          </span>
        </div>
      </div>

      {/* 1. KPI Strip */}
      <AlertKPIStrip alerts={scopedAllAlerts} />

      {/* 2. Search & Filters */}
      <AlertFiltersBar
        filters={filters}
        onChangeFilters={(f) => {
          setFilters(f);
          setCurrentPage(1);
        }}
        severityCounts={severityCounts}
      />

      {/* 3. Alert Cards List */}
      <div className="space-y-4">
        {paginatedAlerts.length > 0 ? (
          paginatedAlerts.map((alert) => (
            <AlertCard
              key={alert.id}
              alert={alert}
              onAcknowledgeClick={(a) =>
                setAcknowledgingAlert(a)
              }
            />
          ))
        ) : (
          <EmptyState
            icon={
              <AlertTriangle
                size={28}
                className="text-orange-400"
              />
            }
            title="No matching thermal alerts found"
            description="No current alerts match the selected severity, status, or search query. Try clearing filters to view all active items."
            action={
              <button
                type="button"
                onClick={() => {
                  setFilters({
                    search: "",
                    severity: "All",
                    status: "All",
                    classification: "All",
                  });
                  setCurrentPage(1);
                }}
                className="px-3 py-1.5 rounded-lg border border-[#26313d] bg-[#18212c] text-xs font-semibold text-[#f3f6f8] hover:bg-[#202b37]"
              >
                Clear all filters
              </button>
            }
          />
        )}
      </div>

      {/* 4. Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-[#26313d] pt-4 text-xs text-[#9aa7b4]">
          <div>
            Showing{" "}
            {(currentPage - 1) * pageSize + 1} to{" "}
            {Math.min(
              currentPage * pageSize,
              filteredAlerts.length
            )}{" "}
            of {filteredAlerts.length} alerts
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={currentPage === 1}
              onClick={() =>
                setCurrentPage((p) =>
                  Math.max(1, p - 1)
                )
              }
              className="px-3 py-1.5 rounded-lg border border-[#26313d] bg-[#121821] text-[#f3f6f8] disabled:opacity-40 hover:bg-[#18212c]"
            >
              Previous
            </button>

            <span className="px-3 py-1 font-mono text-[#f3f6f8]">
              {currentPage} / {totalPages}
            </span>

            <button
              type="button"
              disabled={currentPage === totalPages}
              onClick={() =>
                setCurrentPage((p) =>
                  Math.min(totalPages, p + 1)
                )
              }
              className="px-3 py-1.5 rounded-lg border border-[#26313d] bg-[#121821] text-[#f3f6f8] disabled:opacity-40 hover:bg-[#18212c]"
            >
              Next
            </button>
          </div>
        </div>
      )}

      {/* Acknowledge Modal */}
      <AcknowledgeModal
        alert={acknowledgingAlert}
        isOpen={!!acknowledgingAlert}
        onClose={() =>
          setAcknowledgingAlert(null)
        }
        onConfirmAcknowledge={
          handleConfirmAcknowledge
        }
      />
    </div>
  );
}