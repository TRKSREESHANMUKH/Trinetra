import { apiClient, simulateDelay } from "./client";

import { mockThermalEvents } from "../data/mockEvents";
import { mockFacilities } from "../data/mockFacilities";

import type {
  ThermalEvent,
  RiskLevel,
  Classification,
} from "../types/event";
import type { Facility } from "../types/facility";

export interface LiveMapFilters {
  risk?: RiskLevel | "All";
  classification?: Classification | "All";
  facilityType?: string | "All";
  minConfidence?: number;
  minFRP?: number;
  persistentOnly?: boolean;
}

/* -------------------------------------------------------------------------- */
/* Backend response types                                                     */
/* -------------------------------------------------------------------------- */

interface BackendHotspot {
  event_id: string;

  location: {
    latitude: number;
    longitude: number;
  };

  classification: string;
  confidence: number;
  severity: string;

  frp: {
    max_mw: number;
    mean_mw: number;
  };

  observed_at: string;

  facility: {
    facility_id?: string;
    name?: string;
    category?: string;
  } | null;

  alert: {
    alert_id?: string;
    status?: string;
  } | null;
}

interface BackendLiveMapResponse {
  scope: unknown;
  last_updated: string;
  hotspot_count: number;
  hotspots: BackendHotspot[];
}

/* -------------------------------------------------------------------------- */
/* Backend → existing frontend classification mapping                         */
/* -------------------------------------------------------------------------- */

function mapClassification(value: string): Classification {
  switch (value) {
    case "industrial_event":
    case "industrial_persistent":
      return "Industrial";

    case "wildfire":
      return "Wildfire";

    case "agricultural_burning":
      return "Agricultural";

    case "uncertain":
    case "other_source":
    default:
      return "Unknown";
  }
}

/* -------------------------------------------------------------------------- */
/* Backend → existing frontend risk mapping                                   */
/* -------------------------------------------------------------------------- */

function mapRisk(value: string): RiskLevel {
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
      return "Moderate";
  }
}

/* -------------------------------------------------------------------------- */
/* Backend hotspot → existing ThermalEvent schema                             */
/* -------------------------------------------------------------------------- */

function mapBackendHotspot(item: BackendHotspot): ThermalEvent {
  return {
    id: item.event_id,

    latitude: item.location.latitude,
    longitude: item.location.longitude,

    risk: mapRisk(item.severity),

    classification: mapClassification(item.classification),

    // Backend confidence is 0–1.
    // Existing frontend schema expects percentage 0–100.
    confidence: item.confidence * 100,

    // Keep the frontend FRP contract as a single numeric value.
    frp: item.frp.max_mw,

    detectedAt: item.observed_at,
    updatedAt: item.observed_at,

    /*
     * Current live-map endpoint does not expose administrative
     * state/district information.
     */
    state: "",
    district: "",

    /*
     * Preserve the facility name supplied by the backend.
     */
    facilityName: item.facility?.name,

    /*
     * Existing frontend expects one of its known status values.
     * The current backend exposes OPEN from the live-map endpoint.
     */
    status:
      item.alert?.status?.toUpperCase() === "ACKNOWLEDGED"
        ? "Acknowledged"
        : "New",

    /*
     * Current backend source is FIRMS VIIRS NOAA-21.
     */
    satellite: "NOAA-21",

    /*
     * Duration is not currently supplied by the live-map API.
     */
    durationHours: 0,

    /*
     * Persistence is not currently supplied by the live-map API.
     *
     * Do not fabricate persistence information.
     */
    isPersistent: false,

    /*
     * Each live-map record represents the current aggregated
     * coordinate-level observation.
     */
    observationsCount: 1,

    whyBullets: [],
  };
}

/* -------------------------------------------------------------------------- */
/* Live Map                                                                   */
/* -------------------------------------------------------------------------- */

export async function getLiveMapEvents(
  filters?: LiveMapFilters
): Promise<ThermalEvent[]> {
  try {
    /*
     * IMPORTANT:
     *
     * The backend /api/v1/livemap/ endpoint currently supports:
     *   - from
     *   - to
     *   - classification
     *
     * It does NOT expose the complete frontend filter contract.
     *
     * Therefore we intentionally request the complete current hotspot
     * dataset and apply all existing frontend filters locally.
     *
     * This preserves the current map UI and all of its interactions.
     */
    const response = await apiClient.get<BackendLiveMapResponse>(
      "/api/v1/livemap/"
    );

    const events = response.data.hotspots.map(
      mapBackendHotspot
    );

    let filtered = events;

    /* ---------------------------------------------------------------------- */
    /* Existing frontend risk filter                                         */
    /* ---------------------------------------------------------------------- */

    if (
      filters?.risk &&
      filters.risk !== "All"
    ) {
      filtered = filtered.filter(
        (event) =>
          event.risk === filters.risk
      );
    }

    /* ---------------------------------------------------------------------- */
    /* Existing frontend classification filter                               */
    /* ---------------------------------------------------------------------- */

    if (
      filters?.classification &&
      filters.classification !== "All"
    ) {
      filtered = filtered.filter(
        (event) =>
          event.classification ===
          filters.classification
      );
    }

    /* ---------------------------------------------------------------------- */
    /* Existing frontend confidence filter                                   */
    /* ---------------------------------------------------------------------- */

    if (
      filters?.minConfidence !== undefined
    ) {
      filtered = filtered.filter(
        (event) =>
          event.confidence >=
          filters.minConfidence!
      );
    }

    /* ---------------------------------------------------------------------- */
    /* Existing frontend FRP filter                                          */
    /* ---------------------------------------------------------------------- */

    if (filters?.minFRP !== undefined) {
      filtered = filtered.filter(
        (event) =>
          event.frp >=
          filters.minFRP!
      );
    }

    /* ---------------------------------------------------------------------- */
    /* Existing frontend persistence filter                                  */
    /* ---------------------------------------------------------------------- */

    /*
     * The backend live-map payload currently does not contain persistence.
     * Therefore this filter intentionally returns no records rather than
     * falsely labeling current hotspots as persistent.
     */
    if (filters?.persistentOnly) {
      filtered = filtered.filter(
        (event) => event.isPersistent
      );
    }

    return filtered;
  } catch (error) {
    console.warn(
      "Live Map backend unavailable. Falling back to existing mock data.",
      error
    );

    /*
     * Existing map behavior remains available as a complete fallback.
     */
    let events = [...mockThermalEvents];

    if (filters?.risk && filters.risk !== "All") {
      events = events.filter(
        (event) =>
          event.risk === filters.risk
      );
    }

    if (
      filters?.classification &&
      filters.classification !== "All"
    ) {
      events = events.filter(
        (event) =>
          event.classification ===
          filters.classification
      );
    }

    if (
      filters?.minConfidence !== undefined
    ) {
      events = events.filter(
        (event) =>
          event.confidence >=
          (filters.minConfidence || 0)
      );
    }

    if (filters?.minFRP !== undefined) {
      events = events.filter(
        (event) =>
          event.frp >=
          (filters.minFRP || 0)
      );
    }

    if (filters?.persistentOnly) {
      events = events.filter(
        (event) => event.isPersistent
      );
    }

    return simulateDelay(events);
  }
}

/* -------------------------------------------------------------------------- */
/* Facilities                                                                 */
/* -------------------------------------------------------------------------- */

export async function getFacilities(): Promise<Facility[]> {
  /*
   * No standalone facilities endpoint currently exists in the backend.
   *
   * Keep the existing frontend facility source so the map retains all
   * existing facility-related interactions and presentation.
   */
  return simulateDelay(mockFacilities);
}