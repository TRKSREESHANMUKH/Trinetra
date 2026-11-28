"""
Coordinate-Wise FIRMS Anomaly Baseline Training

Purpose
-------
Train a robust historical baseline for each 3-decimal FIRMS
coordinate using the previous 30 complete baseline days.

The resulting artifact is deliberately coordinate-specific and
does not use industrial/facility information.

Outputs
-------
ml/anomaly/artifacts/coordinate_baseline.csv
ml/anomaly/artifacts/model_metadata.csv

Model
-----
For every coordinate and feature:

    median = historical center
    MAD    = Median Absolute Deviation
    robust_scale = 1.4826 * MAD

The metadata also records the complete model configuration and a
deterministic configuration fingerprint.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_FILE = (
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

BASELINE_OUTPUT = (
    ARTIFACT_DIR
    / "coordinate_baseline.csv"
)

METADATA_OUTPUT = (
    ARTIFACT_DIR
    / "model_metadata.csv"
)


# =====================================================================
# MODEL CONFIGURATION
# =====================================================================

MODEL_CONFIG_VERSION = (
    "coordinate_robust_v1"
)

EXPECTED_BASELINE_DAYS = 30

COORDINATE_DECIMALS = 3

MAD_SCALE_FACTOR = 1.4826

ANOMALY_THRESHOLD = 3.0

HIGH_THRESHOLD = 5.0

MEDIUM_THRESHOLD = 3.0

FEATURES = [
    "fire_count",
    "avg_frp",
    "max_frp",
    "avg_bright_ti4",
    "max_bright_ti4",
]

# Initial engineering weights.
#
# These are configuration defaults, not claims of statistical
# optimality. They must later be evaluated using longer historical
# backtesting.
FEATURE_WEIGHTS = {
    "fire_count": 0.50,
    "avg_frp": 0.20,
    "max_frp": 0.15,
    "avg_bright_ti4": 0.10,
    "max_bright_ti4": 0.05,
}


# =====================================================================
# CONFIGURATION FINGERPRINT
# =====================================================================

def build_model_configuration() -> dict:

    return {
        "model_config_version": (
            MODEL_CONFIG_VERSION
        ),
        "model_type": (
            "coordinate_robust_median_mad"
        ),
        "baseline_days": (
            EXPECTED_BASELINE_DAYS
        ),
        "coordinate_decimals": (
            COORDINATE_DECIMALS
        ),
        "mad_scale_factor": (
            MAD_SCALE_FACTOR
        ),
        "anomaly_threshold": (
            ANOMALY_THRESHOLD
        ),
        "high_threshold": (
            HIGH_THRESHOLD
        ),
        "medium_threshold": (
            MEDIUM_THRESHOLD
        ),
        "features": FEATURES,
        "feature_weights": FEATURE_WEIGHTS,
    }


def calculate_configuration_fingerprint(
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
        canonical.encode("utf-8")
    ).hexdigest()


# =====================================================================
# VALIDATION
# =====================================================================

def validate_configuration() -> str:

    if (
        EXPECTED_BASELINE_DAYS
        != 30
    ):

        raise RuntimeError(
            "Expected baseline days must be 30."
        )

    if (
        COORDINATE_DECIMALS
        != 3
    ):

        raise RuntimeError(
            "Coordinate precision must be 3 decimals."
        )

    if (
        MAD_SCALE_FACTOR
        <= 0
    ):

        raise RuntimeError(
            "MAD scale factor must be positive."
        )

    if (
        ANOMALY_THRESHOLD
        <= 0
    ):

        raise RuntimeError(
            "Anomaly threshold must be positive."
        )

    if (
        HIGH_THRESHOLD
        < ANOMALY_THRESHOLD
    ):

        raise RuntimeError(
            "HIGH threshold cannot be below anomaly threshold."
        )

    if (
        MEDIUM_THRESHOLD
        < ANOMALY_THRESHOLD
    ):

        raise RuntimeError(
            "MEDIUM threshold cannot be below anomaly threshold."
        )

    missing_weights = (
        set(FEATURES)
        - set(FEATURE_WEIGHTS)
    )

    if missing_weights:

        raise RuntimeError(
            "Missing feature weights: "
            f"{sorted(missing_weights)}"
        )

    extra_weights = (
        set(FEATURE_WEIGHTS)
        - set(FEATURES)
    )

    if extra_weights:

        raise RuntimeError(
            "Weights contain unknown features: "
            f"{sorted(extra_weights)}"
        )

    weight_sum = sum(
        FEATURE_WEIGHTS.values()
    )

    if not np.isclose(
        weight_sum,
        1.0,
        rtol=1e-9,
        atol=1e-9,
    ):

        raise RuntimeError(
            "Feature weights must sum to 1.0. "
            f"Current sum: {weight_sum}"
        )

    configuration = (
        build_model_configuration()
    )

    fingerprint = (
        calculate_configuration_fingerprint(
            configuration
        )
    )

    return fingerprint


def validate_input(
    df: pd.DataFrame,
) -> None:
    """
    Validate the baseline dataset before training.
    """

    required = {
        "coordinate_id",
        "latitude_3",
        "longitude_3",
        "date",
        *FEATURES,
    }

    missing = (
        required
        - set(df.columns)
    )

    if missing:

        raise RuntimeError(
            "Baseline dataset is missing columns: "
            f"{sorted(missing)}"
        )

    if df.empty:

        raise RuntimeError(
            "Baseline dataset is empty."
        )

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce",
    )

    if df["date"].isna().any():

        raise RuntimeError(
            "Baseline dataset contains invalid dates."
        )

    for feature in FEATURES:

        df[feature] = pd.to_numeric(
            df[feature],
            errors="coerce",
        )

        if df[feature].isna().any():

            raise RuntimeError(
                f"Feature '{feature}' contains NaN values."
            )

    coordinate_counts = (
        df.groupby(
            "coordinate_id"
        )["date"]
        .nunique()
    )

    invalid_coordinates = (
        coordinate_counts[
            coordinate_counts
            != EXPECTED_BASELINE_DAYS
        ]
    )

    if not invalid_coordinates.empty:

        raise RuntimeError(
            "Some coordinates do not contain exactly "
            f"{EXPECTED_BASELINE_DAYS} baseline days. "
            f"Invalid coordinates: "
            f"{len(invalid_coordinates)}"
        )

    duplicate_rows = (
        df[
            [
                "coordinate_id",
                "date",
            ]
        ]
        .duplicated()
        .sum()
    )

    if duplicate_rows:

        raise RuntimeError(
            "Baseline dataset contains duplicate "
            "coordinate/day rows: "
            f"{duplicate_rows}"
        )


# =====================================================================
# ROBUST STATISTICS
# =====================================================================

def median_absolute_deviation(
    values: np.ndarray,
) -> float:
    """
    Calculate the Median Absolute Deviation (MAD).
    """

    values = np.asarray(
        values,
        dtype=float,
    )

    median = np.median(
        values
    )

    deviations = np.abs(
        values - median
    )

    return float(
        np.median(
            deviations
        )
    )


def robust_statistics(
    series: pd.Series,
) -> tuple[float, float]:

    values = series.to_numpy(
        dtype=float
    )

    median = float(
        np.median(values)
    )

    mad = median_absolute_deviation(
        values
    )

    return median, mad


# =====================================================================
# TRAIN BASELINE
# =====================================================================

def train_coordinate_baseline(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Compute robust statistics independently for every coordinate.
    """

    rows = []

    grouped = df.groupby(
        [
            "coordinate_id",
            "latitude_3",
            "longitude_3",
        ],
        sort=True,
    )

    for (
        coordinate_id,
        latitude_3,
        longitude_3,
    ), group in grouped:

        row = {
            "coordinate_id": (
                coordinate_id
            ),
            "latitude_3": (
                latitude_3
            ),
            "longitude_3": (
                longitude_3
            ),
            "baseline_days": (
                len(group)
            ),
        }

        for feature in FEATURES:

            median, mad = (
                robust_statistics(
                    group[feature]
                )
            )

            row[
                f"{feature}_median"
            ] = median

            row[
                f"{feature}_mad"
            ] = mad

            row[
                f"{feature}_robust_scale"
            ] = (
                MAD_SCALE_FACTOR
                * mad
            )

            row[
                f"{feature}_nonzero_days"
            ] = int(
                (
                    group[feature]
                    > 0
                ).sum()
            )

        rows.append(
            row
        )

    return pd.DataFrame(
        rows
    )


