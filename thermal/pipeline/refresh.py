from __future__ import annotations

import csv
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

FINAL_OUTPUT = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "fusion"
    / "fused_thermal_results_final.csv"
)

RUN_LOG = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "fusion"
    / "refresh_run_history.csv"
)

ANOMALY_RUNNER = (
    PROJECT_ROOT
    / "pipeline"
    / "run"
    / "41_run_firms_anomaly_pipeline.py"
)

CLASSIFICATION_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "classification"
    / "infer"
    / "01_run_firms_classification.py"
)

FUSION_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "fusion"
    / "01_build_fused_thermal_results.py"
)

LANDCOVER_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "fusion"
    / "02_enrich_fused_results_with_landcover.py"
)

RULE_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "fusion"
    / "03_apply_source_classification_rules.py"
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_string() -> str:
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def run_step(name: str, script: Path) -> None:
    print("\n" + "=" * 80)
    print(name)
    print("=" * 80)
    print(f"Script: {script}")

    if not script.exists():
        raise FileNotFoundError(
            f"Required script not found: {script}"
        )

    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(PROJECT_ROOT),
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"{name} failed with exit code "
            f"{result.returncode}."
        )

    print(f"{name}: SUCCESS")


def validate_final_output() -> dict[str, object]:
    print("\n" + "=" * 80)
    print("FINAL DATASET VALIDATION")
    print("=" * 80)

    if not FINAL_OUTPUT.exists():
        raise FileNotFoundError(
            f"Final output not found: {FINAL_OUTPUT}"
        )

    df = pd.read_csv(FINAL_OUTPUT)

    required = {
        "coordinate_id",
        "latitude",
        "longitude",
        "final_classification",
        "fusion_status",
        "fusion_score",
        "fusion_priority",
        "industry_match",
        "nearest_industry_distance_m",
        "landcover_class_name",
        "landcover_status",
    }

    missing = sorted(
        required - set(df.columns)
    )

    if missing:
        raise ValueError(
            "Final dataset missing required columns: "
            + ", ".join(missing)
        )

    if df.empty:
        raise ValueError(
            "Final dataset is empty."
        )

    if df["coordinate_id"].duplicated().any():
        raise ValueError(
            "Final dataset contains duplicate coordinate IDs."
        )

    allowed_classes = {
        "industrial_event",
        "industrial_persistent",
        "wildfire",
        "agricultural_burning",
        "uncertain",
        "other_source",
    }

    actual_classes = set(
        df["final_classification"]
        .dropna()
        .astype(str)
        .str.lower()
        .unique()
    )

    invalid_classes = sorted(
        actual_classes - allowed_classes
    )

    if invalid_classes:
        raise ValueError(
            "Unsupported final classifications: "
            + ", ".join(invalid_classes)
        )

    summary = {
        "coordinates": int(len(df)),
        "anomalies": int(
            (
                df["fusion_status"]
                .astype(str)
                .str.upper()
                == "ANOMALY"
            ).sum()
        ),
        "new_locations": int(
            df["new_location"].sum()
            if "new_location" in df.columns
            else 0
        ),
        "industry_matches": int(
            df["industry_match"].fillna(False).sum()
        ),
        "landcover_available": int(
            (
                df["landcover_status"]
                .astype(str)
                .str.upper()
                == "AVAILABLE"
            ).sum()
        ),
        "last_modified_utc": datetime.fromtimestamp(
            FINAL_OUTPUT.stat().st_mtime,
            timezone.utc,
        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    print(f"Coordinates        : {summary['coordinates']}")
    print(f"Anomalies          : {summary['anomalies']}")
    print(f"New locations      : {summary['new_locations']}")
    print(f"Industry matches   : {summary['industry_matches']}")
    print(
        f"WorldCover available: "
        f"{summary['landcover_available']}"
    )

    print("\nClassification distribution:")
    print(
        df["final_classification"]
        .value_counts()
        .to_string()
    )

    return summary


def append_run_log(
    run_id: str,
    started_at: str,
    finished_at: str,
    status: str,
    message: str,
    summary: dict[str, object] | None,
) -> None:

    RUN_LOG.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    exists = RUN_LOG.exists()

    row = {
        "run_id": run_id,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "status": status,
        "message": message,
    }

    if summary:
        row.update(
            {
                f"final_{key}": value
                for key, value in summary.items()
            }
        )

    with RUN_LOG.open(
        "a",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(row.keys()),
        )

        if not exists:
            writer.writeheader()

        writer.writerow(row)


def main() -> int:

    run_id = (
        utc_now().strftime("%Y%m%dT%H%M%SZ")
        + "_"
        + uuid.uuid4().hex[:8]
    )

    started_at = utc_string()

    print("=" * 80)
    print("TRINETRA END-TO-END THERMAL REFRESH")
    print("=" * 80)
    print(f"Run ID: {run_id}")
    print(f"Started: {started_at}")

    summary = None

    try:

        # --------------------------------------------------------------
        # 1. ANOMALY PIPELINE
        # --------------------------------------------------------------
        run_step(
            "STEP 1/5 - FIRMS ANOMALY PIPELINE",
            ANOMALY_RUNNER,
        )

        # --------------------------------------------------------------
        # 2. CLASSIFICATION
        # --------------------------------------------------------------
        run_step(
            "STEP 2/5 - FIRMS SOURCE CLASSIFICATION",
            CLASSIFICATION_SCRIPT,
        )

        # --------------------------------------------------------------
        # 3. FUSION @ 375 m
        # --------------------------------------------------------------
        run_step(
            "STEP 3/5 - THERMAL INTELLIGENCE FUSION @ 375 m",
            FUSION_SCRIPT,
        )

        # --------------------------------------------------------------
        # 4. WORLDCOVER
        # --------------------------------------------------------------
        run_step(
            "STEP 4/5 - ESA WORLDCOVER ENRICHMENT",
            LANDCOVER_SCRIPT,
        )

        # --------------------------------------------------------------
        # 5. APPLICATION CLASSIFICATION
        # --------------------------------------------------------------
        run_step(
            "STEP 5/5 - FINAL APPLICATION CLASSIFICATION",
            RULE_SCRIPT,
        )

        summary = validate_final_output()

        finished_at = utc_string()

        append_run_log(
            run_id=run_id,
            started_at=started_at,
            finished_at=finished_at,
            status="SUCCESS",
            message="Complete refresh succeeded.",
            summary=summary,
        )

        print("\n" + "=" * 80)
        print("TRINETRA REFRESH COMPLETE")
        print("=" * 80)
        print(f"Run ID: {run_id}")
        print(f"Finished: {finished_at}")
        print(f"Final output: {FINAL_OUTPUT}")

        return 0

    except Exception as exc:

        finished_at = utc_string()

        append_run_log(
            run_id=run_id,
            started_at=started_at,
            finished_at=finished_at,
            status="FAILED",
            message=str(exc),
            summary=summary,
        )

        print("\n" + "=" * 80)
        print("TRINETRA REFRESH FAILED")
        print("=" * 80)
        print(f"Run ID: {run_id}")
        print(f"Error: {exc}")

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
