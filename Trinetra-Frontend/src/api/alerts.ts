import { apiClient, simulateDelay } from "./client";

import { mockAlerts } from "../data/mockAlerts";

import type {
  ThermalAlert,
  AlertFilters,
  AlertStatus,
} from "../types/alert";

/* -------------------------------------------------------------------------- */
/* Backend response types                                                      */
/* -------------------------------------------------------------------------- */

interface BackendAlert {
  alert_id: string;
  event_id: string;
  severity: string;
  priority: number;
  status: string;
  classification: string;
  confidence: number;
  risk_score: number;
  anomaly_score: number;

  location: {
    latitude: number;
    longitude: number;
  };

  facility_name: string | null;

  created_at: string;

  summary: string;
}

interface BackendAlertsResponse {
  scope: {
    type: string;
    id: string;
    name: string;
  };

  alerts: BackendAlert[];

  pagination: {
    page: number;
    page_size: number;
    total: number;
  };
}

/* -------------------------------------------------------------------------- */
/* Fallback store                                                              */
/* -------------------------------------------------------------------------- */

const alertsStore = [...mockAlerts];

/* -------------------------------------------------------------------------- */
/* Backend → existing frontend schema                                          */
/* -------------------------------------------------------------------------- */

function mapClassification(
  value: string
): ThermalAlert["classification"] {
  switch (value) {
    case "industrial_event":
    case "industrial_persistent":
      return "Industrial";

    case "wildfire":
      return "Wildfire";

    case "agricultural_burning":
      return "Agricultural";

    default:
      return "Unknown";
  }
}

function mapSeverity(
  value: string
): ThermalAlert["severity"] {
  switch (value.toUpperCase()) {
    case "CRITICAL":
      return "Critical";

    case "HIGH":
      return "High";

    case "MEDIUM":
      return "Moderate";

    case "LOW":
      return "Low";

    default:
      return "Low";
  }
}

function mapStatus(
  value: string
): ThermalAlert["status"] {
  switch (value.toUpperCase()) {
    case "OPEN":
      return "New";

    case "ACKNOWLEDGED":
      return "Acknowledged";

    case "INVESTIGATING":
      return "Investigating";

    case "ESCALATED":
      return "Escalated";

    case "RESOLVED":
      return "Resolved";

    case "DISMISSED":
      return "Dismissed";

    default:
      return "New";
  }
}

function mapBackendAlert(
  item: BackendAlert
): ThermalAlert {
  return {
    id: item.alert_id,

    eventId: item.event_id,

    title: item.summary,

    severity: mapSeverity(item.severity),

    status: mapStatus(item.status),

    classification: mapClassification(item.classification),

    facilityName:
      item.facility_name ?? "No nearby facility",

    /*
     * Current Alerts endpoint does not expose state/district.
     * Keep the existing frontend schema intact.
     */
    state: "",

    district: "",

    latitude: item.location.latitude,

    longitude: item.location.longitude,

    detectedAt: item.created_at,

    updatedAt: item.created_at,

    /*
     * Current Alerts endpoint does not expose FRP directly.
     * Keep the frontend field valid without inventing a value.
     */
    frp: 0,

    /*
     * Backend confidence is 0–1.
     * Existing frontend uses percentage-style values.
     */
    confidence: item.confidence * 100,

    whyBullets: [item.summary],
  };
}

/* -------------------------------------------------------------------------- */
/* REAL ALERTS                                                                 */
/* -------------------------------------------------------------------------- */

