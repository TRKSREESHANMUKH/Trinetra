import { apiClient, simulateDelay } from "./client";

import {
  mockEventDetailsMap,
  mockThermalEvents,
} from "../data/mockEvents";

import type {
  EventDetail,
  HumanReview,
  RiskLevel,
  Classification,
} from "../types/event";

/* -------------------------------------------------------------------------- */
/* Backend response types                                                     */
/* -------------------------------------------------------------------------- */

interface BackendEventResponse {
  event_id: string;
  status: string;

  location: {
    latitude: number;
    longitude: number;
  };

  observed_at: string;

  thermal: {
    detection_count: number;
    max_frp_mw: number;
    mean_frp_mw: number;
    brightness_temperature_k: number;
  };

  classification: {
    label: string;
    confidence: number;
    method: string;
  };

  anomaly: {
    score: number;
    raw_score: number;
    status: string;
  };

  risk: {
    score: number;
    severity: string;
    priority: number;
  };

  /*
   * IMPORTANT:
   * The backend can return facility = null when there is no
   * industrial facility association.
   */
  facility: {
    facility_id: string | null;
    name: string | null;
    type: string | null;
    distance_m: number | null;
    association_confidence: number | null;
    association_confidence_type?: string | null;
  } | null;

  /*
   * Landcover can also be null when unavailable.
   */
  landcover: {
    status: string;
    class_code?: string | null;
    class_name?: string | null;
    source?: string | null;
    version?: string | null;
  } | null;

  persistence: {
    historical_active_days: number;
    historical_fire_count: number;
    baseline_days: number;
    persistence_ratio: number;
  };

  explainability: {
    summary: string;
    factors: Array<{
      name: string;
      impact: string;
    }>;
  };

  alert: {
    alert_id: string | null;
    status: string | null;
  } | null;
}

/* -------------------------------------------------------------------------- */
/* Existing frontend schema mapping                                           */
/* -------------------------------------------------------------------------- */

