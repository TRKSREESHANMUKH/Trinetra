"""
ML Quality Validation - FIRMS Coordinate Anomaly Model

Validates:
- preprocessing outputs
- 30-day baseline structure
- coordinate coverage
- model artifact integrity
- model metadata consistency
- inference output integrity
- temporal separation between baseline and current data
- absence of industry-derived fields from ML artifacts

This script is validation-only. It does not modify production artifacts.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

PROCESSED_DIR = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
)

ARTIFACT_DIR = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)


BASELINE_DAILY = PROCESSED_DIR / "baseline_daily.csv"
CURRENT_24H = PROCESSED_DIR / "current_24h.csv"
PREPROCESS_METADATA = PROCESSED_DIR / "preprocess_metadata.csv"

MODEL_BASELINE = ARTIFACT_DIR / "coordinate_baseline.csv"
MODEL_METADATA = ARTIFACT_DIR / "model_metadata.csv"

ANOMALY_RESULTS = OUTPUT_DIR / "anomaly_results.csv"


# =====================================================================
# CONFIGURATION
# =====================================================================

FEATURES = [
    "fire_count",
    "avg_frp",
    "max_frp",
    "avg_bright_ti4",
    "max_bright_ti4",
]

MODEL_COLUMNS = {
    "coordinate_id",
    "latitude_3",
    "longitude_3",
    "baseline_days",
}

INDUSTRY_TERMS = {
    "facility",
    "industry",
    "plant",
    "sector",
    "facility_id",
    "facility_name",
    "facility_type",
    "industry_type",
}


# =====================================================================
# VALIDATION HELPERS
# =====================================================================

def require_file(path: Path) -> None:

    if not path.exists():

        raise RuntimeError(
            f"Required file does not exist:\n{path}"
        )


def require_columns(
    frame: pd.DataFrame,
    required: set[str],
    name: str,
) -> None:

    missing = required - set(frame.columns)

    if missing:

        raise RuntimeError(
            f"{name} missing columns: {sorted(missing)}"
        )


def assert_no_nulls(
    frame: pd.DataFrame,
    columns: list[str],
    name: str,
) -> None:

    for column in columns:

        if frame[column].isna().any():

            raise RuntimeError(
                f"{name}: null values found in '{column}'."
            )


def check_industry_columns(
    columns,
    name: str,
) -> None:

    normalized = {
        str(column).lower()
        for column in columns
    }

    found = sorted(
        column
        for column in normalized
        if any(
            term in column
            for term in INDUSTRY_TERMS
        )
    )

    if found:

        raise RuntimeError(
            f"{name} contains industry-derived columns: {found}"
        )


def check_numeric_finite(
    frame: pd.DataFrame,
    columns: list[str],
    name: str,
) -> None:

    for column in columns:

        values = pd.to_numeric(
            frame[column],
            errors="coerce",
        )

        if values.isna().any():

            raise RuntimeError(
                f"{name}: non-numeric values in '{column}'."
            )

        if not np.isfinite(
            values.to_numpy(
                dtype=float
            )
        ).all():

            raise RuntimeError(
                f"{name}: non-finite values in '{column}'."
            )


# =====================================================================
# PREPROCESSING VALIDATION
# =====================================================================

def validate_preprocessing() -> dict:

    print("\n" + "=" * 72)
    print("1. PREPROCESSING VALIDATION")
    print("=" * 72)

    baseline = pd.read_csv(
        BASELINE_DAILY
    )

    current = pd.read_csv(
        CURRENT_24H
    )

    metadata = pd.read_csv(
        PREPROCESS_METADATA
    )

    require_columns(
        baseline,
        {
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "date",
            *FEATURES,
        },
        "baseline_daily",
    )

    require_columns(
        current,
        {
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "window_start",
            "window_end",
            *FEATURES,
        },
        "current_24h",
    )

    require_columns(
        metadata,
        {
            "latest_timestamp",
            "baseline_start",
            "baseline_end",
            "baseline_days",
            "current_start",
            "current_end",
            "current_hours",
            "baseline_coordinates",
            "current_coordinates",
        },
        "preprocess_metadata",
    )

    check_industry_columns(
        baseline.columns,
        "baseline_daily",
    )

    check_industry_columns(
        current.columns,
        "current_24h",
    )

    # ---------------------------------------------------------------
    # Baseline coverage
    # ---------------------------------------------------------------

    baseline["date"] = pd.to_datetime(
        baseline["date"],
        errors="coerce",
    )

    if baseline["date"].isna().any():
        raise RuntimeError(
            "baseline_daily contains invalid dates."
        )

    baseline_days = (
        baseline["date"]
        .nunique()
    )

    coordinates = (
        baseline["coordinate_id"]
        .nunique()
    )

    expected_rows = (
        coordinates * baseline_days
    )

    if baseline_days != 30:

        raise RuntimeError(
            f"Expected 30 baseline days, got {baseline_days}."
        )

    if len(baseline) != expected_rows:

        raise RuntimeError(
            "Baseline grid incomplete. "
            f"Expected {expected_rows:,}, "
            f"got {len(baseline):,}."
        )

    duplicate_baseline = (
        baseline[
            [
                "coordinate_id",
                "date",
            ]
        ]
        .duplicated()
        .sum()
    )

    if duplicate_baseline:

        raise RuntimeError(
            f"Baseline has {duplicate_baseline} duplicate "
            "coordinate/day rows."
        )

    # ---------------------------------------------------------------
    # Current coverage
    # ---------------------------------------------------------------

    current_duplicate_count = (
        current["coordinate_id"]
        .duplicated()
        .sum()
    )

    if current_duplicate_count:

        raise RuntimeError(
            f"Current data has {current_duplicate_count} "
            "duplicate coordinates."
        )

    assert_no_nulls(
        current,
        [
            "coordinate_id",
            "latitude_3",
            "longitude_3",
        ],
        "current_24h",
    )

    # ---------------------------------------------------------------
    # Numeric validation
    # ---------------------------------------------------------------

    check_numeric_finite(
        baseline,
        FEATURES,
        "baseline_daily",
    )

    check_numeric_finite(
        current,
        FEATURES,
        "current_24h",
    )

    # ---------------------------------------------------------------
    # Temporal separation
    # ---------------------------------------------------------------

    baseline_start = pd.to_datetime(
        metadata.loc[0, "baseline_start"]
    )

    baseline_end = pd.to_datetime(
        metadata.loc[0, "baseline_end"]
    )

    current_start = pd.to_datetime(
        metadata.loc[0, "current_start"]
    )

    current_end = pd.to_datetime(
        metadata.loc[0, "current_end"]
    )

    if baseline_end >= current_start.normalize():

        raise RuntimeError(
            "Temporal leakage risk: baseline overlaps "
            "the current inference period."
        )

    if (
        current_end - current_start
    ).total_seconds() > 24 * 3600:

        raise RuntimeError(
            "Current inference window exceeds 24 hours."
        )

    if (
        current_end - current_start
    ).total_seconds() <= 0:

        raise RuntimeError(
            "Current inference window is invalid."
        )

    print(
        f"Baseline days        : {baseline_days}"
    )

    print(
        f"Baseline coordinates : {coordinates:,}"
    )

    print(
        f"Baseline rows        : {len(baseline):,}"
    )

    print(
        f"Current coordinates  : "
        f"{current['coordinate_id'].nunique():,}"
    )

    print(
        f"Temporal separation  : PASS"
    )

    return {
        "baseline_days": baseline_days,
        "baseline_coordinates": coordinates,
        "baseline_rows": len(baseline),
        "current_coordinates": current["coordinate_id"].nunique(),
        "baseline_start": baseline_start,
        "baseline_end": baseline_end,
        "current_start": current_start,
        "current_end": current_end,
    }


# =====================================================================
# MODEL ARTIFACT VALIDATION
# =====================================================================

def validate_model_artifact() -> dict:

    print("\n" + "=" * 72)
    print("2. MODEL ARTIFACT VALIDATION")
    print("=" * 72)

    model = pd.read_csv(
        MODEL_BASELINE
    )

    metadata = pd.read_csv(
        MODEL_METADATA
    )

    require_columns(
        model,
        MODEL_COLUMNS,
        "coordinate_baseline",
    )

    for feature in FEATURES:

        require_columns(
            model,
            {
                f"{feature}_median",
                f"{feature}_mad",
                f"{feature}_robust_scale",
                f"{feature}_nonzero_days",
            },
            f"coordinate_baseline/{feature}",
        )

    check_industry_columns(
        model.columns,
        "coordinate_baseline",
    )

    check_industry_columns(
        metadata.columns,
        "model_metadata",
    )

    if model.empty:

        raise RuntimeError(
            "Coordinate baseline artifact is empty."
        )

    if not (
        model["baseline_days"] == 30
    ).all():

        raise RuntimeError(
            "Model artifact contains coordinates "
            "without 30 baseline days."
        )

    if (
        model["coordinate_id"]
        .duplicated()
        .any()
    ):

        raise RuntimeError(
            "Model artifact contains duplicate coordinates."
        )

    numeric_columns = [
        "baseline_days",
    ]

    for feature in FEATURES:

        numeric_columns.extend(
            [
                f"{feature}_median",
                f"{feature}_mad",
                f"{feature}_robust_scale",
                f"{feature}_nonzero_days",
            ]
        )

    check_numeric_finite(
        model,
        numeric_columns,
        "coordinate_baseline",
    )

    for feature in FEATURES:

        mad_values = model[
            f"{feature}_mad"
        ]

        scale_values = model[
            f"{feature}_robust_scale"
        ]

        if (mad_values < 0).any():

            raise RuntimeError(
                f"Negative MAD detected for {feature}."
            )

        if (scale_values < 0).any():

            raise RuntimeError(
                f"Negative robust scale detected for {feature}."
            )

    print(
        f"Model coordinates : "
        f"{model['coordinate_id'].nunique():,}"
    )

    print(
        "MAD validation     : PASS"
    )

    print(
        "Artifact structure : PASS"
    )

    return {
        "model_coordinates": model[
            "coordinate_id"
        ].nunique(),
        "model_rows": len(model),
    }


# =====================================================================
# MODEL / TRAINING CONSISTENCY
# =====================================================================

def validate_consistency(
    preprocessing: dict,
    model_info: dict,
) -> None:

    print("\n" + "=" * 72)
    print("3. TRAINING CONSISTENCY")
    print("=" * 72)

    if (
        preprocessing["baseline_coordinates"]
        != model_info["model_coordinates"]
    ):

        raise RuntimeError(
            "Model coordinate count does not match "
            "current training baseline."
        )

    print(
        "Training coordinate count : PASS"
    )

    print(
        "Model baseline period     : "
        f"{preprocessing['baseline_start'].date()} "
        "-> "
        f"{preprocessing['baseline_end'].date()}"
    )


# =====================================================================
# INFERENCE OUTPUT VALIDATION
# =====================================================================

def validate_inference() -> None:

    print("\n" + "=" * 72)
    print("4. INFERENCE OUTPUT VALIDATION")
    print("=" * 72)

    results = pd.read_csv(
        ANOMALY_RESULTS
    )

    require_columns(
        results,
        {
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "status",
            "severity",
            "anomaly_score",
            "baseline_available",
            "baseline_days",
        },
        "anomaly_results",
    )

    check_industry_columns(
        results.columns,
        "anomaly_results",
    )

    if results.empty:

        raise RuntimeError(
            "Inference output is empty."
        )

    if results[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Inference output contains duplicate coordinates."
        )

    check_numeric_finite(
        results,
        [
            "anomaly_score",
            "baseline_days",
        ],
        "anomaly_results",
    )

    if (
        results["anomaly_score"] < 0
    ).any():

        raise RuntimeError(
            "Negative anomaly score detected."
        )

    valid_statuses = {
        "ANOMALY",
        "NORMAL",
        "NEW_LOCATION",
    }

    invalid_statuses = (
        set(results["status"])
        - valid_statuses
    )

    if invalid_statuses:

        raise RuntimeError(
            f"Invalid statuses: {sorted(invalid_statuses)}"
        )

    valid_severities = {
        "HIGH",
        "MEDIUM",
        "LOW",
        "NONE",
        "NEW",
    }

    invalid_severities = (
        set(results["severity"])
        - valid_severities
    )

    if invalid_severities:

        raise RuntimeError(
            f"Invalid severities: "
            f"{sorted(invalid_severities)}"
        )

    anomaly_mask = (
        results["status"]
        == "ANOMALY"
    )

    normal_mask = (
        results["status"]
        == "NORMAL"
    )

    if (
        results.loc[
            anomaly_mask,
            "anomaly_score",
        ] < 3.0
    ).any():

        raise RuntimeError(
            "Anomaly result below threshold 3.0."
        )

    if (
        results.loc[
            normal_mask,
            "anomaly_score",
        ] >= 3.0
    ).any():

        raise RuntimeError(
            "NORMAL result meets anomaly threshold."
        )

    print(
        f"Inference rows : {len(results):,}"
    )

    print(
        "Status validation : PASS"
    )

    print(
        "Threshold logic   : PASS"
    )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print("FIRMS ANOMALY MODEL QUALITY VALIDATION")
    print("=" * 72)

    preprocessing = (
        validate_preprocessing()
    )

    model_info = (
        validate_model_artifact()
    )

    validate_consistency(
        preprocessing,
        model_info,
    )

    validate_inference()

    print("\n" + "=" * 72)
    print("MODEL QUALITY VALIDATION COMPLETE")
    print("=" * 72)

    print(
        "Overall status : PASS"
    )

    return 0


if __name__ == "__main__":

    try:
        raise SystemExit(
            main()
        )

    except Exception as exc:

        print(
            f"\nQUALITY VALIDATION FAILED: {exc}"
        )

        raise