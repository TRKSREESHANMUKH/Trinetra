export type UserRole =
  | "National"
  | "State"
  | "District"
  | "EmergencyResponse"
  | "IndustrialSafety"
  | "Public";

export type RoleScope = {
  level: "National" | "State" | "District" | "Facility" | "Public";
  label: string;
  state?: string;
  district?: string;
  facilityId?: string;
  facilityName?: string;
};

export interface UserProfile {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  scope: RoleScope;
  organization: string;
  avatarUrl?: string;
}

export interface RolePreset {
  role: UserRole;
  title: string;
  badge: string;
  scope: RoleScope;
  organization: string;
  description: string;
}

export const ROLE_PRESETS: Record<UserRole, RolePreset> = {
  National: {
    role: "National",
    title: "National Operations Officer",
    badge: "NDMA Command",
    scope: { level: "National", label: "India National" },
    organization: "National Disaster Management Authority",
    description: "Nationwide situational awareness, state-level risk ranking, inter-state escalation",
  },
  State: {
    role: "State",
    title: "State Operations Lead",
    badge: "Telangana SDMA",
    scope: { level: "State", label: "Telangana", state: "Telangana" },
    organization: "Telangana State Disaster Management Authority",
    description: "State operations, district assignment, state-level thermal alerts",
  },
  District: {
    role: "District",
    title: "District Magistrate / Incident Commander",
    badge: "Hyderabad District",
    scope: { level: "District", label: "Hyderabad", state: "Telangana", district: "Hyderabad" },
    organization: "Collectorate & District Magistrate, Hyderabad",
    description: "Local dispatch, facility inspection, responder mobilization, action status",
  },
  EmergencyResponse: {
    role: "EmergencyResponse",
    title: "Field Incident Responder",
    badge: "Fire & Rescue Service",
    scope: { level: "District", label: "Telangana Zone 1", state: "Telangana" },
    organization: "Telangana State Fire & Emergency Services",
    description: "Operational response map, access routes, exposure threats, rapid triage",
  },
  IndustrialSafety: {
    role: "IndustrialSafety",
    title: "Chief Safety Officer",
    badge: "NTPC Ramagundam",
    scope: {
      level: "Facility",
      label: "NTPC Ramagundam STPS",
      state: "Telangana",
      district: "Peddapalli",
      facilityId: "FAC-TG-001",
      facilityName: "NTPC Ramagundam Thermal Power Station",
    },
    organization: "NTPC Limited - Ramagundam",
    description: "Facility perimeter monitoring, stack emission verification, internal evidence",
  },
  Public: {
    role: "Public",
    title: "Citizen / Public Safety View",
    badge: "Public Awareness",
    scope: { level: "Public", label: "Public Access" },
    organization: "Citizen Environmental & Safety Portal",
    description: "Simplified safety maps and verified notices (technical ML & raw FRP hidden)",
  },
};