# =====================================================================
# ARTIFACT VALIDATION
# =====================================================================

def validate_artifact(
    baseline: pd.DataFrame,
) -> None:

    if baseline.empty:

        raise RuntimeError(
            "Generated baseline artifact is empty."
        )

    expected_columns = {
        "coordinate_id",
        "latitude_3",
        "longitude_3",
        "baseline_days",
    }

    for feature in FEATURES:

        expected_columns.update(
            {
                f"{feature}_median",
                f"{feature}_mad",
                f"{feature}_robust_scale",
                f"{feature}_nonzero_days",
            }
        )

    missing = (
        expected_columns
        - set(baseline.columns)
    )

    if missing:

        raise RuntimeError(
            "Generated baseline artifact is missing "
            f"columns: {sorted(missing)}"
        )

    if not (
        baseline["baseline_days"]
        == EXPECTED_BASELINE_DAYS
    ).all():

        raise RuntimeError(
            "Generated baseline artifact contains "
            "coordinates without 30 baseline days."
        )

    if (
        baseline["coordinate_id"]
        .duplicated()
        .any()
    ):

        raise RuntimeError(
            "Generated baseline artifact contains "
            "duplicate coordinate IDs."
        )

    for feature in FEATURES:

        median_column = (
            f"{feature}_median"
        )

        mad_column = (
            f"{feature}_mad"
        )

        scale_column = (
            f"{feature}_robust_scale"
        )

        nonzero_column = (
            f"{feature}_nonzero_days"
        )

        numeric_columns = [
            median_column,
            mad_column,
            scale_column,
            nonzero_column,
        ]

        for column in numeric_columns:

            values = pd.to_numeric(
                baseline[column],
                errors="coerce",
            )

            if values.isna().any():

                raise RuntimeError(
                    f"Invalid numeric values found "
                    f"in {column}."
                )

            if not np.isfinite(
                values.to_numpy(
                    dtype=float
                )
            ).all():

                raise RuntimeError(
                    f"Non-finite values found "
                    f"in {column}."
                )

        if (
            baseline[mad_column]
            < 0
        ).any():

            raise RuntimeError(
                f"Negative MAD found for {feature}."
            )

        if (
            baseline[scale_column]
            < 0
        ).any():

            raise RuntimeError(
                f"Negative robust scale found for {feature}."
            )


