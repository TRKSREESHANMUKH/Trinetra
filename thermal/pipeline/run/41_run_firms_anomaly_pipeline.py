"""
Production FIRMS Anomaly Pipeline Runner

Operational flow
----------------
1. FIRMS rolling anomaly-history ingestion
2. FIRMS anomaly preprocessing
3. Coordinate baseline/model compatibility check
4. Coordinate baseline training when stale/missing/incompatible
5. Robust 24h coordinate anomaly inference
6. Isolation Forest ML inference
7. Combined robust + ML anomaly decision
8. Industrial facility PostGIS matching
9. Final anomaly report
10. Pipeline run-history logging

Design
------
- FIRMS data only is used for anomaly detection.
- Industry information enters only after anomaly inference.
- Robust coordinate detector remains the statistical detector.
- Isolation Forest provides the ML detector.
- Combined decision is:
      ROBUST ANOMALY OR ML ANOMALY
- NEW_LOCATION remains separate.
- Baseline automatically refreshes every MODEL_REFRESH_DAYS.
- One scheduled command runs the entire pipeline.
"""

from __future__ import annotations

import csv
import importlib.util
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


# =====================================================================
# PROJECT PATH
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# =====================================================================
# CONFIGURATION
# =====================================================================

MODEL_REFRESH_DAYS = 5


# =====================================================================
# OUTPUT DIRECTORIES
# =====================================================================

RUN_HISTORY_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

RUN_HISTORY_FILE = (
    RUN_HISTORY_DIR
    / "pipeline_run_history.csv"
)


# =====================================================================
# MODEL ARTIFACTS
# =====================================================================

BASELINE_ARTIFACT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "coordinate_baseline.csv"
)

MODEL_METADATA = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "model_metadata.csv"
)

ISOLATION_FOREST_MODEL = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "isolation_forest.joblib"
)

ISOLATION_FOREST_METADATA = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "artifacts"
    / "isolation_forest_metadata.csv"
)


# =====================================================================
# PIPELINE SCRIPTS
# =====================================================================

INGEST_SCRIPT = (
    PROJECT_ROOT
    / "pipeline"
    / "ingest"
    / "firms"
    / "30day_anomaly_history_ingest.py"
)

PREPROCESS_SCRIPT = (
    PROJECT_ROOT
    / "pipeline"
    / "transform"
    / "firms"
    / "30day_anomaly_preprocess.py"
)

TRAIN_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "train"
    / "01_train_coordinate_baseline.py"
)

ROBUST_INFERENCE_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "infer"
    / "01_run_coordinate_anomaly.py"
)

ML_INFERENCE_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "infer"
    / "02_run_isolation_forest_anomaly.py"
)

COMBINE_SCRIPT = (
    PROJECT_ROOT
    / "ml"
    / "anomaly"
    / "infer"
    / "03_run_combined_anomaly.py"
)

MATCH_SCRIPT = (
    PROJECT_ROOT
    / "pipeline"
    / "match"
    / "01_match_anomalies_to_industries.py"
)

REPORT_SCRIPT = (
    PROJECT_ROOT
    / "pipeline"
    / "run"
    / "40_build_firms_anomaly_report.py"
)


# =====================================================================
# OUTPUT FILES
# =====================================================================

ROBUST_RESULTS = (
    RUN_HISTORY_DIR
    / "anomaly_results.csv"
)

ML_RESULTS = (
    RUN_HISTORY_DIR
    / "isolation_forest_anomaly_results.csv"
)

COMBINED_RESULTS = (
    RUN_HISTORY_DIR
    / "combined_anomaly_results.csv"
)

FINAL_REPORT = (
    RUN_HISTORY_DIR
    / "final_anomaly_report.csv"
)

INDUSTRY_MATCHES = (
    RUN_HISTORY_DIR
    / "industry_matches.csv"
)


# =====================================================================
# UTILITIES
# =====================================================================

def utc_now() -> datetime:

    return datetime.now(
        timezone.utc
    )


