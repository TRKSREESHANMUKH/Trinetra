import { useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useEvent } from "../hooks/useEvent";
import { useAlerts } from "../hooks/useAlerts";
import { useAuth } from "../features/authentication/AuthContext";
import { EventHeader } from "../components/events/EventHeader";
import { ThermalObservationSummary } from "../components/events/ThermalObservationSummary";
import { RiskAssessmentCard } from "../components/events/RiskAssessmentCard";
import { EvidenceChainPanel } from "../components/events/EvidenceChainPanel";
import { HumanReviewForm } from "../components/events/HumanReviewForm";
import { ThermalTimelineChart } from "../components/events/ThermalTimelineChart";
import { EmptyState } from "../components/common/EmptyState";
import { StatusBadge } from "../components/common/StatusBadge";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { EventDetail } from "../types/event";
import type { ThermalAlert } from "../types/alert";

export function EventAnalysisPage() {
  const { eventId } = useParams();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { event, isLoading, error } = useEvent(eventId ?? "");
  const { alerts, acknowledge, isAcknowledging } = useAlerts();

  const eventAlert = alerts.find((alert) => alert.eventId === event?.id) ?? null;

  const currentStatus = eventAlert?.status ?? event?.status ?? "New";

  const eventStatus: EventDetail["status"] =
    currentStatus === "Acknowledged"
      ? "Acknowledged"
      : currentStatus === "Investigating"
        ? "Investigating"
        : currentStatus === "Escalated"
          ? "Escalated"
          : currentStatus === "Resolved"
            ? "Resolved"
            : "New";

  const displayEvent: EventDetail | null = event
    ? ({
      ...event,
      status: eventStatus,
    } as EventDetail)
    : null;

  const isAcknowledged = currentStatus === "Acknowledged";

  const handleConfirmAcknowledgment = async () => {
    if (!eventAlert || !eventId) return;

    try {
      await acknowledge({
        alertId: eventAlert.id,
        officer: user?.name ?? "Operator",
        role: user?.role ?? "State",
        notes: "Acknowledged from Event Analysis",
      });

      // Update the event immediately
      queryClient.setQueryData(["event-detail", eventId], (current) => {
        if (!current) return current;

        return {
          ...current,
          status: "Acknowledged",
          updatedAt: new Date().toISOString(),
        };
      });

      // Update alerts cache too
      queryClient.setQueryData<ThermalAlert[]>(
  ["alerts"],
  (current) => {
    if (!current) return current;

    return current.map((a) =>
      a.id === eventAlert.id
        ? {
            ...a,
            status: "Acknowledged",
          }
        : a
    );
  }
);
      queryClient.invalidateQueries({
        queryKey: ["event-detail", eventId],
      });

    } catch (error) {
      console.error("Failed to acknowledge alert", error);
    }
  };

  if (!eventId) {
    return (
      <div className="p-6">
        <EmptyState
          title="Event missing"
          description="No event identifier was provided to the investigation workspace."
        />
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="p-6">
        <div className="animate-pulse space-y-4">
          <div className="h-6 w-48 rounded bg-[#18212c]" />
          <div className="h-48 rounded-xl bg-[#18212c]" />
          <div className="grid gap-4 md:grid-cols-2">
            <div className="h-36 rounded-xl bg-[#18212c]" />
            <div className="h-36 rounded-xl bg-[#18212c]" />
          </div>
        </div>
      </div>
    );
  }

  if (error || !event) {
    return (
      <div className="p-6">
        <EmptyState
          icon={<AlertTriangle size={24} className="text-amber-400" />}
          title="Event unavailable"
          description="The requested event investigation could not be loaded from the current telemetry feed."
        />
      </div>
    );
  }

  return (
    <div className="min-w-0 space-y-6 p-4 sm:p-5 lg:p-6">
      <EventHeader event={displayEvent!} />

      <ThermalObservationSummary event={displayEvent!} />

      <div className="grid min-w-0 gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
        {/* LEFT COLUMN — unchanged */}
        <div className="min-w-0 space-y-6">
          <ThermalTimelineChart event={displayEvent!} />

          <RiskAssessmentCard risk={event.riskAssessment} />
        </div>

        {/* RIGHT COLUMN */}
        <div className="min-w-0 space-y-6">
          <HumanReviewForm existingReviews={displayEvent!.humanReviews} />

          <div className="rounded-xl border border-emerald-500/30 bg-[#121821] p-5 shadow-lg space-y-4">
            <div className="flex items-center gap-2 border-b border-[#26313d] pb-3">
              <CheckCircle2 size={16} className="text-emerald-400" />

              <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
                Final Acknowledgment
              </h3>
            </div>

            <div className="flex items-center justify-between gap-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
                Status
              </span>
              <StatusBadge status={currentStatus} size="sm" />
            </div>

            <p className="text-xs text-[#9aa7b4] leading-relaxed">
              {isAcknowledged
                ? `Alert acknowledged by ${user?.name ?? "Operator"} (${user?.role ?? "State"}). Monitoring remains active until the next confirmation pass and follow-up field validation.`
                : `Incident reviewed and acknowledged by ${user?.name ?? "Operator"} (${user?.role ?? "State"}). Monitoring remains active until the next confirmation pass and follow-up field validation.`}
            </p>

            <button
              type="button"
              disabled={isAcknowledged || isAcknowledging}
              onClick={handleConfirmAcknowledgment}
              className="w-full rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs font-bold text-emerald-300 hover:bg-emerald-500/20 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isAcknowledged ? "Acknowledged" : isAcknowledging ? "Confirming..." : "Confirm Acknowledgment"}
            </button>
          </div>

          {/* EVIDENCE CHAIN — moved only to the empty space below acknowledgment */}
          <EvidenceChainPanel />
        </div>
      </div>
    </div>
  );
}