# =====================================================================
# METADATA
# =====================================================================

def build_metadata(
    df: pd.DataFrame,
    baseline: pd.DataFrame,
    configuration_fingerprint: str,
) -> pd.DataFrame:

    baseline_start = pd.Timestamp(
        df["date"].min()
    )

    baseline_end = pd.Timestamp(
        df["date"].max()
    )

    configuration = (
        build_model_configuration()
    )

    return pd.DataFrame(
        [
            {
                "model_config_version": (
                    MODEL_CONFIG_VERSION
                ),
                "model_type": (
                    "coordinate_robust_median_mad"
                ),
                "configuration_fingerprint": (
                    configuration_fingerprint
                ),
                "baseline_days": (
                    EXPECTED_BASELINE_DAYS
                ),
                "coordinate_decimals": (
                    COORDINATE_DECIMALS
                ),
                "baseline_start": (
                    baseline_start
                ),
                "baseline_end": (
                    baseline_end
                ),
                "coordinates": (
                    baseline[
                        "coordinate_id"
                    ].nunique()
                ),
                "training_rows": len(df),
                "features": ",".join(
                    FEATURES
                ),
                "feature_weights_json": json.dumps(
                    FEATURE_WEIGHTS,
                    sort_keys=True,
                ),
                "weight_fire_count": (
                    FEATURE_WEIGHTS[
                        "fire_count"
                    ]
                ),
                "weight_avg_frp": (
                    FEATURE_WEIGHTS[
                        "avg_frp"
                    ]
                ),
                "weight_max_frp": (
                    FEATURE_WEIGHTS[
                        "max_frp"
                    ]
                ),
                "weight_avg_bright_ti4": (
                    FEATURE_WEIGHTS[
                        "avg_bright_ti4"
                    ]
                ),
                "weight_max_bright_ti4": (
                    FEATURE_WEIGHTS[
                        "max_bright_ti4"
                    ]
                ),
                "mad_scale_factor": (
                    MAD_SCALE_FACTOR
                ),
                "anomaly_threshold": (
                    ANOMALY_THRESHOLD
                ),
                "medium_threshold": (
                    MEDIUM_THRESHOLD
                ),
                "high_threshold": (
                    HIGH_THRESHOLD
                ),
            }
        ]
    )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "FIRMS COORDINATE BASELINE TRAINING"
    )
    print("=" * 72)

    # ---------------------------------------------------------------
    # Configuration validation
    # ---------------------------------------------------------------

    configuration_fingerprint = (
        validate_configuration()
    )

    print(
        f"Model config version : "
        f"{MODEL_CONFIG_VERSION}"
    )

    print(
        f"Configuration hash   : "
        f"{configuration_fingerprint}"
    )

    # ---------------------------------------------------------------
    # Input validation
    # ---------------------------------------------------------------

    if not INPUT_FILE.exists():

        raise RuntimeError(
            "Baseline input file not found:\n"
            f"{INPUT_FILE}"
        )

    print(
        f"Input: {INPUT_FILE}"
    )

    # ---------------------------------------------------------------
    # Read
    # ---------------------------------------------------------------

    df = pd.read_csv(
        INPUT_FILE
    )

    print(
        f"Input rows: "
        f"{len(df):,}"
    )

    print(
        f"Input coordinates: "
        f"{df['coordinate_id'].nunique():,}"
    )

    # ---------------------------------------------------------------
    # Validate
    # ---------------------------------------------------------------

    validate_input(
        df
    )

    # ---------------------------------------------------------------
    # Train
    # ---------------------------------------------------------------

    print(
        "\nCalculating coordinate-level "
        "median/MAD statistics..."
    )

    baseline = (
        train_coordinate_baseline(
            df
        )
    )

    # ---------------------------------------------------------------
    # Validate artifact
    # ---------------------------------------------------------------

    validate_artifact(
        baseline
    )

    # ---------------------------------------------------------------
    # Metadata
    # ---------------------------------------------------------------

    metadata = build_metadata(
        df=df,
        baseline=baseline,
        configuration_fingerprint=(
            configuration_fingerprint
        ),
    )

    # ---------------------------------------------------------------
    # Output directory
    # ---------------------------------------------------------------

    ARTIFACT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # ---------------------------------------------------------------
    # Write artifacts
    # ---------------------------------------------------------------

    baseline.to_csv(
        BASELINE_OUTPUT,
        index=False,
    )

    metadata.to_csv(
        METADATA_OUTPUT,
        index=False,
    )

    # ---------------------------------------------------------------
    # Final validation of metadata
    # ---------------------------------------------------------------

    if len(metadata) != 1:

        raise RuntimeError(
            "Model metadata must contain exactly one row."
        )

    stored_fingerprint = str(
        metadata.loc[
            0,
            "configuration_fingerprint",
        ]
    )

    if (
        stored_fingerprint
        != configuration_fingerprint
    ):

        raise RuntimeError(
            "Stored configuration fingerprint "
            "does not match the active model configuration."
        )

    # ---------------------------------------------------------------
    # Final report
    # ---------------------------------------------------------------

    baseline_start = pd.Timestamp(
        df["date"].min()
    )

    baseline_end = pd.Timestamp(
        df["date"].max()
    )

    print("\n" + "=" * 72)
    print(
        "BASELINE TRAINING COMPLETE"
    )
    print("=" * 72)

    print(
        f"Model config      : "
        f"{MODEL_CONFIG_VERSION}"
    )

    print(
        f"Coordinates       : "
        f"{baseline['coordinate_id'].nunique():,}"
    )

    print(
        f"Baseline days     : "
        f"{EXPECTED_BASELINE_DAYS}"
    )

    print(
        f"Baseline start    : "
        f"{baseline_start}"
    )

    print(
        f"Baseline end      : "
        f"{baseline_end}"
    )

    print(
        f"Features          : "
        f"{', '.join(FEATURES)}"
    )

    print(
        f"Threshold         : "
        f"{ANOMALY_THRESHOLD}"
    )

    print(
        f"HIGH threshold    : "
        f"{HIGH_THRESHOLD}"
    )

    print(
        f"Configuration hash: "
        f"{configuration_fingerprint}"
    )

    print(
        f"Baseline artifact : "
        f"{BASELINE_OUTPUT}"
    )

    print(
        f"Model metadata    : "
        f"{METADATA_OUTPUT}"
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