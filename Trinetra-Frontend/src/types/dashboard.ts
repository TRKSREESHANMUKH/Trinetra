import type { RiskLevel } from "./event";

export interface KPICardData {
  id: string;
  label: string;
  value: number;
  change: number; // percentage change
  isPositiveGood?: boolean;
  unit?: string;
  sublabel?: string;
}

export interface DashboardKPISummary {
  activeEvents: KPICardData;
  activeAlerts: KPICardData;
  criticalAlerts: KPICardData;
  highRiskEvents: KPICardData;
}

export interface ThermalActivityPoint {
  time: string;
  eventsCount: number;
  meanFRP: number;
  peakFRP: number;
}

export interface RiskTrendPoint {
  time: string;
  Critical: number;
  High: number;
  Moderate: number;
  Low: number;
}

export interface ClassificationDistributionPoint {
  name: string;
  count: number;
  percentage: number;
  color: string;
}

export interface RegionalRiskEntry {
  id: string;
  name: string;
  level: "State" | "District" | "Facility";
  riskLevel: RiskLevel;
  riskScore: number;
  activeEvents: number;
  activeAlerts: number;
  totalFRP: number;
}

export interface EmergingRiskItem {
  id: string;
  facilityOrRegion: string;
  district: string;
  previousRisk: RiskLevel;
  currentRisk: RiskLevel;
  frp: number;
  trendReason: string;
  timeAgo: string;
}