from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Query
from typing import Any, Optional
import pandas as pd
from ..repository import repository
from ..values import (
    alert_id_for_coordinate,
    classify_alert,
    clean_float,
    event_id_for_coordinate,
    iso_utc,
    priority_to_severity,
    scope_payload,
)

router = APIRouter()


@router.get(
    "/api/v1/dashboard/",
)
def dashboard(
    from_: Optional[str] = Query(
        default=None,
        alias="from",
    ),
    to: Optional[str] = None,
) -> dict[str, Any]:

    repository.ensure_loaded()

    df = repository.enriched_data()

    # Current available data window.
    observed = pd.to_datetime(
        df["observed_at"] if "observed_at" in df.columns else pd.Series(pd.NaT, index=df.index),
        errors="coerce",
        utc=True,
    )

    if observed.notna().any():

        latest_time = observed.max()

        if from_:
            start_time = pd.to_datetime(
                from_,
                errors="coerce",
                utc=True,
            )

            if pd.isna(start_time):
                start_time = (
                    latest_time
                    - timedelta(days=7)
                )

        else:
            start_time = (
                latest_time
                - timedelta(days=7)
            )

        if to:
            end_time = pd.to_datetime(
                to,
                errors="coerce",
                utc=True,
            )

            if pd.isna(end_time):
                end_time = latest_time

        else:
            end_time = latest_time

    else:
        latest_time = (
            repository.loaded_at
            or datetime.now(
                timezone.utc
            )
        )

        start_time = (
            latest_time
            - timedelta(days=7)
        )

        end_time = latest_time

    # For the MVP, current fused observations are the authoritative
    # classified/intelligence dataset.
    period_df = df[
        observed.between(
            start_time,
            end_time,
            inclusive="both",
        )
        | observed.isna()
    ].copy()

    # KPIs.
    total_hotspots = len(
        period_df
    )

    total_events = int(
        period_df["coordinate_id"]
        .nunique()
    )

    alert_df = period_df[
        period_df.apply(
            classify_alert,
            axis=1,
        )
    ]

    active_alerts = len(
        alert_df
    )

    critical_alerts = int(
        (
            alert_df["fusion_priority"]
            == "P1_CRITICAL"
        ).sum()
    )

    high_alerts = int(
        (
            alert_df["fusion_priority"]
            == "P2_HIGH"
        ).sum()
    )

    classification_counts = (
        period_df["final_classification"]
        .value_counts()
        .to_dict()
    )

    # Trend: use available FIRMS observation timestamps.
    if not period_df.empty:
        trend_df = (
            period_df
            .assign(
                trend_date=pd.to_datetime(
                    period_df["observed_at"],
                    errors="coerce",
                    utc=True,
                ).dt.date
            )
            .dropna(
                subset=["trend_date"]
            )
        )

        if not trend_df.empty:
            event_trend = (
                trend_df
                .groupby("trend_date")["coordinate_id"]
                .nunique()
            )

            alert_trend = (
                trend_df[
                    trend_df.apply(
                        classify_alert,
                        axis=1,
                    )
                ]
                .groupby("trend_date")["coordinate_id"]
                .nunique()
            )

            all_dates = pd.date_range(
                start=start_time.date(),
                end=end_time.date(),
                freq="D",
            )

            trend = []

            for date_value in all_dates:

                day = date_value.date()

                trend.append(
                    {
                        "date": str(day),
                        "events": int(
                            event_trend.get(
                                day,
                                0,
                            )
                        ),
                        "alerts": int(
                            alert_trend.get(
                                day,
                                0,
                            )
                        ),
                    }
                )

        else:
            trend = []

    else:
        trend = []

    # Top alerts.
    alert_df = alert_df.copy()

    if not alert_df.empty:
        alert_df["_severity_rank"] = (
            alert_df["fusion_priority"]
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

        alert_df = alert_df.sort_values(
            by=[
                "_severity_rank",
                "fusion_evidence_score",
                "fusion_score",
            ],
            ascending=[False, False, False],
        )

    top_alerts = []

    for _, row in alert_df.head(5).iterrows():

        coordinate_id = str(
            row["coordinate_id"]
        )

        top_alerts.append(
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
            }
        )

    return {
        "scope": scope_payload(),
        "period": {
            "from": iso_utc(
                start_time
            ),
            "to": iso_utc(
                end_time
            ),
        },
        "kpis": {
            "total_hotspots": total_hotspots,
            "total_events": total_events,
            "active_alerts": active_alerts,
            "critical_alerts": critical_alerts,
            "high_alerts": high_alerts,
            "industrial_events": int(
                classification_counts.get(
                    "industrial_event",
                    0,
                )
            ),
            "industrial_persistent": int(
                classification_counts.get(
                    "industrial_persistent",
                    0,
                )
            ),
            "wildfires": int(
                classification_counts.get(
                    "wildfire",
                    0,
                )
            ),
            "agricultural_burning": int(
                classification_counts.get(
                    "agricultural_burning",
                    0,
                )
            ),
            "other_source": int(
                classification_counts.get(
                    "other_source",
                    0,
                )
            ),
            "uncertain": int(
                classification_counts.get(
                    "uncertain",
                    0,
                )
            ),
        },
        "trend": trend,
        "classification_breakdown": {
            "industrial_event": int(
                classification_counts.get(
                    "industrial_event",
                    0,
                )
            ),
            "industrial_persistent": int(
                classification_counts.get(
                    "industrial_persistent",
                    0,
                )
            ),
            "wildfire": int(
                classification_counts.get(
                    "wildfire",
                    0,
                )
            ),
            "agricultural_burning": int(
                classification_counts.get(
                    "agricultural_burning",
                    0,
                )
            ),
            "other_source": int(
                classification_counts.get(
                    "other_source",
                    0,
                )
            ),
            "uncertain": int(
                classification_counts.get(
                    "uncertain",
                    0,
                )
            ),
        },
        "top_alerts": top_alerts,
        "last_updated": iso_utc(
            repository.loaded_at
        ),
    }
