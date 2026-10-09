from __future__ import annotations

import hashlib
import os
from dotenv import load_dotenv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
# from api.sms import router as sms_router

# ============================================================================
# PATHS
# ============================================================================
load_dotenv()
PROJECT_ROOT = Path(__file__).resolve().parent.parent

FINAL_DATASET = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "fusion"
    / "fused_thermal_results_final.csv"
)

RAW_FIRMS_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)

BASELINE_DAILY = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
    / "baseline_daily.csv"
)


# ============================================================================
# APPLICATION CONFIGURATION
# ============================================================================

API_TITLE = "TRINETRA Thermal Intelligence API"
API_VERSION = "1.0.0"

# Current industrial proximity threshold used by the fusion pipeline.
INDUSTRY_RADIUS_M = 375.0

# Demo authentication/scope.
# Real authentication is intentionally deferred.
DEMO_SCOPE = {
    "type": "NATIONAL",
    "id": "IN",
    "name": "India",
}

# Application classes exposed to the frontend.
VALID_CLASSIFICATIONS = {
    "industrial_event",
    "industrial_persistent",
    "wildfire",
    "agricultural_burning",
    "uncertain",
    "other_source",
}


# ============================================================================
# FASTAPI
# ============================================================================

app = FastAPI(
    title=API_TITLE,
    version=API_VERSION,
    description=(
        "TRINETRA MVP backend for FIRMS thermal intelligence, "
        "classification, anomaly analysis and industrial context."
    ),
)
# app.include_router(sms_router)
# Frontend will be hosted separately.
# Keep this permissive during MVP integration.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# HELPERS
# ============================================================================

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


# ============================================================================
# DATA REPOSITORY
# ============================================================================

