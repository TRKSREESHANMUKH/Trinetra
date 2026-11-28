from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from typing import Any, Optional
import pandas as pd
from ..config import VALID_CLASSIFICATIONS
from ..repository import repository
from ..responses import hotspot_payload
from ..values import iso_utc

router = APIRouter()


@router.get(
    "/api/v1/livemap/",
)
def live_map(
    from_: Optional[str] = Query(
        default=None,
        alias="from",
    ),
    to: Optional[str] = None,
    classification: Optional[str] = None,
) -> dict[str, Any]:

    repository.ensure_loaded()

    df = repository.enriched_data()

    if from_:
        from_timestamp = pd.to_datetime(
            from_,
            errors="coerce",
            utc=True,
        )

        if pd.notna(from_timestamp):
            df = df[
                pd.to_datetime(
                    df["observed_at"],
                    errors="coerce",
                    utc=True,
                ) >= from_timestamp
            ]

    if to:
        to_timestamp = pd.to_datetime(
            to,
            errors="coerce",
            utc=True,
        )

        if pd.notna(to_timestamp):
            df = df[
                pd.to_datetime(
                    df["observed_at"],
                    errors="coerce",
                    utc=True,
                ) <= to_timestamp
            ]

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

    df = df.sort_values(
        by=[
            "fusion_evidence_score",
            "fusion_score",
        ],
        ascending=[False, False],
    )

    hotspots = [
        hotspot_payload(row)
        for _, row in df.iterrows()
    ]

    latest_observed = None

    if not df.empty:
        latest_observed = iso_utc(
            pd.to_datetime(
                df["observed_at"],
                errors="coerce",
                utc=True,
            ).max()
        )

    return {
        "map": {
            "scope_type": "NATIONAL",
            "scope_id": "IN",
            "scope_name": "India",
            "center": {
                "latitude": 22.5,
                "longitude": 79.0,
            },
            "default_zoom": 5,
        },
        "last_updated": (
            latest_observed
            or iso_utc(repository.loaded_at)
        ),
        "hotspot_count": len(hotspots),
        "hotspots": hotspots,
    }
