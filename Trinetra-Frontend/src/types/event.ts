export type RiskLevel = "Low" | "Moderate" | "High" | "Critical";

export type Classification =
  | "Industrial"
  | "Wildfire"
  | "Agricultural"
  | "Unknown";

export interface SatelliteObservation {
  id: string;
  timestamp: string;
  frp: number; // in MW
  brightnessTempK: number;
  confidence: number;
  satellite: "NOAA-20" | "NOAA-21" | "Suomi-NPP";
  latitude: number;
  longitude: number;
}

export interface ConfidenceDimensions {
  classification: number; // percentage
  facilityMatch: number;
  anomalyAssessment: number;
  riskAssessment: number;
}

export interface FacilityRelation {
  facilityId: string;
  facilityName: string;
  category: string;
  operator: string;
  distance_m: number;
  insideBoundary: boolean;
  status: string;
  nearbyFacilityCount: number;
}

export interface HistoricalContext {
  similarEvents90d: number;
  typicalDurationHours: number;
  typicalFRP: number;
  currentDurationHours: number;
  currentPeakFRP: number;
  deviationMultiple: number; // e.g. 3.7x
  assessment: "NORMAL" | "ELEVATED" | "UNUSUAL" | "EXTREME";
  baselinePoints: { hour: number; baselineFRP: number; observedFRP?: number }[];
}

export interface AnomalyAssessment {
  persistence: "LOW" | "MODERATE" | "HIGH";
  intensity: "LOW" | "MODERATE" | "HIGH";
  temporal: "LOW" | "MODERATE" | "HIGH";
  spatial: "LOW" | "MODERATE" | "HIGH";
  overallRating: "LOW" | "MODERATE" | "HIGH" | "CRITICAL";
}

export interface RiskAssessment {
  score: number; // 0 to 100
  level: RiskLevel;
  trend: "INCREASING" | "STABLE" | "DECREASING";
  factors: {
    label: string;
    severity: "CRITICAL" | "HIGH" | "LOW" | "MODERATE";
    description: string;
  }[];
}

export interface ExposureMetrics {
  populationWithin5km: number;
  nearestHospitalKm: number;
  hospitalName: string;
  nearestHighwayM: number;
  highwayName: string;
  criticalInfraCount: number;
  nearbySettlements: string[];
}

export interface EvidenceItem {
  id: string;
  dimension: "Satellite" | "Spatial" | "Facility" | "Historical" | "Persistence" | "Exposure";
  rating: "LOW" | "MODERATE" | "HIGH" | "CRITICAL";
  title: string;
  evidence: string[];
  telemetry: Record<string, string | number>;
}

export interface RecommendedAction {
  priority: "IMMEDIATE DISPATCH" | "COORDINATED MONITORING" | "ROUTINE VERIFICATION" | "ADVISORY";
  headline: string;
  suggestions: string[];
  roleGatedActions: {
    label: string;
    role: string;
    actionKey: string;
    variant: "primary" | "secondary" | "danger";
  }[];
}

export interface HumanReview {
  decision: "Confirmed industrial" | "Wildfire" | "Agricultural" | "Mining" | "False positive" | "Unknown";
  reviewer: string;
  role: string;
  notes: string;
  submittedAt: string;
}

export interface OperationalLogItem {
  timestamp: string;
  stage: string;
  description: string;
  actor: string;
  badgeColor?: string;
}

export interface ThermalEvent {
  id: string;
  latitude: number;
  longitude: number;
  risk: RiskLevel;
  classification: Classification;
  confidence: number;
  frp: number; // MW
  detectedAt: string;
  updatedAt: string;
  state: string;
  district: string;
  facilityName?: string;
  facilityDistanceM?: number;
  status: "New" | "Acknowledged" | "Investigating" | "Escalated" | "Resolved";
  satellite: string;
  durationHours: number;
  isPersistent: boolean;
  observationsCount: number;
  whyBullets?: string[];
}

export interface EventDetail extends ThermalEvent {
  meanFRP: number;
  brightnessTempK: number;
  observations: SatelliteObservation[];
  confidenceDimensions: ConfidenceDimensions;
  facilityRelation: FacilityRelation;
  historicalContext: HistoricalContext;
  anomalyAssessment: AnomalyAssessment;
  riskAssessment: RiskAssessment;
  exposure: ExposureMetrics;
  evidenceList: EvidenceItem[];
  recommendedAction: RecommendedAction;
  humanReviews: HumanReview[];
  operationalLogs: OperationalLogItem[];
}
