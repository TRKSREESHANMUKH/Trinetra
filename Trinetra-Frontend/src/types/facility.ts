export type FacilityCategory =
  | "Thermal Power"
  | "Steel & Metallurgy"
  | "Petroleum & Refinery"
  | "Chemical & Fertilizer"
  | "Cement & Minerals"
  | "Pharmaceutical";

export interface FacilityBoundary {
  type: "Polygon";
  coordinates: number[][][]; // [ [ [lng, lat], ... ] ]
}

export interface Facility {
  id: string;
  name: string;
  category: FacilityCategory;
  state: string;
  district: string;
  latitude: number;
  longitude: number;
  operator: string;
  capacity?: string;
  operationalStatus: "Operational" | "Maintenance" | "Standby" | "High Alert";
  activeThermalEventsCount: number;
  baselineFRP: number; // MW typical baseline
  boundary?: FacilityBoundary;
  assessmentRadiusKm: number;
  contactOfficer?: {
    name: string;
    designation: string;
    phone: string;
  };
}