class ThermalRepository:
    """
    File-backed repository for the MVP.

    The repository automatically reloads when:
      - the final fused dataset changes, or
      - the newest FIRMS raw file changes.

    This allows the ETL/ML pipeline to refresh the API data
    without restarting FastAPI.
    """

    def __init__(self) -> None:
        self.final_df = pd.DataFrame()
        self.raw_df = pd.DataFrame()
        self.baseline_df = pd.DataFrame()

        self.final_mtime: Optional[float] = None
        self.raw_path: Optional[Path] = None
        self.raw_mtime: Optional[float] = None
        self.baseline_mtime: Optional[float] = None

        self.loaded_at: Optional[datetime] = None

    # ---------------------------------------------------------------------
    # Raw FIRMS discovery
    # ---------------------------------------------------------------------

    def discover_latest_raw(self) -> Optional[Path]:
        """Select the newest usable NOAA-21 FIRMS CSV."""
        if not RAW_FIRMS_DIR.exists():
            return None

        files = sorted(
            RAW_FIRMS_DIR.glob(
                "viirs_noaa21_nrt_*.csv"
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

        required_columns = {
            "latitude",
            "longitude",
            "frp",
            "bright_ti4",
            "acq_date",
            "acq_time",
        }

        for path in files:
            if path.stat().st_size <= 0:
                continue

            try:
                sample = pd.read_csv(path, nrows=1)
            except Exception:
                continue

            if sample.empty:
                continue

            if not required_columns.issubset(sample.columns):
                continue

            return path

        return None

    # ---------------------------------------------------------------------
    # Change detection
    # ---------------------------------------------------------------------

    def needs_reload(self) -> bool:

        if not FINAL_DATASET.exists():
            return True

        current_final_mtime = FINAL_DATASET.stat().st_mtime

        latest_raw = self.discover_latest_raw()

        current_raw_mtime = (
            latest_raw.stat().st_mtime
            if latest_raw is not None
            else None
        )

        current_baseline_mtime = (
            BASELINE_DAILY.stat().st_mtime
            if BASELINE_DAILY.exists()
            else None
        )

        if self.final_df.empty:
            return True

        if current_final_mtime != self.final_mtime:
            return True

        if latest_raw != self.raw_path:
            return True

        if current_raw_mtime != self.raw_mtime:
            return True

        if current_baseline_mtime != self.baseline_mtime:
            return True

        return False

    # ---------------------------------------------------------------------
    # Loading
    # ---------------------------------------------------------------------

    def ensure_loaded(self) -> None:

        if self.needs_reload():
            self.reload()

    def reload(self) -> None:

        if not FINAL_DATASET.exists():
            raise FileNotFoundError(
                f"Final dataset not found: {FINAL_DATASET}"
            )

        final_df = pd.read_csv(
            FINAL_DATASET
        )

        required_columns = {
            "coordinate_id",
            "latitude",
            "longitude",
            "fusion_status",
            "fusion_score",
            "fusion_severity",
            "industry_match",
            "nearest_industry_distance_m",
            "nearest_facility_name",
            "anomaly_evidence",
            "new_location",
            "fusion_evidence_score",
            "fusion_priority",
            "landcover_class_code",
            "landcover_class_name",
            "landcover_status",
            "historical_active_days",
            "historical_fire_count",
            "baseline_days",
            "persistence_ratio",
            "persistent_source",
            "final_classification",
            "classification_reason",
            "mean_vote_confidence",
            "mean_ensemble_probability",
            "classification_observation_count",
            "classification_majority_class",
            "vegetation_fraction",
            "land_source_fraction",
        }

        missing = sorted(
            required_columns - set(final_df.columns)
        )

        if missing:
            raise ValueError(
                "Final dataset missing columns: "
                + ", ".join(missing)
            )

        self.final_df = final_df.copy()

        # Normalize numeric columns.
        numeric_columns = [
            "latitude",
            "longitude",
            "fusion_score",
            "nearest_industry_distance_m",
            "fusion_evidence_score",
            "landcover_class_code",
            "historical_active_days",
            "historical_fire_count",
            "baseline_days",
            "persistence_ratio",
            "mean_vote_confidence",
            "mean_ensemble_probability",
            "classification_observation_count",
            "classification_majority_class",
            "vegetation_fraction",
            "land_source_fraction",
        ]

        for column in numeric_columns:
            self.final_df[column] = pd.to_numeric(
                self.final_df[column],
                errors="coerce",
            )

        # Keep only supported six-class application labels.
        self.final_df["final_classification"] = (
            self.final_df["final_classification"]
            .fillna("uncertain")
            .astype(str)
            .str.strip()
            .str.lower()
        )

        invalid_classes = (
            ~self.final_df["final_classification"]
            .isin(VALID_CLASSIFICATIONS)
        )

        self.final_df.loc[
            invalid_classes,
            "final_classification"
        ] = "uncertain"

        # India scope:
        # OUTSIDE_INDIA is explicitly excluded from the India API.
        self.final_df = self.final_df[
            self.final_df["landcover_status"]
            .fillna("")
            .astype(str)
            .str.upper()
            != "OUTSIDE_INDIA"
        ].copy()

        self.final_df.reset_index(
            drop=True,
            inplace=True,
        )

        # Load latest FIRMS raw data.
        self.raw_path = self.discover_latest_raw()

        if self.raw_path is not None:
            self.raw_df = self.load_raw_firms(
                self.raw_path
            )
        else:
            self.raw_df = pd.DataFrame()

        # Load baseline daily dataset.
        if BASELINE_DAILY.exists():
            self.baseline_df = pd.read_csv(
                BASELINE_DAILY
            )

        else:
            self.baseline_df = pd.DataFrame()

        self.final_mtime = (
            FINAL_DATASET.stat().st_mtime
        )

        self.raw_mtime = (
            self.raw_path.stat().st_mtime
            if self.raw_path is not None
            else None
        )

        self.baseline_mtime = (
            BASELINE_DAILY.stat().st_mtime
            if BASELINE_DAILY.exists()
            else None
        )

        self.loaded_at = datetime.now(
            timezone.utc
        )

    # ---------------------------------------------------------------------
    # FIRMS raw parsing
    # ---------------------------------------------------------------------

    @staticmethod
    def load_raw_firms(
        path: Path,
    ) -> pd.DataFrame:

        raw = pd.read_csv(path)

        required = {
            "latitude",
            "longitude",
            "frp",
            "bright_ti4",
            "acq_date",
            "acq_time",
        }

        missing = sorted(
            required - set(raw.columns)
        )

        if missing:
            return pd.DataFrame()

        raw["latitude"] = pd.to_numeric(
            raw["latitude"],
            errors="coerce",
        )

        raw["longitude"] = pd.to_numeric(
            raw["longitude"],
            errors="coerce",
        )

        raw["frp"] = pd.to_numeric(
            raw["frp"],
            errors="coerce",
        )

        raw["bright_ti4"] = pd.to_numeric(
            raw["bright_ti4"],
            errors="coerce",
        )

        latitude_id = raw["latitude"].round(3).map(
            lambda value:
            f"{value:.3f}"
            if pd.notna(value)
            else None
        )

        longitude_id = raw["longitude"].round(3).map(
            lambda value:
            f"{value:.3f}"
            if pd.notna(value)
            else None
        )

        raw["coordinate_id"] = (
            latitude_id.astype("string")
            + "_"
            + longitude_id.astype("string")
        )

        date_text = (
            raw["acq_date"]
            .astype(str)
            .str.strip()
        )

        time_text = (
            raw["acq_time"]
            .astype(str)
            .str.replace(
                r"\.0$",
                "",
                regex=True,
            )
            .str.zfill(4)
        )

        raw["observed_at"] = pd.to_datetime(
            date_text + " " + time_text,
            format="%Y-%m-%d %H%M",
            errors="coerce",
            utc=True,
        )

        raw = raw.dropna(
            subset=[
                "coordinate_id",
                "observed_at",
            ]
        )

        if raw.empty:
            return pd.DataFrame()

        aggregate_map: dict[str, tuple[str, str]] = {
            "detection_count": (
                "coordinate_id",
                "count",
            ),
            "max_frp_mw": (
                "frp",
                "max",
            ),
            "mean_frp_mw": (
                "frp",
                "mean",
            ),
            "max_bright_ti4_k": (
                "bright_ti4",
                "max",
            ),
            "mean_bright_ti4_k": (
                "bright_ti4",
                "mean",
            ),
            "observed_at": (
                "observed_at",
                "max",
            ),
        }

        grouped = (
            raw
            .groupby("coordinate_id", as_index=False)
            .agg(
                detection_count=(
                    "coordinate_id",
                    "count",
                ),
                max_frp_mw=(
                    "frp",
                    "max",
                ),
                mean_frp_mw=(
                    "frp",
                    "mean",
                ),
                max_bright_ti4_k=(
                    "bright_ti4",
                    "max",
                ),
                mean_bright_ti4_k=(
                    "bright_ti4",
                    "mean",
                ),
                observed_at=(
                    "observed_at",
                    "max",
                ),
            )
        )

        del aggregate_map

        return grouped

    # ---------------------------------------------------------------------
    # Current observation context
    # ---------------------------------------------------------------------

    def enriched_data(self) -> pd.DataFrame:

        self.ensure_loaded()

        df = self.final_df.copy()

        if not self.raw_df.empty:
            df = df.merge(
                self.raw_df,
                on="coordinate_id",
                how="left",
            )

        return df

    # ---------------------------------------------------------------------
    # Event lookup
    # ---------------------------------------------------------------------

    def get_event(
        self,
        event_id: str,
    ) -> Optional[pd.Series]:

        df = self.enriched_data()

        for _, row in df.iterrows():

            expected = event_id_for_coordinate(
                str(row["coordinate_id"])
            )

            if expected == event_id:
                return row

        return None


repository = ThermalRepository()


# ============================================================================
# API SERIALIZATION
# ============================================================================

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


# ============================================================================
# HEALTH
# ============================================================================

@app.get(
    "/api/health",
)
def health() -> dict[str, Any]:

    try:
        repository.ensure_loaded()

        return {
            "status": "ok",
            "service": API_TITLE,
            "version": API_VERSION,
            "scope": scope_payload(),
            "dataset": {
                "coordinates": int(
                    len(repository.final_df)
                ),
                "raw_firms_file": (
                    repository.raw_path.name
                    if repository.raw_path is not None
                    else None
                ),
            },
            "loaded_at": iso_utc(
                repository.loaded_at
            ),
        }

    except Exception as exc:
        return {
            "status": "error",
            "service": API_TITLE,
            "error": str(exc),
        }


# ============================================================================
# 1. LIVE MAP
# ============================================================================

@app.get(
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


# ============================================================================
# 2. DASHBOARD
# ============================================================================

@app.get(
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


# ============================================================================
# 3. ALERTS
# ============================================================================

@app.get(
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


# ============================================================================
# 4. EVENT ANALYSIS
# ============================================================================

@app.get(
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


# ============================================================================
# STARTUP
# ============================================================================

@app.on_event("startup")
def startup() -> None:
    repository.ensure_loaded()


