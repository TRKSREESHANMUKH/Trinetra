"""
FIRMS Coordinate-Wise Anomaly Inference

Compares the latest 24 hours of FIRMS activity against each
coordinate's own 30-day historical baseline.

Inputs
------
data/processed/firms/anomaly/current_24h.csv
ml/anomaly/artifacts/coordinate_baseline.csv

Outputs
-------
data/output/firms/anomaly/anomaly_results.csv
data/output/firms/anomaly/anomaly_summary.csv

Statuses
--------
ANOMALY
NORMAL
NEW_LOCATION

Severity
--------
HIGH
MEDIUM
LOW
NONE
NEW

Method
------
For each current coordinate and feature:

    robust_z = (current - median) / (1.4826 * MAD)

Only positive deviations are anomalous.

For zero-MAD features, the score is based on the magnitude
of the increase relative to the historical median instead
of assigning every increase the same score.

Industry information is NOT used.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

CURRENT_INPUT = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
    / "current_24h.csv"
)

BASELINE_INPUT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "coordinate_baseline.csv"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

RESULT_OUTPUT = (
    OUTPUT_DIR
    / "anomaly_results.csv"
)

SUMMARY_OUTPUT = (
    OUTPUT_DIR
    / "anomaly_summary.csv"
)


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

FEATURE_WEIGHTS = {
    "fire_count": 0.50,
    "avg_frp": 0.20,
    "max_frp": 0.15,
    "avg_bright_ti4": 0.10,
    "max_bright_ti4": 0.05,
}

ANOMALY_THRESHOLD = 3.0

HIGH_THRESHOLD = 5.0

MEDIUM_THRESHOLD = 3.0

MAX_FEATURE_SCORE = 10.0

ZERO_MAD_BASE = 1.0


# =====================================================================
# VALIDATION
# =====================================================================

def validate_weights() -> None:

    missing = (
        set(FEATURES)
        - set(FEATURE_WEIGHTS)
    )

    if missing:

        raise RuntimeError(
            "Missing feature weights: "
            f"{sorted(missing)}"
        )

    total = sum(
        FEATURE_WEIGHTS.values()
    )

    if not math.isclose(
        total,
        1.0,
        rel_tol=1e-9,
        abs_tol=1e-9,
    ):

        raise RuntimeError(
            "Feature weights must sum to 1.0. "
            f"Got {total}."
        )


def validate_current_input(
    current: pd.DataFrame,
) -> None:

    required = {
        "coordinate_id",
        "latitude_3",
        "longitude_3",
        *FEATURES,
    }

    missing = (
        required
        - set(current.columns)
    )

    if missing:

        raise RuntimeError(
            "Current dataset is missing columns: "
            f"{sorted(missing)}"
        )

    if current.empty:

        raise RuntimeError(
            "Current 24h dataset is empty."
        )

    for feature in FEATURES:

        current[feature] = pd.to_numeric(
            current[feature],
            errors="coerce",
        )

        if current[feature].isna().any():

            raise RuntimeError(
                f"Current feature '{feature}' "
                "contains invalid values."
            )


def validate_baseline_input(
    baseline: pd.DataFrame,
) -> None:

    required = {
        "coordinate_id",
        "latitude_3",
        "longitude_3",
        "baseline_days",
    }

    for feature in FEATURES:

        required.update(
            {
                f"{feature}_median",
                f"{feature}_mad",
                f"{feature}_robust_scale",
            }
        )

    missing = (
        required
        - set(baseline.columns)
    )

    if missing:

        raise RuntimeError(
            "Baseline artifact is missing columns: "
            f"{sorted(missing)}"
        )

    if baseline.empty:

        raise RuntimeError(
            "Baseline artifact is empty."
        )

    for feature in FEATURES:

        for suffix in (
            "_median",
            "_mad",
            "_robust_scale",
        ):

            column = (
                f"{feature}{suffix}"
            )

            baseline[column] = pd.to_numeric(
                baseline[column],
                errors="coerce",
            )

            if baseline[column].isna().any():

                raise RuntimeError(
                    f"Baseline column '{column}' "
                    "contains invalid values."
                )

    if not (
        baseline["baseline_days"]
        == 30
    ).all():

        raise RuntimeError(
            "Baseline artifact contains coordinates "
            "without exactly 30 baseline days."
        )


# =====================================================================
# SCORING
# =====================================================================

def calculate_positive_robust_score(
    current_value: float,
    historical_median: float,
    historical_mad: float,
) -> float:
    """
    Calculate positive-direction anomaly score.

    MAD > 0:
        robust z-score

    MAD == 0:
        bounded relative-increase score
    """

    if not np.isfinite(current_value):

        return 0.0

    if not np.isfinite(historical_median):

        return 0.0

    if not np.isfinite(historical_mad):

        return 0.0

    difference = (
        current_value
        - historical_median
    )

    # No positive change.
    if difference <= 0:

        return 0.0

    # ---------------------------------------------------------------
    # Normal robust z-score case
    # ---------------------------------------------------------------

    if historical_mad > 0:

        scale = (
            1.4826
            * historical_mad
        )

        if scale > 0:

            score = (
                difference
                / scale
            )

            if np.isfinite(score):

                return float(
                    min(
                        score,
                        MAX_FEATURE_SCORE,
                    )
                )

    # ---------------------------------------------------------------
    # Zero-MAD case
    # ---------------------------------------------------------------

    denominator = max(
        abs(historical_median),
        ZERO_MAD_BASE,
    )

    increase_ratio = (
        difference
        / denominator
    )

    if increase_ratio <= 0:

        return 0.0

    score = (
        2.0
        + 1.5
        * np.log1p(
            increase_ratio
        )
    )

    if not np.isfinite(score):

        return MAX_FEATURE_SCORE

    return float(
        min(
            score,
            MAX_FEATURE_SCORE,
        )
    )


def classify_severity(
    status: str,
    anomaly_score: float,
) -> str:

    if status == "NEW_LOCATION":

        return "NEW"

    if status == "NORMAL":

        return "NONE"

    if anomaly_score >= HIGH_THRESHOLD:

        return "HIGH"

    if anomaly_score >= MEDIUM_THRESHOLD:

        return "MEDIUM"

    return "LOW"


# =====================================================================
# INFERENCE
# =====================================================================

def run_inference(
    current: pd.DataFrame,
    baseline: pd.DataFrame,
) -> pd.DataFrame:
    """
    Compare every current coordinate with its own baseline.
    """

    merged = current.merge(
        baseline,
        on="coordinate_id",
        how="left",
        suffixes=(
            "_current_coord",
            "_baseline_coord",
        ),
        validate="one_to_one",
    )

    results = []

    for _, row in merged.iterrows():

        coordinate_id = row[
            "coordinate_id"
        ]

        latitude = row[
            "latitude_3_current_coord"
        ]

        longitude = row[
            "longitude_3_current_coord"
        ]

        baseline_exists = pd.notna(
            row["baseline_days"]
        )

        # -----------------------------------------------------------
        # New location
        # -----------------------------------------------------------

        if not baseline_exists:

            results.append(
                {
                    "coordinate_id": coordinate_id,
                    "latitude_3": latitude,
                    "longitude_3": longitude,
                    "status": "NEW_LOCATION",
                    "severity": "NEW",
                    "anomaly_score": 0.0,
                    "dominant_feature": "",
                    "baseline_available": False,
                    "baseline_days": 0,
                }
            )

            continue

        # -----------------------------------------------------------
        # Feature scores
        # -----------------------------------------------------------

        feature_scores = {}

        output = {
            "coordinate_id": coordinate_id,
            "latitude_3": latitude,
            "longitude_3": longitude,
            "baseline_available": True,
            "baseline_days": int(
                row["baseline_days"]
            ),
        }

        for feature in FEATURES:

            current_value = float(
                row[feature]
            )

            median_value = float(
                row[
                    f"{feature}_median"
                ]
            )

            mad_value = float(
                row[
                    f"{feature}_mad"
                ]
            )

            robust_score = (
                calculate_positive_robust_score(
                    current_value=current_value,
                    historical_median=median_value,
                    historical_mad=mad_value,
                )
            )

            feature_scores[
                feature
            ] = robust_score

            output[
                f"{feature}_current"
            ] = current_value

            output[
                f"{feature}_median"
            ] = median_value

            output[
                f"{feature}_mad"
            ] = mad_value

            output[
                f"{feature}_robust_z"
            ] = round(
                robust_score,
                4,
            )

        # -----------------------------------------------------------
        # Weighted anomaly score
        # -----------------------------------------------------------

        weighted_score = sum(
            FEATURE_WEIGHTS[feature]
            * feature_scores[feature]
            for feature in FEATURES
        )

        if not np.isfinite(
            weighted_score
        ):

            weighted_score = 0.0

        weighted_score = float(
            min(
                max(
                    weighted_score,
                    0.0,
                ),
                MAX_FEATURE_SCORE,
            )
        )

        # -----------------------------------------------------------
        # Status
        # -----------------------------------------------------------

        if (
            weighted_score
            >= ANOMALY_THRESHOLD
        ):

            status = "ANOMALY"

        else:

            status = "NORMAL"

        severity = classify_severity(
            status,
            weighted_score,
        )

        # -----------------------------------------------------------
        # Dominant feature
        # -----------------------------------------------------------

        if weighted_score > 0:

            dominant_feature = max(
                FEATURES,
                key=lambda feature:
                (
                    FEATURE_WEIGHTS[feature]
                    * feature_scores[feature]
                ),
            )

        else:

            dominant_feature = ""

        output[
            "status"
        ] = status

        output[
            "severity"
        ] = severity

        output[
            "anomaly_score"
        ] = round(
            weighted_score,
            4,
        )

        output[
            "dominant_feature"
        ] = dominant_feature

        results.append(
            output
        )

    return pd.DataFrame(
        results
    )


# =====================================================================
# SUMMARY
# =====================================================================

def create_summary(
    results: pd.DataFrame,
) -> pd.DataFrame:

    total = len(results)

    anomaly_count = int(
        (
            results["status"]
            == "ANOMALY"
        ).sum()
    )

    normal_count = int(
        (
            results["status"]
            == "NORMAL"
        ).sum()
    )

    new_location_count = int(
        (
            results["status"]
            == "NEW_LOCATION"
        ).sum()
    )

    high_count = int(
        (
            results["severity"]
            == "HIGH"
        ).sum()
    )

    medium_count = int(
        (
            results["severity"]
            == "MEDIUM"
        ).sum()
    )

    low_count = int(
        (
            results["severity"]
            == "LOW"
        ).sum()
    )

    anomaly_rate = (
        anomaly_count / total
        if total > 0
        else 0.0
    )

    max_score = (
        float(
            results[
                "anomaly_score"
            ].max()
        )
        if total > 0
        else 0.0
    )

    mean_score = (
        float(
            results[
                "anomaly_score"
            ].mean()
        )
        if total > 0
        else 0.0
    )

    anomalous = results[
        results["status"]
        == "ANOMALY"
    ]

    top_feature = ""

    if not anomalous.empty:

        counts = (
            anomalous[
                "dominant_feature"
            ]
            .value_counts()
        )

        if not counts.empty:

            top_feature = counts.index[0]

    return pd.DataFrame(
        [
            {
                "total_current_coordinates": total,
                "anomaly_count": anomaly_count,
                "normal_count": normal_count,
                "new_location_count": new_location_count,
                "high_severity_count": high_count,
                "medium_severity_count": medium_count,
                "low_severity_count": low_count,
                "anomaly_rate": round(
                    anomaly_rate,
                    6,
                ),
                "max_anomaly_score": round(
                    max_score,
                    4,
                ),
                "mean_anomaly_score": round(
                    mean_score,
                    4,
                ),
                "top_anomaly_feature": top_feature,
                "anomaly_threshold": ANOMALY_THRESHOLD,
                "medium_threshold": MEDIUM_THRESHOLD,
                "high_threshold": HIGH_THRESHOLD,
            }
        ]
    )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "FIRMS COORDINATE ANOMALY INFERENCE"
    )
    print("=" * 72)

    validate_weights()

    # ---------------------------------------------------------------
    # Inputs
    # ---------------------------------------------------------------

    if not CURRENT_INPUT.exists():

        raise RuntimeError(
            "Current 24h input not found:\n"
            f"{CURRENT_INPUT}"
        )

    if not BASELINE_INPUT.exists():

        raise RuntimeError(
            "Coordinate baseline artifact not found:\n"
            f"{BASELINE_INPUT}"
        )

    print(
        f"Current input  : {CURRENT_INPUT}"
    )

    print(
        f"Baseline input : {BASELINE_INPUT}"
    )

    # ---------------------------------------------------------------
    # Read
    # ---------------------------------------------------------------

    current = pd.read_csv(
        CURRENT_INPUT
    )

    baseline = pd.read_csv(
        BASELINE_INPUT
    )

    print(
        f"Current rows   : {len(current):,}"
    )

    print(
        f"Baseline rows  : {len(baseline):,}"
    )

    # ---------------------------------------------------------------
    # Validate
    # ---------------------------------------------------------------

    validate_current_input(
        current
    )

    validate_baseline_input(
        baseline
    )

    # ---------------------------------------------------------------
    # Current coordinate uniqueness
    # ---------------------------------------------------------------

    duplicate_count = int(
        current[
            "coordinate_id"
        ]
        .duplicated()
        .sum()
    )

    if duplicate_count > 0:

        raise RuntimeError(
            "Current data contains duplicate coordinate IDs. "
            f"Duplicates: {duplicate_count}"
        )

    # ---------------------------------------------------------------
    # Run inference
    # ---------------------------------------------------------------

    print(
        "\nRunning coordinate-wise "
        "robust anomaly inference..."
    )

    results = run_inference(
        current=current,
        baseline=baseline,
    )

    if results.empty:

        raise RuntimeError(
            "Inference produced no results."
        )

    if len(results) != len(current):

        raise RuntimeError(
            "Inference row count mismatch. "
            f"Current rows={len(current):,}, "
            f"result rows={len(results):,}."
        )

    # ---------------------------------------------------------------
    # Sort
    # ---------------------------------------------------------------

    status_order = {
        "ANOMALY": 0,
        "NEW_LOCATION": 1,
        "NORMAL": 2,
    }

    severity_order = {
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 2,
        "NEW": 3,
        "NONE": 4,
    }

    results["_status_order"] = (
        results["status"]
        .map(status_order)
    )

    results["_severity_order"] = (
        results["severity"]
        .map(severity_order)
    )

    results = (
        results
        .sort_values(
            [
                "_status_order",
                "_severity_order",
                "anomaly_score",
            ],
            ascending=[
                True,
                True,
                False,
            ],
        )
        .drop(
            columns=[
                "_status_order",
                "_severity_order",
            ]
        )
        .reset_index(
            drop=True
        )
    )

    # ---------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------

    summary = create_summary(
        results
    )

    # ---------------------------------------------------------------
    # Outputs
    # ---------------------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    results.to_csv(
        RESULT_OUTPUT,
        index=False,
    )

    summary.to_csv(
        SUMMARY_OUTPUT,
        index=False,
    )

    # ---------------------------------------------------------------
    # Counts
    # ---------------------------------------------------------------

    anomaly_count = int(
        (
            results["status"]
            == "ANOMALY"
        ).sum()
    )

    normal_count = int(
        (
            results["status"]
            == "NORMAL"
        ).sum()
    )

    new_location_count = int(
        (
            results["status"]
            == "NEW_LOCATION"
        ).sum()
    )

    high_count = int(
        (
            results["severity"]
            == "HIGH"
        ).sum()
    )

    medium_count = int(
        (
            results["severity"]
            == "MEDIUM"
        ).sum()
    )

    low_count = int(
        (
            results["severity"]
            == "LOW"
        ).sum()
    )

    # ---------------------------------------------------------------
    # Final report
    # ---------------------------------------------------------------

    print("\n" + "=" * 72)
    print(
        "ANOMALY INFERENCE COMPLETE"
    )
    print("=" * 72)

    print(
        f"Current coordinates : "
        f"{len(results):,}"
    )

    print(
        f"ANOMALY             : "
        f"{anomaly_count:,}"
    )

    print(
        f"NORMAL              : "
        f"{normal_count:,}"
    )

    print(
        f"NEW LOCATION        : "
        f"{new_location_count:,}"
    )

    print(
        f"HIGH                : "
        f"{high_count:,}"
    )

    print(
        f"MEDIUM              : "
        f"{medium_count:,}"
    )

    print(
        f"LOW                 : "
        f"{low_count:,}"
    )

    print(
        f"Threshold            : "
        f"{ANOMALY_THRESHOLD}"
    )

    print(
        f"Results              : "
        f"{RESULT_OUTPUT}"
    )

    print(
        f"Summary              : "
        f"{SUMMARY_OUTPUT}"
    )

    # ---------------------------------------------------------------
    # Top anomalies
    # ---------------------------------------------------------------

    anomalies = results[
        results["status"]
        == "ANOMALY"
    ].head(10)

    if not anomalies.empty:

        print(
            "\nTOP ANOMALOUS COORDINATES"
        )

        print(
            "-" * 72
        )

        for _, row in anomalies.iterrows():

            print(
                f"{row['coordinate_id']} | "
                f"score={row['anomaly_score']:.4f} | "
                f"severity={row['severity']} | "
                f"feature={row['dominant_feature']}"
            )

    else:

        print(
            "\nNo coordinates exceeded the "
            "current anomaly threshold."
        )

    return 0


# =====================================================================
# ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    try:

        raise SystemExit(
            main()
        )

    except Exception as exc:

        print(
            f"\nERROR: {exc}",
            file=sys.stderr,
        )

        raise