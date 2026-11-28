from __future__ import annotations

from typing import Any, Optional
import hashlib
import numpy as np
import pandas as pd
from .config import DEMO_SCOPE, INDUSTRY_RADIUS_M


def iso_utc(value: Any) -> Optional[str]:
    if value is None or pd.isna(value):
        return None

    timestamp = pd.to_datetime(
        value,
        errors="coerce",
        utc=True,
    )

    if pd.isna(timestamp):
        return None

    return timestamp.isoformat().replace("+00:00", "Z")


def clean_float(value: Any) -> Optional[float]:
    if value is None:
        return None

    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    if not np.isfinite(value):
        return None

    return value


def clean_int(value: Any) -> Optional[int]:
    if value is None:
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clean_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value

    if value is None or pd.isna(value):
        return False

    if isinstance(value, str):
        return value.strip().lower() in {
            "true",
            "1",
            "yes",
            "y",
        }

    return bool(value)


def scope_payload() -> dict[str, str]:
    return dict(DEMO_SCOPE)


def event_id_for_coordinate(coordinate_id: str) -> str:
    digest = hashlib.sha1(
        coordinate_id.encode("utf-8")
    ).hexdigest()[:10].upper()

    return f"EVT-{digest}"


def alert_id_for_coordinate(coordinate_id: str) -> str:
    digest = hashlib.sha1(
        f"ALERT:{coordinate_id}".encode("utf-8")
    ).hexdigest()[:10].upper()

    return f"ALT-{digest}"


def severity_rank(severity: str) -> int:
    return {
        "CRITICAL": 4,
        "HIGH": 3,
        "MEDIUM": 2,
        "LOW": 1,
    }.get(
        str(severity).upper(),
        0,
    )


def priority_to_severity(priority: Any) -> str:
    value = str(priority).upper()

    if value == "P1_CRITICAL":
        return "CRITICAL"

    if value == "P2_HIGH":
        return "HIGH"

    if value == "P3_MEDIUM":
        return "MEDIUM"

    return "LOW"


def normalized_anomaly_score(raw_score: Any) -> Optional[float]:
    """
    The robust anomaly model is capped at 10.
    This is an API display normalization, not a probability.
    """
    score = clean_float(raw_score)

    if score is None:
        return None

    return round(
        max(0.0, min(score / 10.0, 1.0)),
        4,
    )


def risk_score_from_evidence(value: Any) -> Optional[float]:
    """
    Fusion evidence score ranges approximately 0-100.
    This is exposed as a normalized UI risk indicator,
    not as a calibrated probability.
    """
    score = clean_float(value)

    if score is None:
        return None

    return round(
        max(0.0, min(score / 100.0, 1.0)),
        4,
    )


def association_confidence(distance_m: Any) -> Optional[float]:
    """
    Distance-derived proximity indicator inside the 375 m radius.
    It is intentionally described as association confidence,
    not as a trained probability.
    """
    distance = clean_float(distance_m)

    if distance is None:
        return None

    value = 1.0 - (distance / INDUSTRY_RADIUS_M)

    return round(
        max(0.0, min(value, 1.0)),
        4,
    )


def parse_coordinate_id(value: str) -> tuple[float, float]:
    lat, lon = str(value).split("_", maxsplit=1)

    return float(lat), float(lon)


def classify_alert(row: pd.Series) -> bool:
    return (
        str(row.get("fusion_status", "")).upper()
        == "ANOMALY"
    )