function mapClassification(
  value: string
): Classification {
  switch (value.toLowerCase()) {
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

function mapRiskLevel(
  value: string
): RiskLevel {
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
): "New" | "Acknowledged" | "Investigating" | "Escalated" | "Resolved" {
  switch (value.toUpperCase()) {
    case "ACKNOWLEDGED":
      return "Acknowledged";

    case "INVESTIGATING":
      return "Investigating";

    case "ESCALATED":
      return "Escalated";

    case "RESOLVED":
      return "Resolved";

    default:
      return "New";
  }
}

/* -------------------------------------------------------------------------- */
/* Backend → existing EventDetail schema                                      */
/* -------------------------------------------------------------------------- */

function mapBackendEvent(
  backend: BackendEventResponse,
  fallback?: EventDetail
): EventDetail {
  const classification = mapClassification(
    backend.classification.label
  );

  const riskLevel = mapRiskLevel(
    backend.risk.severity
  );

  /*
   * IMPORTANT:
   * Facility is optional in the backend.
   */
  const facility = backend.facility;

  /*
   * Existing rich mock detail is used only to preserve UI-required
   * fields that the current backend does not expose.
   */
  const base =
    fallback ??
    mockThermalEvents[0];

  const baseDetail =
    fallback ??
    ({
      ...base,

      id: backend.event_id,

      meanFRP:
        backend.thermal.mean_frp_mw,

      brightnessTempK:
        backend.thermal.brightness_temperature_k,

      observations: [],

      confidenceDimensions: {
        classification:
          backend.classification.confidence * 100,

        facilityMatch:
          facility?.association_confidence != null
            ? facility.association_confidence * 100
            : 0,

        anomalyAssessment: 0,
        riskAssessment: 0,
      },

      facilityRelation: {
        facilityId:
          facility?.facility_id ?? "",

        facilityName:
          facility?.name ??
          "No nearby facility",

        category:
          facility?.type ??
          "UNKNOWN",

        operator: "",

        distance_m:
          facility?.distance_m ?? 0,

        insideBoundary: false,

        status: "",

        nearbyFacilityCount: 0,
      },

      historicalContext: {
        similarEvents90d: 0,
        typicalDurationHours: 0,
        typicalFRP: 0,
        currentDurationHours: 0,

        currentPeakFRP:
          backend.thermal.max_frp_mw,

        deviationMultiple: 0,

        assessment: "ELEVATED",

        baselinePoints: [],
      },

      anomalyAssessment: {
        persistence:
          backend.persistence.persistence_ratio > 0.5
            ? "HIGH"
            : backend.persistence.persistence_ratio > 0
              ? "MODERATE"
              : "LOW",

        intensity:
          backend.thermal.max_frp_mw > 100
            ? "HIGH"
            : "MODERATE",

        temporal: "MODERATE",

        spatial:
          facility != null
            ? "MODERATE"
            : "LOW",

        overallRating:
          backend.anomaly.status === "ANOMALY"
            ? "HIGH"
            : "MODERATE",
      },

      riskAssessment: {
        score:
          backend.risk.score * 100,

        level: riskLevel,

        trend: "INCREASING",

        factors: [],
      },

      exposure: {
        populationWithin5km: 0,
        nearestHospitalKm: 0,
        hospitalName: "",
        nearestHighwayM: 0,
        highwayName: "",
        criticalInfraCount: 0,
        nearbySettlements: [],
      },

      evidenceList: [],

      recommendedAction: {
        priority:
          riskLevel === "Critical"
            ? "IMMEDIATE DISPATCH"
            : riskLevel === "High"
              ? "COORDINATED MONITORING"
              : "ROUTINE VERIFICATION",

        headline:
          backend.explainability.summary,

        suggestions: [],

        roleGatedActions: [],
      },

      humanReviews: [],

      operationalLogs: [],
    } as EventDetail);

  const fallbackEvent =
    fallback ?? baseDetail;

  return {
    ...fallbackEvent,

    /* ---------------------------------------------------------------------- */
    /* Core event identity/location                                            */
    /* ---------------------------------------------------------------------- */

    id: backend.event_id,

    latitude:
      backend.location.latitude,

    longitude:
      backend.location.longitude,

    /* ---------------------------------------------------------------------- */
    /* Real classification/risk                                                */
    /* ---------------------------------------------------------------------- */

    classification,

    confidence:
      backend.classification.confidence * 100,

    risk: riskLevel,

    /* ---------------------------------------------------------------------- */
    /* Real thermal values                                                     */
    /* ---------------------------------------------------------------------- */

    frp:
      backend.thermal.max_frp_mw,

    detectedAt:
      backend.observed_at,

    updatedAt:
      backend.observed_at,

    /* ---------------------------------------------------------------------- */
    /* Administrative fields are not provided by backend                      */
    /* ---------------------------------------------------------------------- */

    state:
      fallbackEvent.state ?? "",

    district:
      fallbackEvent.district ?? "",

    /* ---------------------------------------------------------------------- */
    /* Facility information                                                   */
    /* ---------------------------------------------------------------------- */

    facilityName:
      facility?.name ??
      fallbackEvent.facilityName,

    facilityDistanceM:
      facility?.distance_m ??
      fallbackEvent.facilityDistanceM,

    /* ---------------------------------------------------------------------- */
    /* Backend event status                                                   */
    /* ---------------------------------------------------------------------- */

    status:
      mapStatus(backend.status),

    /* ---------------------------------------------------------------------- */
    /* Backend source                                                         */
    /* ---------------------------------------------------------------------- */

    satellite:
      fallbackEvent.satellite ||
      "NOAA-21",

    /* ---------------------------------------------------------------------- */
    /* Persistence                                                            */
    /* ---------------------------------------------------------------------- */

    isPersistent:
      backend.persistence.historical_active_days > 1,

    observationsCount:
      backend.thermal.detection_count,

    /* ---------------------------------------------------------------------- */
    /* Real event-level explanation                                            */
    /* ---------------------------------------------------------------------- */

    whyBullets: [
      backend.explainability.summary,

      ...backend.explainability.factors.map(
        (factor) =>
          `${factor.name}: ${factor.impact}`
      ),
    ],

    /* ---------------------------------------------------------------------- */
    /* Real thermal detail                                                     */
    /* ---------------------------------------------------------------------- */

    meanFRP:
      backend.thermal.mean_frp_mw,

    brightnessTempK:
      backend.thermal.brightness_temperature_k,

    /* ---------------------------------------------------------------------- */
    /* Real confidence dimensions                                              */
    /* ---------------------------------------------------------------------- */

    confidenceDimensions: {
      ...fallbackEvent.confidenceDimensions,

      classification:
        backend.classification.confidence * 100,

      facilityMatch:
        facility?.association_confidence != null
          ? facility.association_confidence * 100
          : 0,
    },

    /* ---------------------------------------------------------------------- */
    /* Real facility relation                                                  */
    /* ---------------------------------------------------------------------- */

    facilityRelation: {
      ...fallbackEvent.facilityRelation,

      facilityId:
        facility?.facility_id ?? "",

      facilityName:
        facility?.name ??
        "No nearby facility",

      category:
        facility?.type ??
        "UNKNOWN",

      distance_m:
        facility?.distance_m ?? 0,
    },

    /* ---------------------------------------------------------------------- */
    /* Historical context                                                     */
    /* ---------------------------------------------------------------------- */

    historicalContext: {
      ...fallbackEvent.historicalContext,

      currentPeakFRP:
        backend.thermal.max_frp_mw,
    },

    /* ---------------------------------------------------------------------- */
    /* Real anomaly result                                                    */
    /* ---------------------------------------------------------------------- */

    anomalyAssessment: {
      ...fallbackEvent.anomalyAssessment,

      persistence:
        backend.persistence.persistence_ratio > 0.5
          ? "HIGH"
          : backend.persistence.persistence_ratio > 0
            ? "MODERATE"
            : "LOW",

      spatial:
        facility != null
          ? "MODERATE"
          : "LOW",

      overallRating:
        backend.anomaly.status === "ANOMALY"
          ? "HIGH"
          : fallbackEvent.anomalyAssessment
            .overallRating,
    },

    /* ---------------------------------------------------------------------- */
    /* Real risk result                                                       */
    /* ---------------------------------------------------------------------- */

    riskAssessment: {
      ...fallbackEvent.riskAssessment,

      score:
        backend.risk.score * 100,

      level:
        riskLevel,

      factors:
        backend.explainability.factors.map(
          (factor) => {
            const impact =
              factor.impact.toUpperCase();

            const severity =
              impact === "CRITICAL"
                ? "CRITICAL"
                : impact === "HIGH"
                  ? "HIGH"
                  : impact === "LOW"
                    ? "LOW"
                    : "MODERATE";

            return {
              label: factor.name,
              severity,
              description:
                `${factor.name}: ${factor.impact}`,
            };
          }
        ),
    },

    /* ---------------------------------------------------------------------- */
    /* Real current observation                                               */
    /* ---------------------------------------------------------------------- */

    observations: [
      {
        id:
          `OBS-${backend.event_id}`,

        timestamp:
          backend.observed_at,

        frp:
          backend.thermal.max_frp_mw,

        brightnessTempK:
          backend.thermal.brightness_temperature_k,

        confidence:
          backend.classification.confidence * 100,

        satellite:
          "NOAA-21",

        latitude:
          backend.location.latitude,

        longitude:
          backend.location.longitude,
      },
    ],

    /* ---------------------------------------------------------------------- */
    /* Unsupported rich UI fields                                             */
    /* ---------------------------------------------------------------------- */

    /*
     * These remain from the existing frontend fallback because
     * the current backend event endpoint does not provide them.
     */
    exposure:
      fallbackEvent.exposure,

    evidenceList:
      fallbackEvent.evidenceList,

    recommendedAction:
      fallbackEvent.recommendedAction,

    humanReviews:
      fallbackEvent.humanReviews,

    operationalLogs:
      fallbackEvent.operationalLogs,

    durationHours:
      fallbackEvent.durationHours,
  };
}

/* -------------------------------------------------------------------------- */
/* Local store                                                                */
/* -------------------------------------------------------------------------- */

const eventDetailsStore: Record<
  string,
  EventDetail
> = {
  ...mockEventDetailsMap,
};

/* -------------------------------------------------------------------------- */
/* REAL EVENT LOOKUP                                                          */
/* -------------------------------------------------------------------------- */

export async function getEventById(
  eventId: string
): Promise<EventDetail | null> {
  try {
    const response =
      await apiClient.get<BackendEventResponse>(
        `/api/v1/events/${encodeURIComponent(eventId)}`
      );

    const backendEvent =
      response.data;

    /*
     * Existing rich mock detail is used only for fields
     * not currently exposed by the backend.
     */
    const existingDetail =
      eventDetailsStore[eventId];

    const mapped =
      mapBackendEvent(
        backendEvent,
        existingDetail
      );

    eventDetailsStore[eventId] =
      mapped;

    return mapped;
  } catch (error) {
    console.warn(
      "Event backend unavailable. Falling back to existing mock event detail.",
      error
    );

    /*
     * Existing rich mock event.
     */
    if (eventDetailsStore[eventId]) {
      return simulateDelay(
        eventDetailsStore[eventId]
      );
    }

    /*
     * Existing fallback for mock events that
     * don't have rich detail records.
     */
    const baseEvent =
      mockThermalEvents.find(
        (event) =>
          event.id === eventId
      );

    if (!baseEvent) {
      return null;
    }

    const fallbackDetail: EventDetail = {
      ...baseEvent,

      meanFRP:
        baseEvent.frp,

      brightnessTempK: 0,

      observations: [],

      confidenceDimensions: {
        classification:
          baseEvent.confidence,

        facilityMatch:
          baseEvent.facilityName
            ? 0
            : 0,

        anomalyAssessment: 0,

        riskAssessment: 0,
      },

      facilityRelation: {
        facilityId: "",

        facilityName:
          baseEvent.facilityName ??
          "No nearby facility",

        category: "",

        operator: "",

        distance_m:
          baseEvent.facilityDistanceM ??
          0,

        insideBoundary: false,

        status: "",

        nearbyFacilityCount: 0,
      },

      historicalContext: {
        similarEvents90d: 0,
        typicalDurationHours: 0,
        typicalFRP: 0,

        currentDurationHours:
          baseEvent.durationHours,

        currentPeakFRP:
          baseEvent.frp,

        deviationMultiple: 0,

        assessment: "ELEVATED",

        baselinePoints: [],
      },

      anomalyAssessment: {
        persistence:
          baseEvent.isPersistent
            ? "HIGH"
            : "LOW",

        intensity:
          "MODERATE",

        temporal:
          "MODERATE",

        spatial:
          "LOW",

        overallRating:
          baseEvent.risk === "Critical"
            ? "HIGH"
            : "MODERATE",
      },

      riskAssessment: {
        score: 0,

        level:
          baseEvent.risk,

        trend:
          "INCREASING",

        factors: [],
      },

      exposure: {
        populationWithin5km: 0,
        nearestHospitalKm: 0,
        hospitalName: "",
        nearestHighwayM: 0,
        highwayName: "",
        criticalInfraCount: 0,
        nearbySettlements: [],
      },

      evidenceList: [],

      recommendedAction: {
        priority:
          baseEvent.risk === "Critical"
            ? "IMMEDIATE DISPATCH"
            : "COORDINATED MONITORING",

        headline:
          "Verify the thermal event.",

        suggestions: [],

        roleGatedActions: [],
      },

      humanReviews: [],

      operationalLogs: [],
    };

    eventDetailsStore[eventId] =
      fallbackDetail;

    return simulateDelay(
      fallbackDetail
    );
  }
}

/* -------------------------------------------------------------------------- */
/* HUMAN REVIEW                                                               */
/* -------------------------------------------------------------------------- */

export async function submitHumanReview(
  eventId: string,
  review: HumanReview
): Promise<EventDetail> {
  /*
   * Backend MVP currently does not expose a verified
   * human-review mutation endpoint.
   *
   * Preserve existing frontend-local behavior.
   */
  const detail =
    await getEventById(eventId);

  if (!detail) {
    throw new Error(
      "Event not found"
    );
  }

  detail.humanReviews.unshift(
    review
  );

  detail.operationalLogs.unshift({
    timestamp: "Just now",

    stage: "HUMAN REVIEW",

    description:
      `Reviewed as ${review.decision} by ${review.reviewer} (${review.role}): "${review.notes}"`,

    actor:
      review.reviewer,

    badgeColor:
      "text-emerald-400 bg-emerald-500/10",
  });

  eventDetailsStore[eventId] =
    detail;

  return simulateDelay(
    detail
  );
}