import type {
  DashboardKPISummary,
  ThermalActivityPoint,
  RiskTrendPoint,
  ClassificationDistributionPoint,
} from "../types/dashboard";

export const mockKPISummaryTelangana: DashboardKPISummary = {
  activeEvents: {
    id: "activeEvents",
    label: "Active Thermal Events",
    value: 1284,
    change: 8.4,
    isPositiveGood: false,
    sublabel: "Across monitored territory",
  },
  activeAlerts: {
    id: "activeAlerts",
    label: "Active Alerts",
    value: 87,
    change: 12.0,
    isPositiveGood: false,
    sublabel: "14 unacknowledged",
  },
  criticalAlerts: {
    id: "criticalAlerts",
    label: "Critical Alerts",
    value: 14,
    change: 3.0,
    isPositiveGood: false,
    sublabel: "Immediate response priority",
  },
  highRiskEvents: {
    id: "highRiskEvents",
    label: "High Risk Events",
    value: 42,
    change: 7.1,
    isPositiveGood: false,
    sublabel: "Industrial candidates",
  },
};

export const mockKPISummaryNational: DashboardKPISummary = {
  activeEvents: {
    id: "activeEvents",
    label: "Active Thermal Events",
    value: 8412,
    change: 5.2,
    isPositiveGood: false,
    sublabel: "All-India coverage",
  },
  activeAlerts: {
    id: "activeAlerts",
    label: "Active Alerts",
    value: 412,
    change: 8.7,
    isPositiveGood: false,
    sublabel: "62 unacknowledged",
  },
  criticalAlerts: {
    id: "criticalAlerts",
    label: "Critical Alerts",
    value: 68,
    change: 4.0,
    isPositiveGood: false,
    sublabel: "Across 14 states",
  },
  highRiskEvents: {
    id: "highRiskEvents",
    label: "High Risk Events",
    value: 284,
    change: 9.3,
    isPositiveGood: false,
    sublabel: "Heavy industry belts",
  },
};

export const mockThermalActivityTrends: Record<string, ThermalActivityPoint[]> = {
  "24h": [
    { time: "00:00", eventsCount: 38, meanFRP: 42.1, peakFRP: 110.4 },
    { time: "03:00", eventsCount: 42, meanFRP: 45.3, peakFRP: 118.2 },
    { time: "06:00", eventsCount: 36, meanFRP: 40.8, peakFRP: 95.0 },
    { time: "09:00", eventsCount: 65, meanFRP: 58.4, peakFRP: 142.1 },
    { time: "12:00", eventsCount: 92, meanFRP: 74.2, peakFRP: 174.5 },
    { time: "15:00", eventsCount: 118, meanFRP: 86.5, peakFRP: 182.4 },
    { time: "18:00", eventsCount: 98, meanFRP: 68.2, peakFRP: 165.0 },
    { time: "21:00", eventsCount: 54, meanFRP: 49.3, peakFRP: 124.0 },
  ],
  "7d": [
    { time: "Mon", eventsCount: 480, meanFRP: 54.2, peakFRP: 162.0 },
    { time: "Tue", eventsCount: 520, meanFRP: 58.1, peakFRP: 171.4 },
    { time: "Wed", eventsCount: 495, meanFRP: 56.4, peakFRP: 158.2 },
    { time: "Thu", eventsCount: 610, meanFRP: 64.8, peakFRP: 182.4 },
    { time: "Fri", eventsCount: 680, meanFRP: 72.3, peakFRP: 195.0 },
    { time: "Sat", eventsCount: 590, meanFRP: 61.2, peakFRP: 168.5 },
    { time: "Sun", eventsCount: 540, meanFRP: 55.7, peakFRP: 154.0 },
  ],
  "30d": [
    { time: "Week 1", eventsCount: 2840, meanFRP: 52.4, peakFRP: 178.0 },
    { time: "Week 2", eventsCount: 3120, meanFRP: 59.8, peakFRP: 186.2 },
    { time: "Week 3", eventsCount: 3450, meanFRP: 68.4, peakFRP: 215.6 },
    { time: "Week 4", eventsCount: 3210, meanFRP: 62.1, peakFRP: 182.4 },
  ],
  "90d": [
    { time: "Month 1", eventsCount: 11200, meanFRP: 48.6, peakFRP: 165.0 },
    { time: "Month 2", eventsCount: 13400, meanFRP: 56.2, peakFRP: 195.0 },
    { time: "Month 3", eventsCount: 14800, meanFRP: 64.9, peakFRP: 215.6 },
  ],
};

export const mockRiskTrendData: RiskTrendPoint[] = [
  { time: "00:00", Critical: 6, High: 18, Moderate: 32, Low: 45 },
  { time: "04:00", Critical: 8, High: 22, Moderate: 38, Low: 48 },
  { time: "08:00", Critical: 9, High: 26, Moderate: 44, Low: 56 },
  { time: "12:00", Critical: 14, High: 38, Moderate: 58, Low: 72 },
  { time: "16:00", Critical: 16, High: 44, Moderate: 64, Low: 68 },
  { time: "20:00", Critical: 12, High: 36, Moderate: 52, Low: 54 },
  { time: "24:00", Critical: 10, High: 28, Moderate: 46, Low: 50 },
];

export const mockClassificationDistribution: ClassificationDistributionPoint[] = [
  { name: "Industrial", count: 742, percentage: 58, color: "#f97316" },
  { name: "Agri", count: 320, percentage: 25, color: "#eab308" },
  { name: "Wild", count: 142, percentage: 11, color: "#ef4444" },
  { name: "Others", count: 80, percentage: 6, color: "#9aa7b4" },
];
