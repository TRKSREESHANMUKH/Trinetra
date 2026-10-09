"""
Combined FIRMS anomaly decision for the demo pipeline.

Combines:
    1. Existing coordinate-wise robust anomaly detector
    2. Isolation Forest ML detector

Decision rule
-------------
For a coordinate with historical baseline:

    robust_anomaly = robust status == ANOMALY
    ml_anomaly     = ML status == ANOMALY

    final_anomaly =
        robust_anomaly OR ml_anomaly

NEW_LOCATION remains separate.

Industry information is NOT used here.

The script accepts the actual coordinate column names produced
by the existing anomaly pipeline and normalizes them internally.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

ROBUST_RESULTS_FILE = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
    / "anomaly_results.csv"
)

ML_RESULTS_FILE = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
    / "isolation_forest_anomaly_results.csv"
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
    / "combined_anomaly_results.csv"
)

SUMMARY_FILE = (
    OUTPUT_DIR
    / "combined_anomaly_summary.csv"
)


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


# =====================================================================
# COORDINATE NORMALIZATION
# =====================================================================

def normalize_robust_columns(
    df: pd.DataFrame,
) -> pd.DataFrame:

    """
    Normalize the existing robust-detector schema to:

        coordinate_id
        latitude
        longitude
        robust_status
        robust_severity
        robust_score
    """

    frame = df.copy()

    # Coordinate ID
    if "coordinate_id" not in frame.columns:

        raise RuntimeError(
            "Robust anomaly results do not contain "
            "'coordinate_id'."
        )

    # Latitude
    if "lat3" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["lat3"],
            errors="coerce",
        )

    elif "latitude_3" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["latitude_3"],
            errors="coerce",
        )

    elif "latitude" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["latitude"],
            errors="coerce",
        )

    else:

        raise RuntimeError(
            "Robust anomaly results do not contain "
            "a recognizable latitude column."
        )

    # Longitude
    if "lon3" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["lon3"],
            errors="coerce",
        )

    elif "longitude_3" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["longitude_3"],
            errors="coerce",
        )

    elif "longitude" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["longitude"],
            errors="coerce",
        )

    else:

        raise RuntimeError(
            "Robust anomaly results do not contain "
            "a recognizable longitude column."
        )

    # Status
    if "status" not in frame.columns:

        raise RuntimeError(
            "Robust anomaly results do not contain "
            "'status'."
        )

    frame["robust_status"] = (
        frame["status"]
        .astype(str)
    )

    # Severity
    if "severity" in frame.columns:

        frame["robust_severity"] = (
            frame["severity"]
            .astype(str)
        )

    else:

        frame["robust_severity"] = (
            frame["robust_status"]
        )

    # Score
    if "anomaly_score" in frame.columns:

        frame["robust_score"] = pd.to_numeric(
            frame["anomaly_score"],
            errors="coerce",
        )

    else:

        raise RuntimeError(
            "Robust anomaly results do not contain "
            "'anomaly_score'."
        )

    return frame


def normalize_ml_columns(
    df: pd.DataFrame,
) -> pd.DataFrame:

    """
    Normalize Isolation Forest output.
    """

    frame = df.copy()

    validate_columns(
        frame,
        {
            "coordinate_id",
            "status",
            "ml_prediction",
            "decision_function",
            "ml_anomaly_score",
        },
        "isolation_forest_anomaly_results.csv",
    )

    # Latitude
    if "latitude_3" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["latitude_3"],
            errors="coerce",
        )

    elif "lat3" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["lat3"],
            errors="coerce",
        )

    elif "latitude" in frame.columns:

        frame["latitude"] = pd.to_numeric(
            frame["latitude"],
            errors="coerce",
        )

    else:

        raise RuntimeError(
            "ML anomaly results do not contain "
            "a recognizable latitude column."
        )

    # Longitude
    if "longitude_3" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["longitude_3"],
            errors="coerce",
        )

    elif "lon3" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["lon3"],
            errors="coerce",
        )

    elif "longitude" in frame.columns:

        frame["longitude"] = pd.to_numeric(
            frame["longitude"],
            errors="coerce",
        )

    else:

        raise RuntimeError(
            "ML anomaly results do not contain "
            "a recognizable longitude column."
        )

    frame["ml_status"] = (
        frame["status"]
        .astype(str)
    )

    return frame


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print("COMBINED FIRMS ANOMALY DECISION")
    print("=" * 72)

    print(
        "Rule: ROBUST ANOMALY OR ML ANOMALY"
    )

    # ---------------------------------------------------------------
    # Input checks
    # ---------------------------------------------------------------

    if not ROBUST_RESULTS_FILE.exists():

        raise RuntimeError(
            "Robust anomaly results not found:\n"
            f"{ROBUST_RESULTS_FILE}"
        )

    if not ML_RESULTS_FILE.exists():

        raise RuntimeError(
            "Isolation Forest results not found:\n"
            f"{ML_RESULTS_FILE}"
        )

    # ---------------------------------------------------------------
    # Load robust detector
    # ---------------------------------------------------------------

    print(
        "\nLoading robust detector results..."
    )

    robust_raw = pd.read_csv(
        ROBUST_RESULTS_FILE
    )

    print(
        f"Robust rows : "
        f"{len(robust_raw):,}"
    )

    robust = normalize_robust_columns(
        robust_raw
    )

    # ---------------------------------------------------------------
    # Load ML detector
    # ---------------------------------------------------------------

    print(
        "Loading Isolation Forest results..."
    )

    ml_raw = pd.read_csv(
        ML_RESULTS_FILE
    )

    print(
        f"ML rows     : "
        f"{len(ml_raw):,}"
    )

    ml = normalize_ml_columns(
        ml_raw
    )

    # ---------------------------------------------------------------
    # Uniqueness checks
    # ---------------------------------------------------------------

    if robust[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Robust results contain duplicate coordinates."
        )

    if ml[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Isolation Forest results contain duplicate coordinates."
        )

    # ---------------------------------------------------------------
    # Coordinate-set validation
    # ---------------------------------------------------------------

    robust_ids = set(
        robust[
            "coordinate_id"
        ].astype(str)
    )

    ml_ids = set(
        ml[
            "coordinate_id"
        ].astype(str)
    )

    if robust_ids != ml_ids:

        missing_in_ml = (
            robust_ids
            - ml_ids
        )

        missing_in_robust = (
            ml_ids
            - robust_ids
        )

        raise RuntimeError(
            "Coordinate sets differ between detectors.\n"
            f"Missing in ML     : "
            f"{len(missing_in_ml)}\n"
            f"Missing in robust : "
            f"{len(missing_in_robust)}"
        )

    if len(robust) != len(ml):

        raise RuntimeError(
            "Detector row counts differ.\n"
            f"Robust={len(robust)}, "
            f"ML={len(ml)}"
        )

    # ---------------------------------------------------------------
    # Select ML columns
    # ---------------------------------------------------------------

    ml_subset = ml[
        [
            "coordinate_id",
            "latitude",
            "longitude",
            "ml_status",
            "ml_prediction",
            "decision_function",
            "ml_anomaly_score",
        ]
    ].copy()

    # ---------------------------------------------------------------
    # Merge
    # ---------------------------------------------------------------

    combined = robust[
        [
            "coordinate_id",
            "latitude",
            "longitude",
            "robust_status",
            "robust_severity",
            "robust_score",
        ]
    ].merge(
        ml_subset,
        on=[
            "coordinate_id",
        ],
        how="left",
        validate="one_to_one",
        sort=False,
        suffixes=(
            "_robust",
            "_ml",
        ),
    )

    # ---------------------------------------------------------------
    # Coordinate consistency
    # ---------------------------------------------------------------

    latitude_mismatch = (
        (
            combined[
                "latitude_robust"
            ]
            .astype(float)
            -
            combined[
                "latitude_ml"
            ]
            .astype(float)
        )
        .abs()
        > 0.000001
    )

    longitude_mismatch = (
        (
            combined[
                "longitude_robust"
            ]
            .astype(float)
            -
            combined[
                "longitude_ml"
            ].astype(float)
        )
        .abs()
        > 0.000001
    )

    if (
        latitude_mismatch
        | longitude_mismatch
    ).any():

        raise RuntimeError(
            "Latitude/longitude mismatch detected "
            "between robust and ML outputs."
        )

    # Use robust coordinates as canonical.
    combined["latitude"] = combined[
        "latitude_robust"
    ]

    combined["longitude"] = combined[
        "longitude_robust"
    ]

    combined = combined.drop(
        columns=[
            "latitude_robust",
            "longitude_robust",
            "latitude_ml",
            "longitude_ml",
        ]
    )

    # ---------------------------------------------------------------
    # Detector flags
    # ---------------------------------------------------------------

    combined[
        "robust_anomaly"
    ] = (
        combined[
            "robust_status"
        ]
        .eq("ANOMALY")
    )

    combined[
        "ml_anomaly"
    ] = (
        combined[
            "ml_status"
        ]
        .eq("ANOMALY")
    )

    combined[
        "is_new_location"
    ] = (
        combined[
            "robust_status"
        ]
        .eq("NEW_LOCATION")
    )

    # ---------------------------------------------------------------
    # Final anomaly decision
    # ---------------------------------------------------------------

    combined[
        "final_anomaly"
    ] = (
        ~combined[
            "is_new_location"
        ]
        &
        (
            combined[
                "robust_anomaly"
            ]
            |
            combined[
                "ml_anomaly"
            ]
        )
    )

    # ---------------------------------------------------------------
    # Final status
    # ---------------------------------------------------------------

    combined[
        "final_status"
    ] = "NORMAL"

    combined.loc[
        combined[
            "is_new_location"
        ],
        "final_status",
    ] = "NEW_LOCATION"

    combined.loc[
        combined[
            "final_anomaly"
        ],
        "final_status",
    ] = "ANOMALY"

    # ---------------------------------------------------------------
    # Final severity
    # ---------------------------------------------------------------

    combined[
        "final_severity"
    ] = "NORMAL"

    # Robust anomaly severity is preserved.
    robust_mask = (
        combined[
            "robust_anomaly"
        ]
        &
        ~combined[
            "is_new_location"
        ]
    )

    combined.loc[
        robust_mask,
        "final_severity",
    ] = combined.loc[
        robust_mask,
        "robust_severity",
    ].astype(str)

    # ML-only anomalies receive MEDIUM for this demo.
    ml_only_mask = (
        combined[
            "ml_anomaly"
        ]
        &
        ~combined[
            "robust_anomaly"
        ]
        &
        ~combined[
            "is_new_location"
        ]
    )

    combined.loc[
        ml_only_mask,
        "final_severity",
    ] = "MEDIUM"

    combined.loc[
        combined[
            "is_new_location"
        ],
        "final_severity",
    ] = "NEW_LOCATION"

    # ---------------------------------------------------------------
    # Decision reason
    # ---------------------------------------------------------------

    combined[
        "anomaly_reason"
    ] = "NONE"

    both_mask = (
        combined[
            "robust_anomaly"
        ]
        &
        combined[
            "ml_anomaly"
        ]
        &
        ~combined[
            "is_new_location"
        ]
    )

    robust_only_mask = (
        combined[
            "robust_anomaly"
        ]
        &
        ~combined[
            "ml_anomaly"
        ]
        &
        ~combined[
            "is_new_location"
        ]
    )

    ml_only_mask = (
        combined[
            "ml_anomaly"
        ]
        &
        ~combined[
            "robust_anomaly"
        ]
        &
        ~combined[
            "is_new_location"
        ]
    )

    combined.loc[
        both_mask,
        "anomaly_reason",
    ] = "ROBUST_AND_ML"

    combined.loc[
        robust_only_mask,
        "anomaly_reason",
    ] = "ROBUST_ONLY"

    combined.loc[
        ml_only_mask,
        "anomaly_reason",
    ] = "ML_ONLY"

    combined.loc[
        combined[
            "is_new_location"
        ],
        "anomaly_reason",
    ] = "NEW_LOCATION"

    # ---------------------------------------------------------------
    # Display score
    # ---------------------------------------------------------------

    combined[
        "combined_score"
    ] = pd.to_numeric(
        combined[
            "robust_score"
        ],
        errors="coerce",
    )

    combined.loc[
        ml_only_mask,
        "combined_score",
    ] = pd.to_numeric(
        combined.loc[
            ml_only_mask,
            "ml_anomaly_score",
        ],
        errors="coerce",
    )

    # ---------------------------------------------------------------
    # Final feature ordering
    # ---------------------------------------------------------------

    output_columns = [
        "coordinate_id",
        "latitude",
        "longitude",
        "robust_status",
        "robust_severity",
        "robust_score",
        "ml_status",
        "ml_prediction",
        "decision_function",
        "ml_anomaly_score",
        "robust_anomaly",
        "ml_anomaly",
        "is_new_location",
        "final_anomaly",
        "final_status",
        "final_severity",
        "anomaly_reason",
        "combined_score",
    ]

    combined = combined[
        output_columns
    ]

    # ---------------------------------------------------------------
    # Summary counts
    # ---------------------------------------------------------------

    total = len(
        combined
    )

    robust_anomalies = int(
        combined[
            "robust_anomaly"
        ].sum()
    )

    ml_anomalies = int(
        combined[
            "ml_anomaly"
        ].sum()
    )

    both_anomalies = int(
        both_mask.sum()
    )

    robust_only = int(
        robust_only_mask.sum()
    )

    ml_only = int(
        ml_only_mask.sum()
    )

    final_anomalies = int(
        combined[
            "final_status"
        ]
        .eq("ANOMALY")
        .sum()
    )

    normal = int(
        combined[
            "final_status"
        ]
        .eq("NORMAL")
        .sum()
    )

    new_locations = int(
        combined[
            "final_status"
        ]
        .eq("NEW_LOCATION")
        .sum()
    )

    high = int(
        combined[
            "final_severity"
        ]
        .eq("HIGH")
        .sum()
    )

    medium = int(
        combined[
            "final_severity"
        ]
        .eq("MEDIUM")
        .sum()
    )

    low = int(
        combined[
            "final_severity"
        ]
        .eq("LOW")
        .sum()
    )

    summary = pd.DataFrame(
        [
            {
                "total_coordinates":
                    total,
                "robust_anomalies":
                    robust_anomalies,
                "ml_anomalies":
                    ml_anomalies,
                "both_robust_and_ml":
                    both_anomalies,
                "robust_only":
                    robust_only,
                "ml_only":
                    ml_only,
                "final_anomalies":
                    final_anomalies,
                "normal":
                    normal,
                "new_locations":
                    new_locations,
                "high":
                    high,
                "medium":
                    medium,
                "low":
                    low,
                "final_anomaly_rate":
                    (
                        final_anomalies
                        / total
                        if total
                        else 0.0
                    ),
                "known_coordinate_anomaly_rate":
                    (
                        final_anomalies
                        / (
                            total
                            - new_locations
                        )
                        if (
                            total
                            - new_locations
                        )
                        else 0.0
                    ),
            }
        ]
    )

    # ---------------------------------------------------------------
    # Save
    # ---------------------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    combined.to_csv(
        RESULT_FILE,
        index=False,
    )

    summary.to_csv(
        SUMMARY_FILE,
        index=False,
    )

    # ---------------------------------------------------------------
    # Console output
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "COMBINED ANOMALY DECISION COMPLETE"
    )

    print(
        "=" * 72
    )

    print(
        f"Total coordinates       : "
        f"{total:,}"
    )

    print(
        f"Robust anomalies        : "
        f"{robust_anomalies:,}"
    )

    print(
        f"ML anomalies            : "
        f"{ml_anomalies:,}"
    )

    print(
        f"Both detectors          : "
        f"{both_anomalies:,}"
    )

    print(
        f"Robust only             : "
        f"{robust_only:,}"
    )

    print(
        f"ML only                 : "
        f"{ml_only:,}"
    )

    print(
        f"Final anomalies         : "
        f"{final_anomalies:,}"
    )

    print(
        f"Final normal            : "
        f"{normal:,}"
    )

    print(
        f"New locations           : "
        f"{new_locations:,}"
    )

    print(
        f"HIGH                    : "
        f"{high:,}"
    )

    print(
        f"MEDIUM                  : "
        f"{medium:,}"
    )

    print(
        f"LOW                     : "
        f"{low:,}"
    )

    print(
        f"Final anomaly rate      : "
        f"{final_anomalies / total:.4f}"
        if total
        else
        "Final anomaly rate      : 0.0000"
    )

    print(
        f"\nCombined results        : "
        f"{RESULT_FILE}"
    )

    print(
        f"Combined summary        : "
        f"{SUMMARY_FILE}"
    )

    print(
        "\nDecision rule:"
    )

    print(
        "  FINAL ANOMALY = "
        "ROBUST ANOMALY OR ML ANOMALY"
    )

    print(
        "  NEW_LOCATION remains separate."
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