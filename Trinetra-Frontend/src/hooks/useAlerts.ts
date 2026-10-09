import { useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ThermalAlert } from "../types/alert";
import {
  getAlerts,
  getAlertById,
  acknowledgeAlert,
  updateAlertStatus,
} from "../api/alerts";

import type { AlertFilters, AlertStatus } from "../types/alert";

export function useAlerts(filters?: AlertFilters) {
  const queryClient = useQueryClient();

  const alertsQuery = useQuery({
    queryKey: ["alerts"],
    queryFn: () => getAlerts(),
  });

  const filteredAlerts = useMemo(() => {
    let list = alertsQuery.data ?? [];

    if (filters?.search?.trim()) {
      const q = filters.search.trim().toLowerCase();

      list = list.filter(
        (alert) =>
          alert.id.toLowerCase().includes(q) ||
          alert.eventId.toLowerCase().includes(q) ||
          alert.facilityName.toLowerCase().includes(q) ||
          alert.district.toLowerCase().includes(q) ||
          alert.state.toLowerCase().includes(q)
      );
    }

    if (filters?.severity && filters.severity !== "All") {
      list = list.filter(
        (alert) => alert.severity === filters.severity
      );
    }

    if (filters?.status && filters.status !== "All") {
      list = list.filter(
        (alert) => alert.status === filters.status
      );
    }

    if (
      filters?.classification &&
      filters.classification !== "All"
    ) {
      list = list.filter(
        (alert) =>
          alert.classification === filters.classification
      );
    }

    return list;
  }, [alertsQuery.data, filters]);

  const acknowledgeMutation = useMutation({
    mutationFn: ({
      alertId,
      officer,
      role,
      notes,
    }: {
      alertId: string;
      officer: string;
      role: string;
      notes?: string;
    }) =>
      acknowledgeAlert(
        alertId,
        officer,
        role,
        notes || ""
      ),
    onSuccess: (updatedAlert) => {
      queryClient.setQueryData<ThermalAlert[]>(["alerts"], (current = []) =>
        current.map((alert) =>
          alert.id === updatedAlert.id ? updatedAlert : alert
        )
      );
    },
  });

  const updateStatusMutation = useMutation({
    mutationFn: ({
      alertId,
      status,
      assignedTo,
    }: {
      alertId: string;
      status: AlertStatus;
      assignedTo?: string;
    }) =>
      updateAlertStatus(
        alertId,
        status,
        assignedTo
      ),
    onSuccess: (updatedAlert) => {
      queryClient.setQueryData<ThermalAlert[]>(["alerts"], (current = []) =>
        current.map((alert) =>
          alert.id === updatedAlert.id ? updatedAlert : alert
        )
      );
    },
  });

  return {
    alerts: filteredAlerts,
    allAlerts: alertsQuery.data ?? [],

    isLoading: alertsQuery.isLoading,
    error: alertsQuery.error,
    refetch: alertsQuery.refetch,

    acknowledge: acknowledgeMutation.mutateAsync,
    isAcknowledging: acknowledgeMutation.isPending,

    updateStatus: updateStatusMutation.mutateAsync,
    isUpdatingStatus: updateStatusMutation.isPending,
  };
}

export function useAlert(alertId: string) {
  return useQuery({
    queryKey: ["alert", alertId],
    queryFn: () => getAlertById(alertId),
    enabled: !!alertId,
  });
}