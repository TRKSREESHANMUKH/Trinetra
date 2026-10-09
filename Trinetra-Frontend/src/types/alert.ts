import type { Classification } from "./event";

export type AlertSeverity = "Critical" | "High" | "Moderate" | "Low";

export type AlertStatus =
  | "New"
  | "Acknowledged"
  | "Investigating"
  | "Escalated"
  | "Resolved"
  | "Dismissed";

export interface AlertEvidenceBullet {
  title: string;
  detail: string;
  metric?: string;
}

export interface ThermalAlert {
  id: string;
  eventId: string;
  title: string;
  severity: AlertSeverity;
  status: AlertStatus;
  classification: Classification;
  facilityName: string;
  facilityCategory?: string;
  state: string;
  district: string;
  latitude: number;
  longitude: number;
  detectedAt: string;
  updatedAt: string;
  frp: number; // MW
  confidence: number;
  whyBullets: string[];
  assignedTo?: string;
  acknowledgment?: {
    officer: string;
    role: string;
    timestamp: string;
    notes?: string;
  };
}

export interface AlertFilters {
  search?: string;
  severity?: AlertSeverity | "All";
  status?: AlertStatus | "All";
  classification?: Classification | "All";
  facilityType?: string | "All";
  state?: string | "All";
  age?: "1h" | "6h" | "24h" | "7d" | "All";
}
