"""
Isolation Forest inference for FIRMS coordinate anomalies.

Purpose
-------
Run the trained Isolation Forest model against the latest 24h FIRMS
coordinate data.

Training data
-------------
30-day historical coordinate/day baseline.

Industry information
--------------------
Never used by this model.

Outputs
-------
data/output/firms/anomaly/
    isolation_forest_anomaly_results.csv
    isolation_forest_anomaly_summary.csv
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

CURRENT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
    / "current_24h.csv"
)

COORDINATE_BASELINE_FILE = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "coordinate_baseline.csv"
)

MODEL_FILE = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "isolation_forest.joblib"
)

MODEL_METADATA_FILE = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "isolation_forest_metadata.csv"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

RESULT_FILE = (
    OUTPUT_DIR
    / "isolation_forest_anomaly_results.csv"
)

SUMMARY_FILE = (
    OUTPUT_DIR
    / "isolation_forest_anomaly_summary.csv"
)


# =====================================================================
# MODEL CONFIGURATION
# =====================================================================

RAW_FEATURES = [
    "fire_count",
    "avg_frp",
    "max_frp",
    "avg_bright_ti4",
    "max_bright_ti4",
]

MODEL_FEATURES = [
    "log_fire_count",
    "log_avg_frp",
    "log_max_frp",
    "log_avg_bright_ti4",
    "log_max_bright_ti4",
    "robust_fire_count",
    "robust_avg_frp",
    "robust_max_frp",
    "robust_avg_bright_ti4",
    "robust_max_bright_ti4",
]

MAD_SCALE_FACTOR = 1.4826


# =====================================================================
# VALIDATION
# =====================================================================

def validate_columns(
    frame: pd.DataFrame,
    required: set[str],
    name: str,
) -> None:

    missing = (
        required
        - set(frame.columns)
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
# ROBUST DEVIATION
# =====================================================================

def robust_deviation(
    current: np.ndarray,
    median: np.ndarray,
    mad: np.ndarray,
) -> np.ndarray:

    current = np.asarray(
        current,
        dtype=float,
    )

    median = np.asarray(
        median,
        dtype=float,
    )

    mad = np.asarray(
        mad,
        dtype=float,
    )

    result = np.zeros_like(
        current,
        dtype=float,
    )

    # ---------------------------------------------------------------
    # Positive MAD
    # ---------------------------------------------------------------

    positive_mad = (
        np.isfinite(mad)
        & (mad > 0)
        & np.isfinite(median)
        & np.isfinite(current)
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

    # ---------------------------------------------------------------
    # Zero-MAD case
    # ---------------------------------------------------------------

    zero_mad = (
        np.isfinite(mad)
        & (mad <= 0)
        & np.isfinite(median)
        & np.isfinite(current)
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

    # Prevent extreme values from dominating inference.
    result = np.clip(
        result,
        -20.0,
        20.0,
    )

    return result


# =====================================================================
# BUILD MODEL FEATURES
# =====================================================================

def build_model_features(
    current: pd.DataFrame,
    coordinate_baseline: pd.DataFrame,
) -> tuple[
    pd.DataFrame,
    pd.DataFrame,
]:

    baseline_ids = set(
        coordinate_baseline[
            "coordinate_id"
        ]
        .astype(str)
    )

    # ---------------------------------------------------------------
    # Preserve the exact current-input ordering
    # ---------------------------------------------------------------

    current = current.copy()

    current[
        "_is_known_coordinate"
    ] = (
        current[
            "coordinate_id"
        ]
        .astype(str)
        .isin(baseline_ids)
    )

    known_current = current[
        current[
            "_is_known_coordinate"
        ]
    ].copy()

    new_locations = current[
        ~current[
            "_is_known_coordinate"
        ]
    ].copy()

    # Remove helper column from outputs.
    known_current = known_current.drop(
        columns=[
            "_is_known_coordinate"
        ]
    )

    new_locations = new_locations.drop(
        columns=[
            "_is_known_coordinate"
        ]
    )

    if known_current.empty:

        return (
            pd.DataFrame(
                columns=MODEL_FEATURES
            ),
            new_locations,
        )

    # ---------------------------------------------------------------
    # Attach coordinate baseline statistics
    # ---------------------------------------------------------------

    baseline_columns = [
        "coordinate_id",
    ]

    for feature in RAW_FEATURES:

        baseline_columns.extend(
            [
                f"{feature}_median",
                f"{feature}_mad",
            ]
        )

    merged = known_current.merge(
        coordinate_baseline[
            baseline_columns
        ],
        on="coordinate_id",
        how="left",
        validate="one_to_one",
        sort=False,
    )

    # ---------------------------------------------------------------
    # Verify merge preserved one row per known coordinate
    # ---------------------------------------------------------------

    if len(merged) != len(
        known_current
    ):

        raise RuntimeError(
            "Coordinate baseline merge changed "
            "the known-coordinate row count."
        )

    if merged[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Known-coordinate merge produced duplicates."
        )

    # ---------------------------------------------------------------
    # Build features in EXACT same row order
    # ---------------------------------------------------------------

    features = pd.DataFrame(
        index=merged.index
    )

    # ---------------------------------------------------------------
    # Absolute activity features
    # ---------------------------------------------------------------

    for feature in RAW_FEATURES:

        values = pd.to_numeric(
            merged[feature],
            errors="coerce",
        ).fillna(0.0)

        values_array = values.to_numpy(
            dtype=float
        )

        values_array = np.maximum(
            values_array,
            0.0,
        )

        features[
            f"log_{feature}"
        ] = np.log1p(
            values_array
        )

    # ---------------------------------------------------------------
    # Coordinate-relative robust features
    # ---------------------------------------------------------------

    for feature in RAW_FEATURES:

        current_values = pd.to_numeric(
            merged[feature],
            errors="coerce",
        ).fillna(0.0)

        medians = pd.to_numeric(
            merged[
                f"{feature}_median"
            ],
            errors="coerce",
        ).fillna(0.0)

        mads = pd.to_numeric(
            merged[
                f"{feature}_mad"
            ],
            errors="coerce",
        ).fillna(0.0)

        features[
            f"robust_{feature}"
        ] = robust_deviation(
            current_values.to_numpy(
                dtype=float
            ),
            medians.to_numpy(
                dtype=float
            ),
            mads.to_numpy(
                dtype=float
            ),
        )

    features = features[
        MODEL_FEATURES
    ].copy()

    features = features.replace(
        [
            np.inf,
            -np.inf,
        ],
        np.nan,
    ).fillna(0.0)

    # ---------------------------------------------------------------
    # Final feature validation
    # ---------------------------------------------------------------

    validate_finite(
        features.to_numpy(
            dtype=float
        ),
        "Isolation Forest inference features",
    )

    return (
        features.reset_index(
            drop=True
        ),
        merged.reset_index(
            drop=True
        ),
    )


# =====================================================================
# LOAD MODEL METADATA
# =====================================================================

def load_metadata() -> dict:

    if not MODEL_METADATA_FILE.exists():

        raise RuntimeError(
            "Isolation Forest metadata not found:\n"
            f"{MODEL_METADATA_FILE}"
        )

    metadata = pd.read_csv(
        MODEL_METADATA_FILE
    )

    if metadata.empty:

        raise RuntimeError(
            "Isolation Forest metadata is empty."
        )

    required = {
        "model_config_version",
        "configuration_fingerprint",
        "model_type",
        "training_rows",
        "training_coordinates",
        "feature_count",
        "features_json",
    }

    missing = (
        required
        - set(metadata.columns)
    )

    if missing:

        raise RuntimeError(
            "Isolation Forest metadata is missing fields: "
            f"{sorted(missing)}"
        )

    row = metadata.iloc[0]

    try:

        features = json.loads(
            row[
                "features_json"
            ]
        )

    except Exception as exc:

        raise RuntimeError(
            "Could not parse features_json "
            "from Isolation Forest metadata."
        ) from exc

    return {
        "model_config_version": str(
            row[
                "model_config_version"
            ]
        ),
        "configuration_fingerprint": str(
            row[
                "configuration_fingerprint"
            ]
        ),
        "model_type": str(
            row[
                "model_type"
            ]
        ),
        "training_rows": int(
            row[
                "training_rows"
            ]
        ),
        "training_coordinates": int(
            row[
                "training_coordinates"
            ]
        ),
        "feature_count": int(
            row[
                "feature_count"
            ]
        ),
        "features": features,
    }


# =====================================================================
# VALIDATE MODEL
# =====================================================================

def validate_model(
    model,
    metadata: dict,
) -> None:

    if not hasattr(
        model,
        "predict",
    ):

        raise RuntimeError(
            "Loaded artifact does not expose predict()."
        )

    if not hasattr(
        model,
        "decision_function",
    ):

        raise RuntimeError(
            "Loaded artifact does not expose decision_function()."
        )

    if metadata[
        "model_type"
    ] != "IsolationForest":

        raise RuntimeError(
            "Model metadata reports unexpected model type: "
            f"{metadata['model_type']}"
        )

    if metadata[
        "feature_count"
    ] != len(
        MODEL_FEATURES
    ):

        raise RuntimeError(
            "Model metadata feature count does not match "
            "current inference configuration."
        )

    if metadata[
        "features"
    ] != MODEL_FEATURES:

        raise RuntimeError(
            "Model metadata feature order does not match "
            "current inference configuration."
        )

    if not hasattr(
        model,
        "n_features_in_",
    ):

        raise RuntimeError(
            "Loaded Isolation Forest does not expose "
            "n_features_in_."
        )

    if (
        model.n_features_in_
        != len(MODEL_FEATURES)
    ):

        raise RuntimeError(
            "Isolation Forest expects "
            f"{model.n_features_in_} features, but inference "
            f"provides {len(MODEL_FEATURES)}."
        )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print(
        "=" * 72
    )

    print(
        "ISOLATION FOREST FIRMS ANOMALY INFERENCE"
    )

    print(
        "=" * 72
    )

    # ---------------------------------------------------------------
    # Validate required files
    # ---------------------------------------------------------------

    required_files = [
        CURRENT_FILE,
        COORDINATE_BASELINE_FILE,
        MODEL_FILE,
        MODEL_METADATA_FILE,
    ]

    for file in required_files:

        if not file.exists():

            raise RuntimeError(
                "Required file not found:\n"
                f"{file}"
            )

    # ---------------------------------------------------------------
    # Load metadata
    # ---------------------------------------------------------------

    metadata = load_metadata()

    print(
        f"Model version : "
        f"{metadata['model_config_version']}"
    )

    print(
        f"Model type    : "
        f"{metadata['model_type']}"
    )

    print(
        f"Training rows : "
        f"{metadata['training_rows']:,}"
    )

    print(
        f"Training coords: "
        f"{metadata['training_coordinates']:,}"
    )

    print(
        f"Feature count : "
        f"{metadata['feature_count']}"
    )

    print(
        f"Fingerprint   : "
        f"{metadata['configuration_fingerprint']}"
    )

    # ---------------------------------------------------------------
    # Load model
    # ---------------------------------------------------------------

    print(
        "\nLoading trained Isolation Forest..."
    )

    model = joblib.load(
        MODEL_FILE
    )

    validate_model(
        model,
        metadata,
    )

    print(
        "Model validation: PASS"
    )

    # ---------------------------------------------------------------
    # Load current data
    # ---------------------------------------------------------------

    print(
        "\nLoading current 24h data..."
    )

    current = pd.read_csv(
        CURRENT_FILE
    )

    validate_columns(
        current,
        {
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            *RAW_FEATURES,
        },
        "current_24h.csv",
    )

    print(
        f"Current rows : "
        f"{len(current):,}"
    )

    # ---------------------------------------------------------------
    # Validate current coordinates
    # ---------------------------------------------------------------

    if current[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "current_24h.csv contains duplicate coordinates."
        )

    # ---------------------------------------------------------------
    # Load coordinate baseline
    # ---------------------------------------------------------------

    print(
        "Loading coordinate baseline..."
    )

    coordinate_baseline = pd.read_csv(
        COORDINATE_BASELINE_FILE
    )

    validate_columns(
        coordinate_baseline,
        {
            "coordinate_id",
            *[
                f"{feature}_{suffix}"
                for feature in RAW_FEATURES
                for suffix in [
                    "median",
                    "mad",
                ]
            ],
        },
        "coordinate_baseline.csv",
    )

    if coordinate_baseline[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "coordinate_baseline.csv contains duplicate "
            "coordinate_id values."
        )

    print(
        f"Baseline coordinates : "
        f"{len(coordinate_baseline):,}"
    )

    # ---------------------------------------------------------------
    # Build inference features
    # ---------------------------------------------------------------

    print(
        "\nBuilding ML inference features..."
    )

    features, known_rows = (
        build_model_features(
            current=current,
            coordinate_baseline=coordinate_baseline,
        )
    )

    baseline_ids = set(
        coordinate_baseline[
            "coordinate_id"
        ].astype(str)
    )

    new_locations = current[
        ~current[
            "coordinate_id"
        ]
        .astype(str)
        .isin(baseline_ids)
    ].copy()

    print(
        f"Known coordinates : "
        f"{len(known_rows):,}"
    )

    print(
        f"New locations     : "
        f"{len(new_locations):,}"
    )

    if len(features) != len(
        known_rows
    ):

        raise RuntimeError(
            "Feature-row count does not match "
            "known-coordinate count."
        )

    # ---------------------------------------------------------------
    # Run Isolation Forest
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "RUNNING ISOLATION FOREST"
    )

    print(
        "=" * 72
    )

    results = []

    if not features.empty:

        X = features[
            MODEL_FEATURES
        ].to_numpy(
            dtype=float
        )

        validate_finite(
            X,
            "Isolation Forest inference matrix",
        )

        predictions = model.predict(
            X
        )

        decision_scores = (
            model.decision_function(
                X
            )
        )

        validate_finite(
            decision_scores,
            "Isolation Forest decision scores",
        )

        # More positive => more anomalous.
        ml_anomaly_scores = (
            -decision_scores
        )

        validate_finite(
            ml_anomaly_scores,
            "Isolation Forest anomaly scores",
        )

        # -----------------------------------------------------------
        # CRITICAL: predictions are aligned with known_rows
        # -----------------------------------------------------------

        for index, (_, row) in enumerate(
            known_rows.iterrows()
        ):

            prediction = int(
                predictions[index]
            )

            decision_score = float(
                decision_scores[index]
            )

            anomaly_score = float(
                ml_anomaly_scores[index]
            )

            is_anomaly = (
                prediction == -1
            )

            results.append(
                {
                    "coordinate_id":
                        row["coordinate_id"],
                    "latitude_3":
                        row["latitude_3"],
                    "longitude_3":
                        row["longitude_3"],
                    "status":
                        (
                            "ANOMALY"
                            if is_anomaly
                            else "NORMAL"
                        ),
                    "ml_prediction":
                        prediction,
                    "decision_function":
                        decision_score,
                    "ml_anomaly_score":
                        anomaly_score,
                }
            )

    # ---------------------------------------------------------------
    # Add new locations
    # ---------------------------------------------------------------

    for _, row in new_locations.iterrows():

        results.append(
            {
                "coordinate_id":
                    row["coordinate_id"],
                "latitude_3":
                    row["latitude_3"],
                "longitude_3":
                    row["longitude_3"],
                "status":
                    "NEW_LOCATION",
                "ml_prediction":
                    np.nan,
                "decision_function":
                    np.nan,
                "ml_anomaly_score":
                    np.nan,
            }
        )

    results_df = pd.DataFrame(
        results
    )

    # ---------------------------------------------------------------
    # Output integrity checks
    # ---------------------------------------------------------------

    if len(results_df) != len(
        current
    ):

        raise RuntimeError(
            "Inference output row count does not match "
            "current input row count. "
            f"Current={len(current)}, "
            f"Output={len(results_df)}."
        )

    if results_df[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Inference output contains duplicate coordinates."
        )

    # ---------------------------------------------------------------
    # Sort for human-readable output
    # ---------------------------------------------------------------

    results_df = results_df.sort_values(
        by=[
            "status",
            "ml_anomaly_score",
        ],
        ascending=[
            True,
            False,
        ],
        na_position="last",
    ).reset_index(
        drop=True
    )

    # ---------------------------------------------------------------
    # Summary statistics
    # ---------------------------------------------------------------

    anomaly_count = int(
        (
            results_df[
                "status"
            ]
            == "ANOMALY"
        ).sum()
    )

    normal_count = int(
        (
            results_df[
                "status"
            ]
            == "NORMAL"
        ).sum()
    )

    new_count = int(
        (
            results_df[
                "status"
            ]
            == "NEW_LOCATION"
        ).sum()
    )

    known_count = (
        anomaly_count
        + normal_count
    )

    anomaly_rate_all = (
        anomaly_count
        / len(results_df)
        if len(results_df)
        else 0.0
    )

    anomaly_rate_known = (
        anomaly_count
        / known_count
        if known_count
        else 0.0
    )

    known_scores = (
        results_df.loc[
            results_df[
                "status"
            ] != "NEW_LOCATION",
            "ml_anomaly_score",
        ]
        .dropna()
    )

    summary = pd.DataFrame(
        [
            {
                "model_config_version":
                    metadata[
                        "model_config_version"
                    ],
                "configuration_fingerprint":
                    metadata[
                        "configuration_fingerprint"
                    ],
                "current_coordinates":
                    len(results_df),
                "known_coordinates":
                    known_count,
                "new_locations":
                    new_count,
                "anomalies":
                    anomaly_count,
                "normal":
                    normal_count,
                "anomaly_rate_all":
                    anomaly_rate_all,
                "anomaly_rate_known":
                    anomaly_rate_known,
                "mean_ml_anomaly_score":
                    (
                        float(
                            known_scores.mean()
                        )
                        if not known_scores.empty
                        else 0.0
                    ),
                "median_ml_anomaly_score":
                    (
                        float(
                            known_scores.median()
                        )
                        if not known_scores.empty
                        else 0.0
                    ),
                "max_ml_anomaly_score":
                    (
                        float(
                            known_scores.max()
                        )
                        if not known_scores.empty
                        else 0.0
                    ),
            }
        ]
    )

    # ---------------------------------------------------------------
    # Save outputs
    # ---------------------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    results_df.to_csv(
        RESULT_FILE,
        index=False,
    )

    summary.to_csv(
        SUMMARY_FILE,
        index=False,
    )

    # ---------------------------------------------------------------
    # Final report
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "ISOLATION FOREST INFERENCE COMPLETE"
    )

    print(
        "=" * 72
    )

    print(
        f"Current coordinates : "
        f"{len(results_df):,}"
    )

    print(
        f"Known coordinates   : "
        f"{known_count:,}"
    )

    print(
        f"New locations       : "
        f"{new_count:,}"
    )

    print(
        f"ML anomalies        : "
        f"{anomaly_count:,}"
    )

    print(
        f"ML normal           : "
        f"{normal_count:,}"
    )

    print(
        f"Anomaly rate (all)  : "
        f"{anomaly_rate_all:.4f}"
    )

    print(
        f"Anomaly rate (known): "
        f"{anomaly_rate_known:.4f}"
    )

    if not known_scores.empty:

        print(
            f"Mean ML score       : "
            f"{known_scores.mean():.6f}"
        )

        print(
            f"Median ML score     : "
            f"{known_scores.median():.6f}"
        )

        print(
            f"Maximum ML score    : "
            f"{known_scores.max():.6f}"
        )

    print(
        f"\nResults             : "
        f"{RESULT_FILE}"
    )

    print(
        f"Summary             : "
        f"{SUMMARY_FILE}"
    )

    print(
        "\nIndustry information was NOT used."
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