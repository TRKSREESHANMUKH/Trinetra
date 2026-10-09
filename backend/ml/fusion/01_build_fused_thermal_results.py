from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

CLASSIFICATION_PATH = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "classification"
    / "classification_results.csv"
)

ANOMALY_PATH = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
    / "combined_anomaly_results.csv"
)

INDUSTRY_PATH = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
    / "industry_matches.csv"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "fusion"
)

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

OUTPUT_PATH = (
    OUTPUT_DIR
    / "fused_thermal_results.csv"
)

SUMMARY_PATH = (
    OUTPUT_DIR
    / "fused_thermal_summary.csv"
)


# ============================================================
# CONFIG
# ============================================================

HIGH_THRESHOLD = 5.0
MEDIUM_THRESHOLD = 3.0

INDUSTRY_RADIUS_M = 375.0


# ============================================================
# HELPERS
# ============================================================

def require_file(path: Path, label: str) -> None:
    if not path.exists():
        raise FileNotFoundError(
            f"{label} not found:\n{path}"
        )

    if path.stat().st_size == 0:
        raise RuntimeError(
            f"{label} is empty:\n{path}"
        )


def require_columns(
    df: pd.DataFrame,
    columns: list[str],
    label: str,
) -> None:

    missing = [
        column
        for column in columns
        if column not in df.columns
    ]

    if missing:
        raise ValueError(
            f"{label} missing required columns:\n"
            + "\n".join(
                f"  - {column}"
                for column in missing
            )
        )


def first_existing(
    df: pd.DataFrame,
    candidates: list[str],
) -> str | None:

    for column in candidates:
        if column in df.columns:
            return column

    return None


def numeric(
    series: pd.Series,
) -> pd.Series:

    return pd.to_numeric(
        series,
        errors="coerce",
    )


def find_anomaly_score_column(
    df: pd.DataFrame,
) -> str | None:
    """
    Dynamically locate the anomaly score column.

    Preference order:
        final anomaly score
        robust anomaly score
        generic anomaly score
        robust score
        final score
        generic score

    This prevents the fusion layer from depending on one exact
    column name.
    """

    exact_candidates = [
        "final_anomaly_score",
        "robust_anomaly_score",
        "anomaly_score",
        "final_score",
        "robust_score",
        "anomaly_score_value",
        "score",
    ]

    exact = first_existing(
        df,
        exact_candidates,
    )

    if exact is not None:
        return exact

    # Dynamic fallback.
    score_candidates: list[tuple[int, str]] = []

    for column in df.columns:

        name = str(column).lower()

        if "score" not in name:
            continue

        # Avoid selecting probability columns.
        if (
            "probability" in name
            or "confidence" in name
            or "vote" in name
        ):
            continue

        priority = 100

        if "final" in name:
            priority -= 40

        if "anomaly" in name:
            priority -= 30

        if "robust" in name:
            priority -= 20

        if "ml" in name:
            priority -= 10

        score_candidates.append(
            (
                priority,
                column,
            )
        )

    if not score_candidates:
        return None

    score_candidates.sort(
        key=lambda item: (
            item[0],
            item[1],
        )
    )

    return score_candidates[0][1]


def derive_severity(
    score: float,
) -> str:

    if pd.isna(score):
        return "NORMAL"

    if score >= HIGH_THRESHOLD:
        return "HIGH"

    if score >= MEDIUM_THRESHOLD:
        return "MEDIUM"

    return "NORMAL"


# ============================================================
# MAIN
# ============================================================

