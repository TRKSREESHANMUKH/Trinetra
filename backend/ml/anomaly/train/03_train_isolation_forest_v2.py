"""
Isolation Forest v2 for coordinate-relative FIRMS anomaly detection.

Goal
----
Learn what NORMAL daily behavior looks like after expressing each
coordinate-day relative to that coordinate's own historical behavior.

This is intentionally different from v1.

v1:
    pooled absolute + coordinate-relative features

v2:
    coordinate-relative temporal behavior using leave-one-day-out
    median/MAD statistics.

No industry information is used.

Training input
--------------
data/processed/firms/anomaly/baseline_daily.csv

Model artifact
--------------
ml/anomaly/artifacts/isolation_forest_v2.joblib

Metadata
--------
ml/anomaly/artifacts/isolation_forest_v2_metadata.csv
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

BASELINE_DAILY_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
    / "baseline_daily.csv"
)

ARTIFACT_DIR = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
)

MODEL_FILE = (
    ARTIFACT_DIR
    / "isolation_forest_v2.joblib"
)

METADATA_FILE = (
    ARTIFACT_DIR
    / "isolation_forest_v2_metadata.csv"
)


# =====================================================================
# CONFIGURATION
# =====================================================================

MODEL_CONFIG_VERSION = (
    "isolation_forest_coordinate_relative_v2"
)

MODEL_TYPE = "IsolationForest"

RANDOM_STATE = 42

N_ESTIMATORS = 300

CONTAMINATION = "auto"

MAX_SAMPLES = "auto"

N_JOBS = -1

MAD_SCALE_FACTOR = 1.4826

MIN_BASELINE_DAYS = 30


RAW_FEATURES = [
    "fire_count",
    "avg_frp",
    "max_frp",
    "avg_bright_ti4",
    "max_bright_ti4",
]


MODEL_FEATURES = [
    # current value
    "log_fire_count",
    "log_avg_frp",
    "log_max_frp",
    "log_avg_bright_ti4",
    "log_max_bright_ti4",

    # leave-one-out robust deviation
    "robust_fire_count",
    "robust_avg_frp",
    "robust_max_frp",
    "robust_avg_bright_ti4",
    "robust_max_bright_ti4",

    # temporal behavior
    "active_day_ratio",
    "days_since_previous_fire",
]


# =====================================================================
# VALIDATION
# =====================================================================

def validate_columns(
    df: pd.DataFrame,
    required: set[str],
    name: str,
) -> None:

    missing = (
        required
        - set(df.columns)
    )

    if missing:
        raise RuntimeError(
            f"{name} is missing required columns: "
            f"{sorted(missing)}"
        )


def validate_finite(
    values: np.ndarray,
    name: str,
) -> None:

    if not np.isfinite(values).all():
        raise RuntimeError(
            f"Non-finite values detected in {name}."
        )


# =====================================================================
# ROBUST STATISTICS
# =====================================================================

def leave_one_out_median_mad(
    values: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:

    values = np.asarray(
        values,
        dtype=float,
    )

    n = len(values)

    medians = np.zeros(
        n,
        dtype=float,
    )

    mads = np.zeros(
        n,
        dtype=float,
    )

    for i in range(n):

        remaining = np.delete(
            values,
            i,
        )

        if len(remaining) == 0:

            medians[i] = 0.0
            mads[i] = 0.0
            continue

        median = np.median(
            remaining
        )

        mad_value = np.median(
            np.abs(
                remaining
                - median
            )
        )

        medians[i] = float(
            median
        )

        mads[i] = float(
            mad_value
        )

    return (
        medians,
        mads,
    )


def robust_deviation(
    current: np.ndarray,
    median: np.ndarray,
    mad: np.ndarray,
) -> np.ndarray:

    result = np.zeros(
        len(current),
        dtype=float,
    )

    valid = (
        np.isfinite(current)
        & np.isfinite(median)
        & np.isfinite(mad)
    )

    positive_mad = (
        valid
        & (mad > 0)
    )

    result[positive_mad] = (
        (
            current[positive_mad]
            - median[positive_mad]
        )
        / (
            MAD_SCALE_FACTOR
            * mad[positive_mad]
        )
    )

    zero_mad = (
        valid
        & (mad <= 0)
    )

    if np.any(zero_mad):

        denominator = np.maximum(
            np.abs(
                median[zero_mad]
            ),
            1.0,
        )

        increase = (
            current[zero_mad]
            - median[zero_mad]
        ) / denominator

        result[zero_mad] = np.maximum(
            increase,
            0.0,
        )

    result[
        ~np.isfinite(result)
    ] = 0.0

    return np.clip(
        result,
        -20.0,
        20.0,
    )


# =====================================================================
# FEATURE ENGINEERING
# =====================================================================

def build_training_features(
    daily: pd.DataFrame,
) -> pd.DataFrame:

    frame = daily.copy()

    frame["date"] = pd.to_datetime(
        frame["date"],
        errors="coerce",
    )

    frame = frame.dropna(
        subset=["date"]
    )

    frame = frame.sort_values(
        [
            "coordinate_id",
            "date",
        ]
    ).reset_index(
        drop=True
    )

    # ---------------------------------------------------------------
    # Explicit coordinate/day completeness check
    # ---------------------------------------------------------------

    coordinate_day_counts = (
        frame.groupby(
            "coordinate_id"
        )["date"]
        .nunique()
    )

    qualified_coordinates = (
        coordinate_day_counts[
            coordinate_day_counts
            >= MIN_BASELINE_DAYS
        ]
        .index
    )

    frame = frame[
        frame["coordinate_id"].isin(
            qualified_coordinates
        )
    ].copy()

    if frame.empty:

        raise RuntimeError(
            "No coordinates have enough historical days "
            "for v2 training."
        )

    # ---------------------------------------------------------------
    # Feature containers
    # ---------------------------------------------------------------

    output_parts = []

    for coordinate_id, group in frame.groupby(
        "coordinate_id",
        sort=False,
    ):

        group = group.sort_values(
            "date"
        ).copy()

        for feature in RAW_FEATURES:

            group[feature] = pd.to_numeric(
                group[feature],
                errors="coerce",
            ).fillna(0.0)

        n = len(group)

        # -----------------------------------------------------------
        # Leave-one-out robust baselines
        # -----------------------------------------------------------

        for feature in RAW_FEATURES:

            values = group[
                feature
            ].to_numpy(
                dtype=float
            )

            medians, mads = (
                leave_one_out_median_mad(
                    values
                )
            )

            group[
                f"_median_{feature}"
            ] = medians

            group[
                f"_mad_{feature}"
            ] = mads

            group[
                f"robust_{feature}"
            ] = robust_deviation(
                values,
                medians,
                mads,
            )

            group[
                f"log_{feature}"
            ] = np.log1p(
                np.maximum(
                    values,
                    0.0,
                )
            )

        # -----------------------------------------------------------
        # Active-day ratio
        # -----------------------------------------------------------

        fire_values = (
            group[
                "fire_count"
            ]
            .to_numpy(
                dtype=float
            )
        )

        active = (
            fire_values > 0
        ).astype(float)

        # Leave-one-out active-day ratio.
        denominator = max(
            n - 1,
            1,
        )

        group[
            "active_day_ratio"
        ] = (
            active.cumsum()
            - active
        ) / denominator

        # -----------------------------------------------------------
        # Days since previous fire
        # -----------------------------------------------------------

        previous_fire_date = None

        days_since = []

        dates = list(
            group["date"]
        )

        for i in range(n):

            if previous_fire_date is None:

                days_since.append(
                    float(
                        MIN_BASELINE_DAYS
                    )
                )

            else:

                delta = (
                    dates[i]
                    - previous_fire_date
                ).days

                days_since.append(
                    float(
                        max(
                            delta,
                            0,
                        )
                    )
                )

            if fire_values[i] > 0:

                previous_fire_date = (
                    dates[i]
                )

        group[
            "days_since_previous_fire"
        ] = days_since

        output_parts.append(
            group
        )

    result = pd.concat(
        output_parts,
        ignore_index=True,
    )

    result = result[
        [
            "coordinate_id",
            "date",
            *MODEL_FEATURES,
        ]
    ].copy()

    result = result.replace(
        [
            np.inf,
            -np.inf,
        ],
        np.nan,
    ).fillna(0.0)

    validate_finite(
        result[
            MODEL_FEATURES
        ].to_numpy(
            dtype=float
        ),
        "v2 training features",
    )

    return result


# =====================================================================
# CONFIGURATION FINGERPRINT
# =====================================================================

def build_configuration() -> dict:

    return {
        "model_config_version":
            MODEL_CONFIG_VERSION,
        "model_type":
            MODEL_TYPE,
        "random_state":
            RANDOM_STATE,
        "n_estimators":
            N_ESTIMATORS,
        "contamination":
            CONTAMINATION,
        "max_samples":
            MAX_SAMPLES,
        "n_jobs":
            N_JOBS,
        "mad_scale_factor":
            MAD_SCALE_FACTOR,
        "minimum_baseline_days":
            MIN_BASELINE_DAYS,
        "raw_features":
            RAW_FEATURES,
        "model_features":
            MODEL_FEATURES,
    }


def configuration_fingerprint(
    configuration: dict,
) -> str:

    canonical = json.dumps(
        configuration,
        sort_keys=True,
        separators=(
            ",",
            ":",
        ),
    )

    return hashlib.sha256(
        canonical.encode(
            "utf-8"
        )
    ).hexdigest()


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "ISOLATION FOREST V2 "
        "COORDINATE-RELATIVE MODEL TRAINING"
    )
    print("=" * 72)

    print(
        f"Model version : "
        f"{MODEL_CONFIG_VERSION}"
    )

    print(
        f"Estimators    : "
        f"{N_ESTIMATORS}"
    )

    print(
        f"Features      : "
        f"{len(MODEL_FEATURES)}"
    )

    if not BASELINE_DAILY_FILE.exists():

        raise RuntimeError(
            "Baseline daily file not found:\n"
            f"{BASELINE_DAILY_FILE}"
        )

    # ---------------------------------------------------------------
    # Load data
    # ---------------------------------------------------------------

    print(
        "\nLoading baseline daily data..."
    )

    daily = pd.read_csv(
        BASELINE_DAILY_FILE
    )

    print(
        f"Input rows : "
        f"{len(daily):,}"
    )

    validate_columns(
        daily,
        {
            "coordinate_id",
            "date",
            *RAW_FEATURES,
        },
        "baseline_daily.csv",
    )

    coordinate_count = (
        daily[
            "coordinate_id"
        ].nunique()
    )

    print(
        f"Coordinates : "
        f"{coordinate_count:,}"
    )

    # ---------------------------------------------------------------
    # Build training features
    # ---------------------------------------------------------------

    print(
        "\nBuilding coordinate-relative "
        "leave-one-out features..."
    )

    training = build_training_features(
        daily
    )

    X = training[
        MODEL_FEATURES
    ].to_numpy(
        dtype=float
    )

    print(
        f"Training rows : "
        f"{len(X):,}"
    )

    print(
        f"Training coordinates : "
        f"{training['coordinate_id'].nunique():,}"
    )

    # ---------------------------------------------------------------
    # Feature diagnostics
    # ---------------------------------------------------------------

    print(
        "\nFeature statistics:"
    )

    for feature in MODEL_FEATURES:

        values = training[
            feature
        ].to_numpy(
            dtype=float
        )

        print(
            f"  {feature:<28} "
            f"median={np.median(values):.4f} "
            f"p95={np.quantile(values, 0.95):.4f} "
            f"max={np.max(values):.4f}"
        )

    # ---------------------------------------------------------------
    # Train
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "TRAINING ISOLATION FOREST V2"
    )

    print(
        "=" * 72
    )

    model = IsolationForest(
        n_estimators=N_ESTIMATORS,
        contamination=CONTAMINATION,
        max_samples=MAX_SAMPLES,
        random_state=RANDOM_STATE,
        n_jobs=N_JOBS,
    )

    model.fit(
        X
    )

    # ---------------------------------------------------------------
    # Training diagnostics
    # ---------------------------------------------------------------

    predictions = model.predict(
        X
    )

    decision_scores = (
        model.decision_function(
            X
        )
    )

    anomaly_scores = (
        -decision_scores
    )

    validate_finite(
        decision_scores,
        "training decision scores",
    )

    validate_finite(
        anomaly_scores,
        "training anomaly scores",
    )

    predicted_outliers = int(
        np.sum(
            predictions == -1
        )
    )

    predicted_inliers = int(
        np.sum(
            predictions == 1
        )
    )

    # ---------------------------------------------------------------
    # Save model
    # ---------------------------------------------------------------

    ARTIFACT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    joblib.dump(
        model,
        MODEL_FILE,
    )

    # ---------------------------------------------------------------
    # Metadata
    # ---------------------------------------------------------------

    configuration = (
        build_configuration()
    )

    fingerprint = (
        configuration_fingerprint(
            configuration
        )
    )

    metadata = pd.DataFrame(
        [
            {
                "model_config_version":
                    MODEL_CONFIG_VERSION,
                "model_type":
                    MODEL_TYPE,
                "configuration_fingerprint":
                    fingerprint,
                "training_rows":
                    len(X),
                "training_coordinates":
                    training[
                        "coordinate_id"
                    ].nunique(),
                "training_start":
                    training[
                        "date"
                    ].min().date().isoformat(),
                "training_end":
                    training[
                        "date"
                    ].max().date().isoformat(),
                "n_estimators":
                    N_ESTIMATORS,
                "contamination":
                    str(
                        CONTAMINATION
                    ),
                "max_samples":
                    str(
                        MAX_SAMPLES
                    ),
                "random_state":
                    RANDOM_STATE,
                "feature_count":
                    len(MODEL_FEATURES),
                "features_json":
                    json.dumps(
                        MODEL_FEATURES
                    ),
                "raw_features_json":
                    json.dumps(
                        RAW_FEATURES
                    ),
                "mad_scale_factor":
                    MAD_SCALE_FACTOR,
                "minimum_baseline_days":
                    MIN_BASELINE_DAYS,
                "predicted_training_outliers":
                    predicted_outliers,
                "predicted_training_inliers":
                    predicted_inliers,
                "training_outlier_rate":
                    (
                        predicted_outliers
                        / len(X)
                    ),
                "decision_score_mean":
                    float(
                        np.mean(
                            decision_scores
                        )
                    ),
                "decision_score_median":
                    float(
                        np.median(
                            decision_scores
                        )
                    ),
                "decision_score_min":
                    float(
                        np.min(
                            decision_scores
                        )
                    ),
                "decision_score_max":
                    float(
                        np.max(
                            decision_scores
                        )
                    ),
            }
        ]
    )

    metadata.to_csv(
        METADATA_FILE,
        index=False,
    )

    # ---------------------------------------------------------------
    # Complete
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "ISOLATION FOREST V2 TRAINING COMPLETE"
    )

    print(
        "=" * 72
    )

    print(
        f"Model                    : "
        f"{MODEL_TYPE}"
    )

    print(
        f"Version                  : "
        f"{MODEL_CONFIG_VERSION}"
    )

    print(
        f"Configuration fingerprint: "
        f"{fingerprint}"
    )

    print(
        f"Training rows            : "
        f"{len(X):,}"
    )

    print(
        f"Training coordinates     : "
        f"{training['coordinate_id'].nunique():,}"
    )

    print(
        f"Training outliers        : "
        f"{predicted_outliers:,}"
    )

    print(
        f"Training outlier rate    : "
        f"{predicted_outliers / len(X):.6f}"
    )

    print(
        f"Decision score mean      : "
        f"{np.mean(decision_scores):.6f}"
    )

    print(
        f"Decision score median    : "
        f"{np.median(decision_scores):.6f}"
    )

    print(
        f"Decision score minimum   : "
        f"{np.min(decision_scores):.6f}"
    )

    print(
        f"Decision score maximum   : "
        f"{np.max(decision_scores):.6f}"
    )

    print(
        f"\nModel artifact           : "
        f"{MODEL_FILE}"
    )

    print(
        f"Metadata                 : "
        f"{METADATA_FILE}"
    )

    print(
        "\nIndustry information was NOT used."
    )

    return 0


# =====================================================================
# ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    raise SystemExit(
        main()
    )