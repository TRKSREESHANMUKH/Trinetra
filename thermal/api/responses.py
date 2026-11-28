from __future__ import annotations

from typing import Any
import hashlib
import pandas as pd
from .repository import repository
from .values import (
    alert_id_for_coordinate,
    classify_alert,
    clean_bool,
    clean_float,
    event_id_for_coordinate,
    iso_utc,
    priority_to_severity,
)


def hotspot_payload(
    row: pd.Series,
) -> dict[str, Any]:

    coordinate_id = str(
        row["coordinate_id"]
    )

    severity = priority_to_severity(
        row["fusion_priority"]
    )

    observed_at = iso_utc(
        row.get("observed_at")
    )

    if observed_at is None:
        observed_at = iso_utc(
            repository.loaded_at
        )

    facility = None

    if clean_bool(row.get("industry_match")):
        facility = {
            "facility_id": (
                f"FAC-"
                f"{hashlib.sha1(str(row.get('nearest_facility_name')).encode()).hexdigest()[:8].upper()}"
                if pd.notna(
                    row.get("nearest_facility_name")
                )
                else None
            ),
            "name": (
                str(row["nearest_facility_name"])
                if pd.notna(
                    row.get("nearest_facility_name")
                )
                else None
            ),
            "category": "industrial_facility",
        }

    alert = None

    if classify_alert(row):
        alert = {
            "alert_id": alert_id_for_coordinate(
                coordinate_id
            ),
            "status": "OPEN",
        }

    return {
        "event_id": event_id_for_coordinate(
            coordinate_id
        ),
        "location": {
            "latitude": clean_float(
                row["latitude"]
            ),
            "longitude": clean_float(
                row["longitude"]
            ),
        },
        "classification": str(
            row["final_classification"]
        ),
        "confidence": clean_float(
            row["mean_vote_confidence"]
        ),
        "severity": severity,
        "frp": {
            "max_mw": clean_float(
                row.get("max_frp_mw")
            ),
            "mean_mw": clean_float(
                row.get("mean_frp_mw")
            ),
        },
        "observed_at": observed_at,
        "facility": facility,
        "alert": alert,
    }


def explainability_factors(
    row: pd.Series,
) -> list[dict[str, str]]:

    factors = []

    anomaly_score = clean_float(
        row.get("fusion_score")
    )

    if clean_bool(row.get("anomaly_evidence")):
        impact = (
            "HIGH"
            if anomaly_score is not None
            and anomaly_score >= 5.0
            else "MEDIUM"
        )

        factors.append(
            {
                "name": "Historical deviation",
                "impact": impact,
            }
        )

    if clean_bool(row.get("industry_match")):
        factors.append(
            {
                "name": "Facility proximity",
                "impact": "HIGH",
            }
        )

    landcover = row.get(
        "landcover_class_name"
    )

    if (
        landcover is not None
        and not pd.isna(landcover)
    ):
        factors.append(
            {
                "name": "Land-cover context",
                "impact": "MEDIUM",
            }
        )

    if clean_bool(
        row.get("persistent_source")
    ):
        factors.append(
            {
                "name": "Historical persistence",
                "impact": "HIGH",
            }
        )

    if not factors:
        factors.append(
            {
                "name": "Thermal source context",
                "impact": "MEDIUM",
            }
        )

    return factors