export async function getAlerts(
  filters?: AlertFilters
): Promise<ThermalAlert[]> {
  try {
    const params: Record<string, string | number> = {};

    /*
     * Backend-supported filters
     */

    if (filters?.severity && filters.severity !== "All") {
      const severityMap: Record<string, string> = {
        Critical: "critical",
        High: "high",
        Moderate: "medium",
        Low: "low",
      };

      const backendSeverity =
        severityMap[filters.severity];

      if (backendSeverity) {
        params.severity = backendSeverity;
      }
    }

    if (filters?.status && filters.status !== "All") {
      const statusMap: Record<string, string> = {
        New: "OPEN",
        Acknowledged: "ACKNOWLEDGED",
        Investigating: "INVESTIGATING",
        Escalated: "ESCALATED",
        Resolved: "RESOLVED",
        Dismissed: "DISMISSED",
      };

      const backendStatus =
        statusMap[filters.status];

      if (backendStatus) {
        params.status = backendStatus;
      }
    }

    if (
      filters?.classification &&
      filters.classification !== "All"
    ) {
      const classificationMap: Record<string, string> = {
        Industrial: "industrial_event",
        Wildfire: "wildfire",
        Agricultural: "agricultural_burning",
        Unknown: "uncertain",
      };

      const backendClassification =
        classificationMap[filters.classification];

      if (backendClassification) {
        params.classification = backendClassification;
      }
    }

    const response =
      await apiClient.get<BackendAlertsResponse>(
        "/api/v1/alerts",
        {
          params,
        }
      );

    let alerts = response.data.alerts.map(
      mapBackendAlert
    );

    /*
     * Search is not currently supported by the backend
     * Alerts endpoint, so preserve the existing frontend
     * search behavior locally.
     */

    if (filters?.search) {
      const q = filters.search.toLowerCase();

      alerts = alerts.filter(
        (alert) =>
          alert.id.toLowerCase().includes(q) ||
          alert.eventId.toLowerCase().includes(q) ||
          alert.facilityName.toLowerCase().includes(q) ||
          alert.district.toLowerCase().includes(q) ||
          alert.state.toLowerCase().includes(q)
      );
    }

    return alerts;
  } catch (error) {
    console.warn(
      "Alerts backend unavailable. Falling back to mock alerts.",
      error
    );

    let list = [...alertsStore];

    if (filters) {
      if (filters.search) {
        const q = filters.search.toLowerCase();

        list = list.filter(
          (a) =>
            a.id.toLowerCase().includes(q) ||
            a.eventId.toLowerCase().includes(q) ||
            a.facilityName.toLowerCase().includes(q) ||
            a.district.toLowerCase().includes(q) ||
            a.state.toLowerCase().includes(q)
        );
      }

      if (
        filters.severity &&
        filters.severity !== "All"
      ) {
        list = list.filter(
          (a) => a.severity === filters.severity
        );
      }

      if (
        filters.status &&
        filters.status !== "All"
      ) {
        list = list.filter(
          (a) => a.status === filters.status
        );
      }

      if (
        filters.classification &&
        filters.classification !== "All"
      ) {
        list = list.filter(
          (a) =>
            a.classification ===
            filters.classification
        );
      }
    }

    return simulateDelay(list);
  }
}

/* -------------------------------------------------------------------------- */
/* Single alert lookup                                                         */
/* -------------------------------------------------------------------------- */

export async function getAlertById(
  alertId: string
): Promise<ThermalAlert | null> {
  try {
    const response =
      await apiClient.get<BackendAlertsResponse>(
        "/api/v1/alerts"
      );

    const backendAlert =
      response.data.alerts.find(
        (item) => item.alert_id === alertId
      );

    return backendAlert
      ? mapBackendAlert(backendAlert)
      : null;
  } catch (error) {
    console.warn(
      "Alert lookup backend unavailable. Using mock data.",
      error
    );

    const alert =
      alertsStore.find(
        (item) => item.id === alertId
      ) ?? null;

    return simulateDelay(alert);
  }
}

/* -------------------------------------------------------------------------- */
/* Acknowledgment                                                              */
/* -------------------------------------------------------------------------- */

export async function acknowledgeAlert(
  alertId: string,
  officer: string,
  role: string,
  notes: string = ""
): Promise<ThermalAlert> {
  /*
   * The current backend MVP does not expose an
   * acknowledgment endpoint.
   *
   * Preserve the existing frontend behavior locally.
   */

  const idx = alertsStore.findIndex(
    (a) => a.id === alertId
  );

  if (idx === -1) {
    throw new Error("Alert not found");
  }

  alertsStore[idx] = {
    ...alertsStore[idx],
    status: "Acknowledged",
    acknowledgment: {
      officer,
      role,
      timestamp: new Date().toISOString(),
      notes,
    },
  };

  return simulateDelay(alertsStore[idx]);
}

/* -------------------------------------------------------------------------- */
/* Status update                                                               */
/* -------------------------------------------------------------------------- */

export async function updateAlertStatus(
  alertId: string,
  status: AlertStatus,
  assignedTo?: string
): Promise<ThermalAlert> {
  /*
   * The current backend MVP does not expose a status-update endpoint.
   *
   * Preserve the existing frontend behavior locally.
   */

  const idx = alertsStore.findIndex(
    (a) => a.id === alertId
  );

  if (idx === -1) {
    throw new Error("Alert not found");
  }

  alertsStore[idx] = {
    ...alertsStore[idx],
    status,
    ...(assignedTo ? { assignedTo } : {}),
    updatedAt: new Date().toISOString(),
  };

  return simulateDelay(alertsStore[idx]);
}