def utc_timestamp() -> str:

    return utc_now().strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def new_batch_id() -> str:

    return (
        utc_now().strftime(
            "%Y%m%dT%H%M%SZ"
        )
        + "_"
        + uuid.uuid4().hex[:8]
    )


def run_step(
    name: str,
    script: Path,
) -> None:

    print(
        "\n"
        + "=" * 72
    )

    print(name)

    print(
        "=" * 72
    )

    if not script.exists():

        raise RuntimeError(
            "Required pipeline script not found:\n"
            f"{script}"
        )

    result = subprocess.run(
        [
            sys.executable,
            str(script),
        ],
        cwd=PROJECT_ROOT,
    )

    if result.returncode != 0:

        raise RuntimeError(
            f"Pipeline step failed: {name}\n"
            f"Exit code: {result.returncode}"
        )


def require_file(
    path: Path,
    description: str,
) -> None:

    if not path.exists():

        raise RuntimeError(
            f"{description} is missing:\n"
            f"{path}"
        )


# =====================================================================
# MODEL CONFIGURATION
# =====================================================================

def load_training_module():

    spec = (
        importlib.util.spec_from_file_location(
            "firms_coordinate_training",
            TRAIN_SCRIPT,
        )
    )

    if (
        spec is None
        or spec.loader is None
    ):

        raise RuntimeError(
            "Could not load training module:\n"
            f"{TRAIN_SCRIPT}"
        )

    module = (
        importlib.util.module_from_spec(
            spec
        )
    )

    spec.loader.exec_module(
        module
    )

    return module


def current_model_configuration() -> tuple[
    str,
    str,
]:

    module = load_training_module()

    if not hasattr(
        module,
        "build_model_configuration",
    ):

        raise RuntimeError(
            "Training module does not expose "
            "build_model_configuration()."
        )

    if not hasattr(
        module,
        "calculate_configuration_fingerprint",
    ):

        raise RuntimeError(
            "Training module does not expose "
            "calculate_configuration_fingerprint()."
        )

    configuration = (
        module.build_model_configuration()
    )

    fingerprint = (
        module.calculate_configuration_fingerprint(
            configuration
        )
    )

    version = str(
        configuration[
            "model_config_version"
        ]
    )

    return (
        version,
        fingerprint,
    )


# =====================================================================
# BASELINE AGE
# =====================================================================

def baseline_age_days() -> float | None:

    if not BASELINE_ARTIFACT.exists():

        return None

    modified_time = datetime.fromtimestamp(
        BASELINE_ARTIFACT.stat().st_mtime,
        tz=timezone.utc,
    )

    return (
        utc_now()
        - modified_time
    ).total_seconds() / 86400.0


# =====================================================================
# PREPROCESSING PERIOD
# =====================================================================

def read_preprocess_period() -> tuple[
    str,
    str,
]:

    metadata_file = (
        PROJECT_ROOT
        / "data"
        / "processed"
        / "firms"
        / "anomaly"
        / "preprocess_metadata.csv"
    )

    require_file(
        metadata_file,
        "Preprocessing metadata",
    )

    metadata = pd.read_csv(
        metadata_file
    )

    if metadata.empty:

        raise RuntimeError(
            "Preprocessing metadata is empty."
        )

    required = {
        "baseline_start",
        "baseline_end",
    }

    missing = (
        required
        - set(metadata.columns)
    )

    if missing:

        raise RuntimeError(
            "Preprocessing metadata is missing: "
            f"{sorted(missing)}"
        )

    baseline_start = (
        pd.Timestamp(
            str(
                metadata.iloc[0][
                    "baseline_start"
                ]
            )
        )
        .date()
        .isoformat()
    )

    baseline_end = (
        pd.Timestamp(
            str(
                metadata.iloc[0][
                    "baseline_end"
                ]
            )
        )
        .date()
        .isoformat()
    )

    return (
        baseline_start,
        baseline_end,
    )


# =====================================================================
# MODEL COMPATIBILITY
# =====================================================================

