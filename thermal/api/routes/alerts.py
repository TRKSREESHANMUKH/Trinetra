from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from typing import Any, Optional
import pandas as pd
from ..config import VALID_CLASSIFICATIONS
from ..repository import repository
from ..values import (
    alert_id_for_coordinate,
    classify_alert,
    clean_float,
    event_id_for_coordinate,
    iso_utc,
    normalized_anomaly_score,
    priority_to_severity,
    risk_score_from_evidence,
    scope_payload,
)

router = APIRouter()


@router.get(
    "/api/v1/alerts",
)
def alerts(
    severity: Optional[str] = None,
    status: Optional[str] = "OPEN",
    classification: Optional[str] = None,
    page: int = Query(
        default=1,
        ge=1,
    ),
    page_size: int = Query(
        default=50,
        ge=1,
        le=200,
    ),
) -> dict[str, Any]:

    repository.ensure_loaded()

    df = repository.enriched_data()

    # MVP: open alerts are current anomalies.
    df = df[
        df.apply(
            classify_alert,
            axis=1,
        )
    ].copy()

    if severity:
        severity = (
            severity
            .strip()
            .upper()
        )

        if severity not in {
            "CRITICAL",
            "HIGH",
            "MEDIUM",
            "LOW",
        }:
            raise HTTPException(
                status_code=400,
                detail="Invalid severity.",
            )

        df = df[
            df["fusion_priority"]
            .map(priority_to_severity)
            == severity
        ]

    if status:
        status = status.strip().upper()

        if status not in {
            "OPEN",
            "ACKNOWLEDGED",
        }:
            raise HTTPException(
                status_code=400,
                detail="Invalid status.",
            )

        # ACKNOWLEDGED is not persisted yet in MVP.
        if status == "ACKNOWLEDGED":
            df = df.iloc[0:0]

    if classification:
        classification = (
            classification
            .strip()
            .lower()
        )

        if classification not in VALID_CLASSIFICATIONS:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Unsupported classification. "
                    f"Allowed: {sorted(VALID_CLASSIFICATIONS)}"
                ),
            )

        df = df[
            df["final_classification"]
            == classification
        ]

    df["_severity_rank"] = (
        df["fusion_priority"]
        .map(
            {
                "P1_CRITICAL": 4,
                "P2_HIGH": 3,
                "P3_MEDIUM": 2,
                "P4_LOW": 1,
            }
        )
        .fillna(0)
    )

    df = df.sort_values(
        by=[
            "_severity_rank",
            "fusion_evidence_score",
            "fusion_score",
        ],
        ascending=[False, False, False],
    )

    total = len(df)

    start = (
        page - 1
    ) * page_size

    end = (
        start + page_size
    )

    page_df = df.iloc[
        start:end
    ]

    payload = []

    for _, row in page_df.iterrows():

        coordinate_id = str(
            row["coordinate_id"]
        )

        payload.append(
            {
                "alert_id": alert_id_for_coordinate(
                    coordinate_id
                ),
                "event_id": event_id_for_coordinate(
                    coordinate_id
                ),
                "severity": priority_to_severity(
                    row["fusion_priority"]
                ),
                "priority": clean_float(
                    row["fusion_evidence_score"]
                ),
                "status": "OPEN",
                "classification": str(
                    row["final_classification"]
                ),
                "confidence": clean_float(
                    row["mean_vote_confidence"]
                ),
                "risk_score": risk_score_from_evidence(
                    row["fusion_evidence_score"]
                ),
                "anomaly_score": normalized_anomaly_score(
                    row["fusion_score"]
                ),
                "location": {
                    "latitude": clean_float(
                        row["latitude"]
                    ),
                    "longitude": clean_float(
                        row["longitude"]
                    ),
                },
                "facility_name": (
                    str(row["nearest_facility_name"])
                    if pd.notna(
                        row.get(
                            "nearest_facility_name"
                        )
                    )
                    else None
                ),
                "created_at": iso_utc(
                    row.get("observed_at")
                ),
                "summary": str(
                    row["classification_reason"]
                ),
            }
        )

    return {
        "scope": scope_payload(),
        "alerts": payload,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
        },
    }
