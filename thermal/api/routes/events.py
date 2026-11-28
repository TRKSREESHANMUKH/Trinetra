from __future__ import annotations

from fastapi import APIRouter, HTTPException
from typing import Any
import hashlib
import pandas as pd
from ..repository import repository
from ..responses import explainability_factors
from ..values import (
    alert_id_for_coordinate,
    association_confidence,
    classify_alert,
    clean_bool,
    clean_float,
    clean_int,
    iso_utc,
    normalized_anomaly_score,
    priority_to_severity,
    risk_score_from_evidence,
)

router = APIRouter()


@router.get(
    "/api/v1/events/{event_id}",
)
def event_analysis(
    event_id: str,
) -> dict[str, Any]:

    repository.ensure_loaded()

    row = repository.get_event(
        event_id
    )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Event not found.",
        )

    coordinate_id = str(
        row["coordinate_id"]
    )

    anomaly_score_raw = clean_float(
        row["fusion_score"]
    )

    industry_distance = clean_float(
        row["nearest_industry_distance_m"]
    )

    facility = None

    if clean_bool(
        row["industry_match"]
    ):
        facility_name = (
            str(
                row["nearest_facility_name"]
            )
            if pd.notna(
                row.get(
                    "nearest_facility_name"
                )
            )
            else None
        )

        facility = {
            "facility_id": (
                f"FAC-"
                f"{hashlib.sha1(facility_name.encode()).hexdigest()[:8].upper()}"
                if facility_name
                else None
            ),
            "name": facility_name,
            "type": "INDUSTRIAL_FACILITY",
            "distance_m": industry_distance,
            "association_confidence": association_confidence(industry_distance),
            "association_confidence_type": "distance_proximity_indicator",
        }

    landcover = None

    if str(
        row.get(
            "landcover_status",
            "",
        )
    ).upper() == "AVAILABLE":

        landcover = {
            "status": "AVAILABLE",
            "class_code": (
                str(
                    int(
                        float(
                            row["landcover_class_code"]
                        )
                    )
                )
                if pd.notna(
                    row.get(
                        "landcover_class_code"
                    )
                )
                else None
            ),
            "class_name": (
                str(
                    row["landcover_class_name"]
                )
                if pd.notna(
                    row.get(
                        "landcover_class_name"
                    )
                )
                else None
            ),
            "source": (
                str(
                    row.get(
                        "landcover_source_name"
                    )
                )
                if pd.notna(
                    row.get(
                        "landcover_source_name"
                    )
                )
                else None
            ),
            "version": (
                str(
                    row.get(
                        "landcover_source_version"
                    )
                )
                if pd.notna(
                    row.get(
                        "landcover_source_version"
                    )
                )
                else None
            ),
        }

    alert = None

    if classify_alert(row):

        alert = {
            "alert_id": alert_id_for_coordinate(
                coordinate_id
            ),
            "status": "OPEN",
        }

    persistence_days = clean_int(
        row.get(
            "historical_active_days"
        )
    )

    observed_at = iso_utc(
        row.get("observed_at")
    )

    if observed_at is None:
        observed_at = iso_utc(
            repository.loaded_at
        )

    return {
        "event_id": event_id,
        "status": (
            "ACTIVE"
            if classify_alert(row)
            else (
                "NEW"
                if clean_bool(
                    row.get("new_location")
                )
                else "MONITORED"
            )
        ),
        "location": {
            "latitude": clean_float(
                row["latitude"]
            ),
            "longitude": clean_float(
                row["longitude"]
            ),
        },
        "observed_at": observed_at,
        "thermal": {
            "detection_count": clean_int(
                row.get(
                    "detection_count"
                )
            ),
            "max_frp_mw": clean_float(
                row.get(
                    "max_frp_mw"
                )
            ),
            "mean_frp_mw": clean_float(
                row.get(
                    "mean_frp_mw"
                )
            ),
            "brightness_temperature_k": clean_float(
                row.get(
                    "max_bright_ti4_k"
                )
            ),
        },
        "classification": {
            "label": str(
                row["final_classification"]
            ),
            "confidence": clean_float(
                row["mean_vote_confidence"]
            ),
            "method": "ML_PLUS_CONTEXT_RULES",
        },
        "anomaly": {
            "score": normalized_anomaly_score(
                anomaly_score_raw
            ),
            "raw_score": anomaly_score_raw,
            "status": (
                "STRONG_ANOMALY"
                if anomaly_score_raw is not None
                and anomaly_score_raw >= 5.0
                else (
                    "ANOMALY"
                    if classify_alert(row)
                    else (
                        "NEW_LOCATION"
                        if clean_bool(
                            row.get("new_location")
                        )
                        else "NORMAL"
                    )
                )
            ),
        },
        "risk": {
            "score": risk_score_from_evidence(
                row["fusion_evidence_score"]
            ),
            "severity": priority_to_severity(
                row["fusion_priority"]
            ),
            "priority": clean_float(
                row["fusion_evidence_score"]
            ),
        },
        "facility": facility,
        "landcover": landcover,
        "persistence": {
            "historical_active_days": persistence_days,
            "historical_fire_count": clean_float(
                row.get(
                    "historical_fire_count"
                )
            ),
            "baseline_days": clean_int(
                row.get(
                    "baseline_days"
                )
            ),
            "persistence_ratio": clean_float(
                row.get(
                    "persistence_ratio"
                )
            ),
        },
        "explainability": {
            "summary": str(
                row["classification_reason"]
            ),
            "factors": explainability_factors(
                row
            ),
        },
        "alert": alert,
    }
