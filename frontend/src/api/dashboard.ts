import { apiClient, simulateDelay } from "./client";

import {
  mockKPISummaryTelangana,
  mockKPISummaryNational,
  mockThermalActivityTrends,
  mockRiskTrendData,
  mockClassificationDistribution,
} from "../data/mockDashboard";

import type {
  DashboardKPISummary,
  ThermalActivityPoint,
  RiskTrendPoint,
  ClassificationDistributionPoint,
} from "../types/dashboard";

interface BackendDashboardResponse {
  scope: {
    type: string;
    id: string;
    name: string;
  };

  period: {
    from: string;
    to: string;
  };

  kpis: {
    total_hotspots: number;
    total_events: number;
    active_alerts: number;
    critical_alerts: number;
    high_alerts: number;
    industrial_events: number;
    industrial_persistent: number;
    wildfires: number;
    agricultural_burning: number;
    other_source: number;
    uncertain: number;
  };

  trend: {
    date: string;
    events: number;
    alerts: number;
  }[];

  classification_breakdown: Record<string, number>;

  top_alerts: {
    alert_id: string;
    event_id: string;
    severity: string;
    priority: number;
  }[];

  last_updated: string;
}

async function fetchDashboard(): Promise<BackendDashboardResponse> {
  const response = await apiClient.get<BackendDashboardResponse>(
    "/api/v1/dashboard/"
  );

  return response.data;
}

/* -------------------------------------------------------------------------- */
/* KPI                                                                         */
/* -------------------------------------------------------------------------- */

export async function getDashboardKPISummary(
  scope: string = "Telangana"
): Promise<DashboardKPISummary> {
  try {
    const data = await fetchDashboard();

    return {
      activeEvents: {
        id: "active-events",
        label: "Active Events",
        value: data.kpis.total_events,
        change: 0,
      },

      activeAlerts: {
        id: "active-alerts",
        label: "Active Alerts",
        value: data.kpis.active_alerts,
        change: 0,
      },

      criticalAlerts: {
        id: "critical-alerts",
        label: "Critical Alerts",
        value: data.kpis.critical_alerts,
        change: 0,
      },

      highRiskEvents: {
        id: "high-risk-events",
        label: "High Risk Events",
        value: data.kpis.high_alerts,
        change: 0,
      },
    };
  } catch (error) {
    console.warn(
      "Dashboard KPI backend unavailable. Falling back to mock data.",
      error
    );

    return scope === "National"
      ? mockKPISummaryNational
      : mockKPISummaryTelangana;
  }
}

/* -------------------------------------------------------------------------- */
/* Thermal activity trend                                                      */
/* -------------------------------------------------------------------------- */

export async function getThermalActivityTrend(
  timeRange: string = "24h"
): Promise<ThermalActivityPoint[]> {
  try {
    const data = await fetchDashboard();

    const mockPoints =
      mockThermalActivityTrends[timeRange] ||
      mockThermalActivityTrends["24h"] ||
      [];

    return data.trend.map((point, index) => {
      const fallback = mockPoints[index] || {};

      return {
        time: point.date,
        eventsCount: point.events,
        meanFRP:
          typeof fallback.meanFRP === "number"
            ? fallback.meanFRP
            : 0,
        peakFRP:
          typeof fallback.peakFRP === "number"
            ? fallback.peakFRP
            : 0,
      };
    });
  } catch (error) {
    console.warn(
      "Dashboard thermal activity backend unavailable. Falling back to mock data.",
      error
    );

    return simulateDelay(
      mockThermalActivityTrends[timeRange] ||
      mockThermalActivityTrends["24h"] ||
      []
    );
  }
}

/* -------------------------------------------------------------------------- */
/* Risk trend                                                                  */
/* -------------------------------------------------------------------------- */

export async function getRiskTrend(): Promise<RiskTrendPoint[]> {
  /*
   * Keep the existing frontend implementation for now.
   * The current backend does not expose historical severity-by-date data.
   */
  return simulateDelay(mockRiskTrendData);
}

/* -------------------------------------------------------------------------- */
/* Classification distribution                                                 */
/* -------------------------------------------------------------------------- */

export async function getClassificationDistribution(): Promise<
  ClassificationDistributionPoint[]
> {
  try {
    const data = await fetchDashboard();

    const labels: Record<string, string> = {
      industrial_event: "Industrial",
      industrial_persistent: "Industrial Persistent",
      wildfire: "Wildfire",
      agricultural_burning: "Agricultural",
      other_source: "Other Source",
      uncertain: "Uncertain",
    };

    const entries = Object.entries(data.classification_breakdown);

    const total = entries.reduce(
      (sum, [, count]) => sum + count,
      0
    );

    if (total === 0) {
      return mockClassificationDistribution;
    }

    return entries.map(([classification, count]) => ({
      name: labels[classification] ?? classification,
      count,
      percentage: Number(((count / total) * 100).toFixed(1)),
      color: "",
    }));
  } catch (error) {
    console.warn(
      "Dashboard classification backend unavailable. Falling back to mock data.",
      error
    );

    return mockClassificationDistribution;
  }
}