def main() -> None:

    print("=" * 80)
    print("FIRMS CLASSIFICATION + ANOMALY FUSION")
    print("=" * 80)

    # ========================================================
    # STEP 1/8
    # ========================================================

    print(
        "\n[1/8] Validating inputs..."
    )

    require_file(
        CLASSIFICATION_PATH,
        "Classification results",
    )

    require_file(
        ANOMALY_PATH,
        "Anomaly results",
    )

    require_file(
        INDUSTRY_PATH,
        "Industry matches",
    )

    # ========================================================
    # STEP 2/8
    # ========================================================

    print(
        "\n[2/8] Loading inputs..."
    )

    classification = pd.read_csv(
        CLASSIFICATION_PATH
    )

    anomaly = pd.read_csv(
        ANOMALY_PATH
    )

    industry = pd.read_csv(
        INDUSTRY_PATH
    )

    print(
        f"Classification rows : {len(classification):,}"
    )

    print(
        f"Anomaly rows         : {len(anomaly):,}"
    )

    print(
        f"Industry rows        : {len(industry):,}"
    )

    # ========================================================
    # STEP 3/8
    # ========================================================

    print(
        "\n[3/8] Validating coordinate key..."
    )

    require_columns(
        classification,
        [
            "coordinate_id",
            "latitude",
            "longitude",
            "classifier_class",
            "source_category",
            "ensemble_votes",
            "ensemble_vote_confidence",
            "ensemble_probability",
        ],
        "Classification results",
    )

    require_columns(
        anomaly,
        [
            "coordinate_id",
        ],
        "Anomaly results",
    )

    require_columns(
        industry,
        [
            "coordinate_id",
        ],
        "Industry matches",
    )

    print(
        "coordinate_id validated."
    )

    # ========================================================
    # STEP 4/8
    # ========================================================

    print(
        "\n[4/8] Aggregating classification by coordinate..."
    )

    classification["classifier_class"] = numeric(
        classification["classifier_class"]
    )

    classification["ensemble_votes"] = numeric(
        classification["ensemble_votes"]
    )

    classification[
        "ensemble_vote_confidence"
    ] = numeric(
        classification[
            "ensemble_vote_confidence"
        ]
    )

    classification[
        "ensemble_probability"
    ] = numeric(
        classification[
            "ensemble_probability"
        ]
    )

    classification["latitude"] = numeric(
        classification["latitude"]
    )

    classification["longitude"] = numeric(
        classification["longitude"]
    )

    coordinate_records: list[
        dict[str, Any]
    ] = []

    for coordinate_id, group in classification.groupby(
        "coordinate_id",
        dropna=False,
    ):

        counts = (
            group[
                "classifier_class"
            ]
            .value_counts()
        )

        majority_class = (
            int(counts.idxmax())
            if len(counts)
            else -1
        )

        vegetation_count = int(
            (
                group["classifier_class"]
                == 0
            ).sum()
        )

        land_source_count = int(
            (
                group["source_category"]
                == "STATISTICAL_LAND_SOURCE"
            ).sum()
        )

        total = len(group)

        coordinate_records.append(
            {
                "coordinate_id": coordinate_id,

                "latitude": group[
                    "latitude"
                ].mean(),

                "longitude": group[
                    "longitude"
                ].mean(),

                "classification_observation_count": (
                    total
                ),

                "classification_majority_class": (
                    majority_class
                ),

                "vegetation_observation_count": (
                    vegetation_count
                ),

                "land_source_observation_count": (
                    land_source_count
                ),

                "vegetation_fraction": (
                    vegetation_count / total
                    if total
                    else 0.0
                ),

                "land_source_fraction": (
                    land_source_count / total
                    if total
                    else 0.0
                ),

                "mean_ensemble_probability": (
                    group[
                        "ensemble_probability"
                    ].mean()
                ),

                "mean_vote_confidence": (
                    group[
                        "ensemble_vote_confidence"
                    ].mean()
                ),
            }
        )

    classification_coord = pd.DataFrame(
        coordinate_records
    )

    print(
        f"Unique classification coordinates: "
        f"{len(classification_coord):,}"
    )

    # ========================================================
    # STEP 5/8
    # ========================================================

    print(
        "\n[5/8] Preparing anomaly signal..."
    )

    status_column = first_existing(
        anomaly,
        [
            "final_status",
            "anomaly_status",
            "status",
        ],
    )

    if status_column is None:
        raise ValueError(
            "Could not find anomaly status column.\n"
            f"Columns: {list(anomaly.columns)}"
        )

    score_column = find_anomaly_score_column(
        anomaly
    )

    print(
        f"Status column : {status_column}"
    )

    print(
        f"Score column  : "
        f"{score_column if score_column else 'NOT FOUND'}"
    )

    # Print score-like columns so future debugging is easy.
    score_like = [
        column
        for column in anomaly.columns
        if "score" in str(column).lower()
    ]

    print(
        "Score-like columns:"
    )

    if score_like:
        for column in score_like:
            print(
                f"  - {column}"
            )
    else:
        print(
            "  None"
        )

    anomaly["fusion_status"] = (
        anomaly[
            status_column
        ]
        .astype(str)
        .str.upper()
    )

    if score_column is not None:

        anomaly["fusion_score"] = numeric(
            anomaly[
                score_column
            ]
        )

        # If a score exists but is missing for a row, do not
        # invent a model score.
        anomaly["fusion_score"] = (
            anomaly["fusion_score"]
            .clip(
                lower=0.0,
                upper=10.0,
            )
        )

    else:

        # Only used as a fallback when the anomaly output does
        # not expose its numeric score at all.
        severity_column = first_existing(
            anomaly,
            [
                "severity",
                "anomaly_severity",
            ],
        )

        if severity_column is not None:

            severity = (
                anomaly[
                    severity_column
                ]
                .astype(str)
                .str.upper()
            )

            anomaly["fusion_score"] = (
                severity.map(
                    {
                        "HIGH": 7.5,
                        "MEDIUM": 4.0,
                        "NORMAL": 0.0,
                    }
                )
                .fillna(0.0)
            )

            print(
                "WARNING: using severity-derived "
                "fallback score."
            )

        else:

            anomaly["fusion_score"] = 0.0

            print(
                "WARNING: no numeric anomaly score or "
                "severity found. Anomaly contribution "
                "will use status only."
            )

    anomaly["fusion_severity"] = (
        anomaly[
            "fusion_score"
        ].apply(
            derive_severity
        )
    )

    # One row per coordinate.
    anomaly_coord = (
        anomaly
        .sort_values(
            [
                "fusion_score",
            ],
            ascending=False,
        )
        .drop_duplicates(
            subset=[
                "coordinate_id",
            ],
            keep="first",
        )
        [
            [
                "coordinate_id",
                "fusion_status",
                "fusion_score",
                "fusion_severity",
            ]
        ]
    )

    print(
        f"Unique anomaly coordinates: "
        f"{len(anomaly_coord):,}"
    )

    # ========================================================
    # STEP 6/8
    # ========================================================

    print(
        "\n[6/8] Preparing industry proximity..."
    )

    distance_column = first_existing(
        industry,
        [
            "distance_m",
            "distance_meters",
            "distance",
        ],
    )

    facility_column = first_existing(
        industry,
        [
            "facility_name",
            "industry_name",
            "name",
            "matched_facility_name",
        ],
    )

    if distance_column is not None:

        industry["_distance_m"] = numeric(
            industry[
                distance_column
            ]
        )

    else:

        industry["_distance_m"] = np.nan

    industry["_matched"] = (
        industry[
            "_distance_m"
        ]
        <= INDUSTRY_RADIUS_M
    )

    industry = industry.sort_values(
        [
            "coordinate_id",
            "_distance_m",
        ],
        ascending=[
            True,
            True,
        ],
        na_position="last",
    )

    industry_records: list[
        dict[str, Any]
    ] = []

    for coordinate_id, group in industry.groupby(
        "coordinate_id",
        dropna=False,
    ):

        matches = group.loc[
            group["_matched"]
        ]

        nearest_distance = np.nan
        nearest_facility = None

        if not matches.empty:

            nearest_distance = matches[
                "_distance_m"
            ].min()

            nearest = matches.iloc[0]

            if facility_column is not None:

                nearest_facility = str(
                    nearest[
                        facility_column
                    ]
                )

        industry_records.append(
            {
                "coordinate_id": coordinate_id,

                "industry_match": (
                    not matches.empty
                ),

                "industry_match_count": (
                    int(len(matches))
                ),

                "nearest_industry_distance_m": (
                    nearest_distance
                ),

                "nearest_facility_name": (
                    nearest_facility
                ),
            }
        )

    industry_coord = pd.DataFrame(
        industry_records
    )

    print(
        f"Industry context coordinates: "
        f"{len(industry_coord):,}"
    )

    # ========================================================
    # STEP 7/8
    # ========================================================

    print(
        "\n[7/8] Building fused intelligence..."
    )

    fused = classification_coord.merge(
        anomaly_coord,
        on="coordinate_id",
        how="left",
    )

    fused = fused.merge(
        industry_coord,
        on="coordinate_id",
        how="left",
    )

    fused["fusion_status"] = (
        fused["fusion_status"]
        .fillna("NOT_ANOMALY")
        .astype(str)
        .str.upper()
    )

    fused["fusion_score"] = numeric(
        fused["fusion_score"]
    ).fillna(0.0)

    fused["fusion_severity"] = (
        fused["fusion_severity"]
        .fillna("NORMAL")
        .astype(str)
        .str.upper()
    )

    fused["industry_match"] = (
        fused["industry_match"]
        .fillna(False)
        .astype(bool)
    )

    fused["industry_match_count"] = (
        fused["industry_match_count"]
        .fillna(0)
        .astype(int)
    )

    fused[
        "nearest_industry_distance_m"
    ] = numeric(
        fused[
            "nearest_industry_distance_m"
        ]
    )

    fused["anomaly_evidence"] = (
        fused["fusion_status"]
        == "ANOMALY"
    )

    fused["new_location"] = (
        fused["fusion_status"]
        == "NEW_LOCATION"
    )

    fused["land_source_evidence"] = (
        fused["land_source_fraction"]
        >= 0.50
    )

    fused["vegetation_evidence"] = (
        fused["vegetation_fraction"]
        >= 0.50
    )

    # --------------------------------------------------------
    # Evidence score
    #
    # 50 points anomaly
    # 20 points land source
    # 20 points industry proximity
    # 10 points classifier confidence
    #
    # This is NOT a calibrated probability.
    # --------------------------------------------------------

    anomaly_component = (
        fused[
            "fusion_score"
        ]
        .clip(
            0.0,
            10.0,
        )
        / 10.0
        * 50.0
    )

    land_source_component = (
        fused[
            "land_source_fraction"
        ]
        .clip(
            0.0,
            1.0,
        )
        * 20.0
    )

    industry_component = np.where(
        fused[
            "industry_match"
        ],
        20.0,
        0.0,
    )

    confidence_component = (
        fused[
            "mean_vote_confidence"
        ]
        .fillna(0.0)
        .clip(
            0.0,
            1.0,
        )
        * 10.0
    )

    fused[
        "fusion_evidence_score"
    ] = (
        anomaly_component
        + land_source_component
        + industry_component
        + confidence_component
    ).round(4)

    # --------------------------------------------------------
    # Explainable state
    # --------------------------------------------------------

    def fusion_state(
        row: pd.Series,
    ) -> str:

        status = row[
            "fusion_status"
        ]

        land = bool(
            row[
                "land_source_evidence"
            ]
        )

        vegetation = bool(
            row[
                "vegetation_evidence"
            ]
        )

        industry_match = bool(
            row[
                "industry_match"
            ]
        )

        if status == "NEW_LOCATION":

            if industry_match:
                return "NEW_LOCATION_NEAR_INDUSTRY"

            if land:
                return "NEW_LOCATION_LAND_SOURCE"

            return "NEW_LOCATION"

        if status == "ANOMALY":

            if (
                industry_match
                and land
            ):
                return (
                    "ANOMALY_LAND_SOURCE_NEAR_INDUSTRY"
                )

            if industry_match:
                return "ANOMALY_NEAR_INDUSTRY"

            if land:
                return "ANOMALY_LAND_SOURCE"

            if vegetation:
                return "ANOMALY_VEGETATION"

            if row[
                "fusion_severity"
            ] == "HIGH":
                return "HIGH_ANOMALY"

            return "ANOMALY"

        if industry_match:
            return "NORMAL_NEAR_INDUSTRY"

        if land:
            return "NORMAL_LAND_SOURCE"

        if vegetation:
            return "NORMAL_VEGETATION"

        return "NORMAL"

    fused["fusion_state"] = fused.apply(
        fusion_state,
        axis=1,
    )

    # --------------------------------------------------------
    # Priority
    # --------------------------------------------------------

    fused["fusion_priority"] = pd.cut(
        fused[
            "fusion_evidence_score"
        ],
        bins=[
            -np.inf,
            30.0,
            50.0,
            70.0,
            np.inf,
        ],
        labels=[
            "P4_LOW",
            "P3_MEDIUM",
            "P2_HIGH",
            "P1_CRITICAL",
        ],
        right=False,
    ).astype(str)

    # ========================================================
    # STEP 8/8
    # ========================================================

    print(
        "\n[8/8] Saving fused outputs..."
    )

    fused = fused.sort_values(
        [
            "fusion_evidence_score",
            "fusion_score",
        ],
        ascending=[
            False,
            False,
        ],
    )

    fused.to_csv(
        OUTPUT_PATH,
        index=False,
    )

    summary = (
        fused[
            "fusion_state"
        ]
        .value_counts()
        .rename_axis(
            "fusion_state"
        )
        .reset_index(
            name="coordinate_count"
        )
    )

    summary[
        "total_coordinates"
    ] = len(fused)

    summary.to_csv(
        SUMMARY_PATH,
        index=False,
    )

    # --------------------------------------------------------
    # Report
    # --------------------------------------------------------

    print(
        "\n" + "=" * 80
    )

    print(
        "FUSION COMPLETE"
    )

    print(
        "=" * 80
    )

    print(
        f"\nFused coordinates       : "
        f"{len(fused):,}"
    )

    print(
        f"Anomalous coordinates   : "
        f"{int(fused['anomaly_evidence'].sum()):,}"
    )

    print(
        f"New locations           : "
        f"{int(fused['new_location'].sum()):,}"
    )

    print(
        f"Near known industry     : "
        f"{int(fused['industry_match'].sum()):,}"
    )

    print(
        f"Land-source evidence    : "
        f"{int(fused['land_source_evidence'].sum()):,}"
    )

    print(
        f"\nMaximum anomaly score used: "
        f"{fused['fusion_score'].max():.4f}"
    )

    print(
        "\nFusion states:"
    )

    print(
        summary.to_string(
            index=False
        )
    )

    print(
        "\nTop 10 fused coordinates:"
    )

    top_columns = [
        "coordinate_id",
        "fusion_status",
        "fusion_score",
        "fusion_severity",
        "land_source_fraction",
        "industry_match",
        "nearest_industry_distance_m",
        "fusion_evidence_score",
        "fusion_state",
        "fusion_priority",
    ]

    print(
        fused[
            [
                column
                for column in top_columns
                if column in fused.columns
            ]
        ]
        .head(10)
        .to_string(
            index=False
        )
    )

    print(
        "\nOutputs:"
    )

    print(
        f"  {OUTPUT_PATH}"
    )

    print(
        f"  {SUMMARY_PATH}"
    )

    print(
        "\n" + "=" * 80
    )


if __name__ == "__main__":
    main()