def evaluate_model_reuse() -> tuple[
    bool,
    str,
    str,
]:

    # ---------------------------------------------------------------
    # Required robust artifacts
    # ---------------------------------------------------------------

    if not BASELINE_ARTIFACT.exists():

        return (
            False,
            "Coordinate baseline artifact is missing.",
            "REFRESH",
        )

    if not MODEL_METADATA.exists():

        return (
            False,
            "Coordinate baseline metadata is missing.",
            "REFRESH",
        )

    # ---------------------------------------------------------------
    # Current configuration
    # ---------------------------------------------------------------

    (
        current_version,
        current_fingerprint,
    ) = current_model_configuration()

    # ---------------------------------------------------------------
    # Load metadata
    # ---------------------------------------------------------------

    metadata = pd.read_csv(
        MODEL_METADATA
    )

    if metadata.empty:

        return (
            False,
            "Coordinate baseline metadata is empty.",
            "REFRESH",
        )

    required = {
        "model_config_version",
        "configuration_fingerprint",
        "baseline_start",
        "baseline_end",
    }

    missing = (
        required
        - set(metadata.columns)
    )

    if missing:

        return (
            False,
            (
                "Coordinate baseline metadata is missing: "
                f"{sorted(missing)}"
            ),
            "REFRESH",
        )

    row = metadata.iloc[0]

    stored_version = str(
        row[
            "model_config_version"
        ]
    )

    stored_fingerprint = str(
        row[
            "configuration_fingerprint"
        ]
    )

    # ---------------------------------------------------------------
    # Version
    # ---------------------------------------------------------------

    if (
        stored_version
        != current_version
    ):

        return (
            False,
            (
                "Coordinate baseline model version mismatch. "
                f"Stored={stored_version}; "
                f"Current={current_version}."
            ),
            "REFRESH",
        )

    # ---------------------------------------------------------------
    # Fingerprint
    # ---------------------------------------------------------------

    if (
        stored_fingerprint
        != current_fingerprint
    ):

        return (
            False,
            (
                "Coordinate baseline configuration "
                "fingerprint mismatch."
            ),
            "REFRESH",
        )

    # ---------------------------------------------------------------
    # Baseline period
    # ---------------------------------------------------------------

    (
        current_start,
        current_end,
    ) = read_preprocess_period()

    stored_start = (
        pd.Timestamp(
            str(
                row[
                    "baseline_start"
                ]
            )
        )
        .date()
        .isoformat()
    )

    stored_end = (
        pd.Timestamp(
            str(
                row[
                    "baseline_end"
                ]
            )
        )
        .date()
        .isoformat()
    )

    if (
        stored_start
        != current_start
        or
        stored_end
        != current_end
    ):

        return (
            False,
            (
                "Coordinate baseline period mismatch. "
                f"Stored={stored_start} -> {stored_end}; "
                f"Current={current_start} -> {current_end}."
            ),
            "REFRESH",
        )

    # ---------------------------------------------------------------
    # Age
    # ---------------------------------------------------------------

    age = baseline_age_days()

    if age is None:

        return (
            False,
            "Coordinate baseline age cannot be determined.",
            "REFRESH",
        )

    if age >= MODEL_REFRESH_DAYS:

        return (
            False,
            (
                f"Baseline age is {age:.2f} days; "
                f"refresh threshold is "
                f"{MODEL_REFRESH_DAYS} days."
            ),
            "REFRESH",
        )

    return (
        True,
        (
            f"Model version={current_version}; "
            f"configuration matches; "
            f"baseline period matches; "
            f"baseline age={age:.2f} days."
        ),
        "REUSE",
    )


# =====================================================================
# ML MODEL VALIDATION
# =====================================================================

