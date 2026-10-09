import os
import numpy as np
import pandas as pd


INPUT_CSV = r"data\output\firms\fusion\fused_thermal_results_landcover.csv"
BASELINE_CSV = r"data\processed\firms\anomaly\baseline_daily.csv"

OUTPUT_CSV = r"data\output\firms\fusion\fused_thermal_results_final.csv"
SUMMARY_CSV = r"data\output\firms\fusion\final_classification_summary.csv"

PERSISTENCE_DAYS_THRESHOLD = 5

CLASS_INDUSTRIAL_EVENT = "industrial_event"
CLASS_INDUSTRIAL_PERSISTENT = "industrial_persistent"
CLASS_WILDFIRE = "wildfire"
CLASS_AGRICULTURAL = "agricultural_burning"
CLASS_UNCERTAIN = "uncertain"
CLASS_OTHER = "other_source"


def normalize_text(series):
    return (
        series
        .fillna("")
        .astype(str)
        .str.strip()
        .str.lower()
    )


def main():

    print("=" * 80)
    print("FINAL APPLICATION SOURCE CLASSIFICATION")
    print("=" * 80)

    # ------------------------------------------------------------------
    # 1. Validate inputs
    # ------------------------------------------------------------------
    print("\n[1/6] Validating inputs...")

    if not os.path.exists(INPUT_CSV):
        raise FileNotFoundError(INPUT_CSV)

    if not os.path.exists(BASELINE_CSV):
        raise FileNotFoundError(BASELINE_CSV)

    fused = pd.read_csv(INPUT_CSV)
    baseline = pd.read_csv(BASELINE_CSV)

    required_fused = [
        "coordinate_id",
        "latitude",
        "longitude",
        "classification_majority_class",
        "vegetation_fraction",
        "land_source_fraction",
        "mean_ensemble_probability",
        "mean_vote_confidence",
        "fusion_status",
        "fusion_severity",
        "industry_match",
        "nearest_industry_distance_m",
        "nearest_facility_name",
        "anomaly_evidence",
        "new_location",
        "landcover_class_name",
        "landcover_status",
        "fusion_evidence_score",
        "fusion_priority",
    ]

    required_baseline = [
        "coordinate_id",
        "date",
        "fire_count",
    ]

    missing_fused = [
        c for c in required_fused
        if c not in fused.columns
    ]

    missing_baseline = [
        c for c in required_baseline
        if c not in baseline.columns
    ]

    if missing_fused:
        raise ValueError(f"Missing fused columns: {missing_fused}")

    if missing_baseline:
        raise ValueError(
            f"Missing baseline columns: {missing_baseline}"
        )

    print(f"Fused rows       : {len(fused)}")
    print(f"Baseline rows    : {len(baseline)}")

    # ------------------------------------------------------------------
    # 2. Build persistence context
    # ------------------------------------------------------------------
    print("\n[2/6] Building historical persistence context...")

    baseline["fire_count"] = pd.to_numeric(
        baseline["fire_count"],
        errors="coerce",
    ).fillna(0.0)

    baseline["date"] = pd.to_datetime(
        baseline["date"],
        errors="coerce",
    )

    persistence = (
        baseline
        .groupby("coordinate_id", as_index=False)
        .agg(
            historical_active_days=(
                "fire_count",
                lambda x: int((x > 0).sum()),
            ),
            historical_fire_count=(
                "fire_count",
                "sum",
            ),
            baseline_days=(
                "date",
                "nunique",
            ),
        )
    )

    persistence["persistence_ratio"] = (
        persistence["historical_active_days"]
        / persistence["baseline_days"].replace(0, np.nan)
    ).fillna(0.0)

    persistence["persistent_source"] = (
        persistence["historical_active_days"]
        >= PERSISTENCE_DAYS_THRESHOLD
    )

    print(
        f"Unique historical coordinates : "
        f"{persistence['coordinate_id'].nunique()}"
    )

    print(
        f"Persistence threshold          : "
        f"{PERSISTENCE_DAYS_THRESHOLD} active days"
    )

    # ------------------------------------------------------------------
    # 3. Merge persistence context
    # ------------------------------------------------------------------
    print("\n[3/6] Merging historical context...")

    df = fused.merge(
        persistence,
        on="coordinate_id",
        how="left",
        validate="one_to_one",
    )

    df["historical_active_days"] = (
        pd.to_numeric(
            df["historical_active_days"],
            errors="coerce",
        )
        .fillna(0)
        .astype(int)
    )

    df["historical_fire_count"] = (
        pd.to_numeric(
            df["historical_fire_count"],
            errors="coerce",
        )
        .fillna(0.0)
    )

    df["baseline_days"] = (
        pd.to_numeric(
            df["baseline_days"],
            errors="coerce",
        )
        .fillna(0)
        .astype(int)
    )

    df["persistence_ratio"] = (
        pd.to_numeric(
            df["persistence_ratio"],
            errors="coerce",
        )
        .fillna(0.0)
    )

    df["persistent_source"] = (
        df["historical_active_days"]
        >= PERSISTENCE_DAYS_THRESHOLD
    )

    # ------------------------------------------------------------------
    # 4. Prepare rule-engine context
    # ------------------------------------------------------------------
    print("\n[4/6] Preparing classification context...")

    df["helper_landcover"] = normalize_text(
        df["landcover_class_name"]
    )

    df["helper_fusion_status"] = normalize_text(
        df["fusion_status"]
    )

    df["helper_severity"] = normalize_text(
        df["fusion_severity"]
    )

    df["helper_industry_match"] = (
        df["industry_match"]
        .fillna(False)
        .astype(bool)
    )

    df["helper_new_location"] = (
        df["new_location"]
        .fillna(False)
        .astype(bool)
    )

    df["mean_vote_confidence"] = pd.to_numeric(
        df["mean_vote_confidence"],
        errors="coerce",
    ).fillna(0.0)

    df["mean_ensemble_probability"] = pd.to_numeric(
        df["mean_ensemble_probability"],
        errors="coerce",
    ).fillna(0.0)

    df["helper_current_anomaly"] = (
        df["helper_fusion_status"] == "anomaly"
    )

    natural_landcover = {
        "tree cover",
        "shrubland",
        "grassland",
        "moss and lichen",
        "herbaceous wetland",
    }

    agricultural_landcover = {
        "cropland",
    }

    non_thermal_landcover = {
        "permanent water bodies",
        "snow and ice",
    }

    # ------------------------------------------------------------------
    # 5. Apply deterministic rules
    # ------------------------------------------------------------------
    print("\n[5/6] Applying application classification rules...")

    final_classes = []
    methods = []
    reasons = []

    # Using direct Series access by positional index rather than relying
    # on itertuples() field-name mangling.
    for idx in range(len(df)):

        row = df.iloc[idx]

        industry = bool(row["helper_industry_match"])
        anomaly = bool(row["helper_current_anomaly"])
        persistent = bool(row["persistent_source"])
        new_location = bool(row["helper_new_location"])

        landcover = str(row["helper_landcover"])

        vote_confidence = float(
            row["mean_vote_confidence"]
        )

        historical_active_days = int(
            row["historical_active_days"]
        )

        # --------------------------------------------------------------
        # RULE 1 — INDUSTRIAL
        # --------------------------------------------------------------
        if industry:

            if persistent and anomaly:
                label = CLASS_INDUSTRIAL_PERSISTENT
                method = "RULE_ENGINE"
                reason = (
                    "Thermal activity is associated with a known "
                    "industrial facility within 375 m and has "
                    f"historical activity on {historical_active_days} "
                    "baseline days."
                )

            elif anomaly:
                label = CLASS_INDUSTRIAL_EVENT
                method = "RULE_ENGINE"
                reason = (
                    "Current anomalous thermal activity detected "
                    "within 375 m of a known industrial facility."
                )

            elif persistent:
                label = CLASS_INDUSTRIAL_PERSISTENT
                method = "RULE_ENGINE"
                reason = (
                    "Repeated historical thermal activity is "
                    "associated with a known industrial facility "
                    "within 375 m."
                )

            else:
                label = CLASS_INDUSTRIAL_EVENT
                method = "RULE_ENGINE"
                reason = (
                    "Thermal detection is spatially associated "
                    "with a known industrial facility within 375 m."
                )

        # --------------------------------------------------------------
        # RULE 2 — NEW LOCATION
        # --------------------------------------------------------------
        elif new_location:
            label = CLASS_UNCERTAIN
            method = "RULE_ENGINE"
            reason = (
                "Current thermal location has no 30-day historical "
                "baseline, so source attribution is uncertain."
            )

        # --------------------------------------------------------------
        # RULE 3 — WILDFIRE
        # --------------------------------------------------------------
        elif anomaly and landcover in natural_landcover:
            label = CLASS_WILDFIRE
            method = "RULE_ENGINE"
            reason = (
                "Current anomalous thermal activity occurs in "
                "natural-vegetation land cover with no nearby "
                "industrial facility."
            )

        # --------------------------------------------------------------
        # RULE 4 — AGRICULTURAL BURNING
        # --------------------------------------------------------------
        elif anomaly and landcover in agricultural_landcover:
            label = CLASS_AGRICULTURAL
            method = "RULE_ENGINE"
            reason = (
                "Current anomalous thermal activity occurs on "
                "cropland and is not associated with a nearby "
                "industrial facility."
            )

        # --------------------------------------------------------------
        # RULE 5 — UNCERTAIN
        # --------------------------------------------------------------
        elif (
            vote_confidence < 0.65
            or (
                landcover in non_thermal_landcover
                and anomaly
            )
        ):
            label = CLASS_UNCERTAIN
            method = "RULE_ENGINE"
            reason = (
                "Available ML and geospatial context is "
                "insufficient or conflicting for confident "
                "source attribution."
            )

        # --------------------------------------------------------------
        # RULE 6 — FALLBACK
        # --------------------------------------------------------------
        else:
            label = CLASS_OTHER
            method = "RULE_ENGINE"
            reason = (
                "Thermal activity does not satisfy the stronger "
                "industrial, wildfire, or agricultural-burning rules."
            )

        final_classes.append(label)
        methods.append(method)
        reasons.append(reason)

    df["final_classification"] = final_classes
    df["classification_method"] = methods
    df["classification_reason"] = reasons

    # Remove rule-engine helper columns.
    df.drop(
        columns=[
            "helper_landcover",
            "helper_fusion_status",
            "helper_severity",
            "helper_industry_match",
            "helper_new_location",
            "helper_current_anomaly",
        ],
        inplace=True,
        errors="ignore",
    )

    # ------------------------------------------------------------------
    # 6. Save final application dataset
    # ------------------------------------------------------------------
    print("\n[6/6] Saving final application dataset...")

    os.makedirs(
        os.path.dirname(OUTPUT_CSV),
        exist_ok=True,
    )

    df.to_csv(
        OUTPUT_CSV,
        index=False,
    )

    distribution = (
        df["final_classification"]
        .value_counts()
        .rename_axis("final_classification")
        .reset_index(name="coordinate_count")
    )

    summary_rows = [
        {
            "metric": "total_coordinates",
            "value": len(df),
        },
        {
            "metric": CLASS_INDUSTRIAL_EVENT,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_INDUSTRIAL_EVENT
                ).sum()
            ),
        },
        {
            "metric": CLASS_INDUSTRIAL_PERSISTENT,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_INDUSTRIAL_PERSISTENT
                ).sum()
            ),
        },
        {
            "metric": CLASS_WILDFIRE,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_WILDFIRE
                ).sum()
            ),
        },
        {
            "metric": CLASS_AGRICULTURAL,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_AGRICULTURAL
                ).sum()
            ),
        },
        {
            "metric": CLASS_UNCERTAIN,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_UNCERTAIN
                ).sum()
            ),
        },
        {
            "metric": CLASS_OTHER,
            "value": int(
                (
                    df["final_classification"]
                    == CLASS_OTHER
                ).sum()
            ),
        },
        {
            "metric": "persistent_source_coordinates",
            "value": int(
                df["persistent_source"].sum()
            ),
        },
        {
            "metric": "persistence_threshold_days",
            "value": PERSISTENCE_DAYS_THRESHOLD,
        },
    ]

    summary = pd.DataFrame(summary_rows)

    with open(
        SUMMARY_CSV,
        "w",
        encoding="utf-8",
        newline="",
    ) as f:

        summary.to_csv(
            f,
            index=False,
        )

        f.write("\nFINAL_CLASSIFICATION_DISTRIBUTION\n")

        distribution.to_csv(
            f,
            index=False,
        )

    print("\n" + "=" * 80)
    print("FINAL SOURCE CLASSIFICATION COMPLETE")
    print("=" * 80)

    print(f"Coordinates processed : {len(df)}")
    print(
        "Persistent coordinates : "
        f"{int(df['persistent_source'].sum())}"
    )

    print("\nFinal classification:")
    print(distribution.to_string(index=False))

    print("\nOutputs:")
    print(os.path.abspath(OUTPUT_CSV))
    print(os.path.abspath(SUMMARY_CSV))


if __name__ == "__main__":
    main()