def validate_ml_artifacts() -> None:

    require_file(
        ISOLATION_FOREST_MODEL,
        "Isolation Forest model",
    )

    require_file(
        ISOLATION_FOREST_METADATA,
        "Isolation Forest metadata",
    )

    metadata = pd.read_csv(
        ISOLATION_FOREST_METADATA
    )

    if metadata.empty:

        raise RuntimeError(
            "Isolation Forest metadata is empty."
        )

    required = {
        "model_config_version",
        "configuration_fingerprint",
        "model_type",
        "feature_count",
        "features_json",
    }

    missing = (
        required
        - set(metadata.columns)
    )

    if missing:

        raise RuntimeError(
            "Isolation Forest metadata is missing: "
            f"{sorted(missing)}"
        )

    model_type = str(
        metadata.iloc[0][
            "model_type"
        ]
    )

    if model_type != "IsolationForest":

        raise RuntimeError(
            "Unexpected ML model type: "
            f"{model_type}"
        )


# =====================================================================
# RUN HISTORY
# =====================================================================

def write_run_history(
    batch_id: str,
    started_at: str,
    completed_at: str,
    status: str,
    baseline_action: str,
    error_message: str = "",
) -> None:

    RUN_HISTORY_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    file_exists = (
        RUN_HISTORY_FILE.exists()
    )

    fields = [
        "batch_id",
        "started_at_utc",
        "completed_at_utc",
        "status",
        "baseline_action",
        "baseline_artifact",
        "model_metadata",
        "isolation_forest_model",
        "isolation_forest_metadata",
        "combined_results",
        "error_message",
    ]

    with RUN_HISTORY_FILE.open(
        "a",
        newline="",
        encoding="utf-8",
    ) as handle:

        writer = csv.DictWriter(
            handle,
            fieldnames=fields,
        )

        if not file_exists:

            writer.writeheader()

        writer.writerow(
            {
                "batch_id":
                    batch_id,
                "started_at_utc":
                    started_at,
                "completed_at_utc":
                    completed_at,
                "status":
                    status,
                "baseline_action":
                    baseline_action,
                "baseline_artifact":
                    str(
                        BASELINE_ARTIFACT
                    ),
                "model_metadata":
                    str(
                        MODEL_METADATA
                    ),
                "isolation_forest_model":
                    str(
                        ISOLATION_FOREST_MODEL
                    ),
                "isolation_forest_metadata":
                    str(
                        ISOLATION_FOREST_METADATA
                    ),
                "combined_results":
                    str(
                        COMBINED_RESULTS
                    ),
                "error_message":
                    error_message,
            }
        )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    batch_id = new_batch_id()

    started_at = utc_timestamp()

    baseline_action = "UNKNOWN"

    print(
        "=" * 72
    )

    print(
        "FIRMS INDUSTRIAL THERMAL ANOMALY PIPELINE"
    )

    print(
        "=" * 72
    )

    print(
        f"Batch ID                : "
        f"{batch_id}"
    )

    print(
        f"Started UTC             : "
        f"{started_at}"
    )

    print(
        f"Baseline refresh period : "
        f"{MODEL_REFRESH_DAYS} days"
    )

    try:

        # =============================================================
        # STEP 1
        # =============================================================

        run_step(
            "STEP 1/9 - FIRMS HISTORY INGESTION",
            INGEST_SCRIPT,
        )

        # =============================================================
        # STEP 2
        # =============================================================

        run_step(
            "STEP 2/9 - FIRMS ANOMALY PREPROCESSING",
            PREPROCESS_SCRIPT,
        )

        # =============================================================
        # STEP 3
        # =============================================================

        (
            reusable,
            reason,
            action,
        ) = evaluate_model_reuse()

        print(
            "\n"
            + "=" * 72
        )

        print(
            "STEP 3/9 - MODEL COMPATIBILITY CHECK"
        )

        print(
            "=" * 72
        )

        print(
            f"Baseline artifact : "
            f"{BASELINE_ARTIFACT}"
        )

        print(
            f"Model metadata    : "
            f"{MODEL_METADATA}"
        )

        print(
            f"Decision          : "
            f"{action}"
        )

        print(
            f"Reason            : "
            f"{reason}"
        )

        # =============================================================
        # STEP 4
        # =============================================================

        if not reusable:

            baseline_action = "REFRESH"

            run_step(
                "STEP 4/9 - COORDINATE BASELINE TRAINING",
                TRAIN_SCRIPT,
            )

        else:

            baseline_action = "REUSE"

            print(
                "\n"
                + "=" * 72
            )

            print(
                "STEP 4/9 - EXISTING COORDINATE BASELINE REUSED"
            )

            print(
                "=" * 72
            )

            print(
                f"Using baseline : "
                f"{BASELINE_ARTIFACT}"
            )

        # -------------------------------------------------------------
        # Validate robust artifact
        # -------------------------------------------------------------

        require_file(
            BASELINE_ARTIFACT,
            "Coordinate baseline artifact",
        )

        require_file(
            MODEL_METADATA,
            "Coordinate baseline metadata",
        )

        # -------------------------------------------------------------
        # Validate ML artifact
        # -------------------------------------------------------------

        validate_ml_artifacts()

        print(
            "\nIsolation Forest artifacts: PASS"
        )

        # =============================================================
        # STEP 5
        # =============================================================

        run_step(
            "STEP 5/9 - 24H ROBUST COORDINATE ANOMALY INFERENCE",
            ROBUST_INFERENCE_SCRIPT,
        )

        require_file(
            ROBUST_RESULTS,
            "Robust anomaly results",
        )

        # =============================================================
        # STEP 6
        # =============================================================

        run_step(
            "STEP 6/9 - 24H ISOLATION FOREST ML INFERENCE",
            ML_INFERENCE_SCRIPT,
        )

        require_file(
            ML_RESULTS,
            "Isolation Forest results",
        )

        # =============================================================
        # STEP 7
        # =============================================================

        run_step(
            "STEP 7/9 - COMBINED ROBUST + ML ANOMALY DECISION",
            COMBINE_SCRIPT,
        )

        require_file(
            COMBINED_RESULTS,
            "Combined anomaly results",
        )

        # =============================================================
        # STEP 8
        # =============================================================

        run_step(
            "STEP 8/9 - POSTGIS INDUSTRY MATCHING",
            MATCH_SCRIPT,
        )

        require_file(
            INDUSTRY_MATCHES,
            "Industry matching output",
        )

        # =============================================================
        # STEP 9
        # =============================================================

        run_step(
            "STEP 9/9 - FINAL ANOMALY REPORT",
            REPORT_SCRIPT,
        )

        require_file(
            FINAL_REPORT,
            "Final anomaly report",
        )

        # =============================================================
        # SUCCESS
        # =============================================================

        completed_at = utc_timestamp()

        write_run_history(
            batch_id=batch_id,
            started_at=started_at,
            completed_at=completed_at,
            status="SUCCESS",
            baseline_action=baseline_action,
        )

        print(
            "\n"
            + "=" * 72
        )

        print(
            "FIRMS ANOMALY PIPELINE COMPLETE"
        )

        print(
            "=" * 72
        )

        print(
            f"Batch ID                : "
            f"{batch_id}"
        )

        print(
            f"Baseline action         : "
            f"{baseline_action}"
        )

        print(
            f"Robust results          : "
            f"{ROBUST_RESULTS}"
        )

        print(
            f"ML results              : "
            f"{ML_RESULTS}"
        )

        print(
            f"Combined results        : "
            f"{COMBINED_RESULTS}"
        )

        print(
            f"Industry matches        : "
            f"{INDUSTRY_MATCHES}"
        )

        print(
            f"Final report            : "
            f"{FINAL_REPORT}"
        )

        print(
            f"Run history             : "
            f"{RUN_HISTORY_FILE}"
        )

        return 0

    except Exception as exc:

        completed_at = utc_timestamp()

        try:

            write_run_history(
                batch_id=batch_id,
                started_at=started_at,
                completed_at=completed_at,
                status="FAILED",
                baseline_action=baseline_action,
                error_message=str(exc),
            )

        except Exception as history_error:

            print(
                "\nWARNING: Could not write run history:",
                history_error,
                file=sys.stderr,
            )

        print(
            f"\nPIPELINE ERROR: {exc}",
            file=sys.stderr,
        )

        return 1


# =====================================================================
# ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    raise SystemExit(
        main()
    )