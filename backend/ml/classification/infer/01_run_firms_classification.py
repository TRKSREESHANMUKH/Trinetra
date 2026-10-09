from __future__ import annotations

import hashlib
import warnings
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

ARTIFACT_DIR = (
    PROJECT_ROOT
    / "ml"
    / "classification"
    / "artifacts"
)

SCALER_PATH = ARTIFACT_DIR / "classification_scaler.pkl"
XGB_PATH = ARTIFACT_DIR / "xgb_classifier.pkl"
LGB_PATH = ARTIFACT_DIR / "lgb_classifier.pkl"
RF_PATH = ARTIFACT_DIR / "rf_classifier.pkl"


# ------------------------------------------------------------
# CORRECT INPUT:
# raw NOAA-21 FIRMS observations
# ------------------------------------------------------------

RAW_FIRMS_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)


def discover_latest_firms_input() -> Path:
    """Select the newest non-empty usable NOAA-21 NRT FIRMS CSV."""
    if not RAW_FIRMS_DIR.exists():
        raise FileNotFoundError(
            f"FIRMS raw directory not found: {RAW_FIRMS_DIR}"
        )

    candidates = sorted(
        RAW_FIRMS_DIR.glob("viirs_noaa21_nrt_*.csv"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )

    if not candidates:
        raise FileNotFoundError(
            "No NOAA-21 NRT FIRMS CSV files found."
        )

    for candidate in candidates:
        if candidate.stat().st_size <= 0:
            continue

        try:
            sample = pd.read_csv(candidate, nrows=1)
        except Exception:
            continue

        if sample.empty:
            continue

        return candidate

    raise FileNotFoundError(
        "No non-empty usable NOAA-21 NRT FIRMS CSV files found."
    )

INPUT_PATH = discover_latest_firms_input()
OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "classification"
)

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

OUTPUT_PATH = (
    OUTPUT_DIR
    / "classification_results.csv"
)

SUMMARY_PATH = (
    OUTPUT_DIR
    / "classification_summary.csv"
)


# ============================================================
# MODEL CONTRACT
# ============================================================

MODEL_FEATURES = [
    "latitude",
    "longitude",
    "bright_ti4",
    "frp",
]

EXPECTED_CLASSES = [
    0,
    1,
    2,
    3,
]

MODEL_VERSION = "friend_notebook_models_v1"
SCALER_VERSION = "standard_scaler_recreated_v1"


# ============================================================
# FIRMS RAW COLUMN ALIASES
# ============================================================

COLUMN_ALIASES: dict[str, list[str]] = {

    "latitude": [
        "latitude",
        "lat",
    ],

    "longitude": [
        "longitude",
        "lon",
        "long",
    ],

    "bright_ti4": [
        "bright_ti4",
        "brightness_ti4",
        "bright_ti4_k",
    ],

    "frp": [
        "frp",
        "fire_radiative_power",
        "frp_mw",
    ],
}


# ============================================================
# HELPERS
# ============================================================

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def validate_file(path: Path) -> None:

    if not path.exists():

        raise FileNotFoundError(
            f"Required file not found:\n{path}"
        )

    if path.stat().st_size == 0:

        raise RuntimeError(
            f"File is empty:\n{path}"
        )


def normalize_column_name(
    name: str,
) -> str:

    return (
        str(name)
        .strip()
        .lower()
        .replace(" ", "_")
        .replace("-", "_")
        .replace(".", "_")
        .replace("/", "_")
    )


def resolve_feature_columns(
    columns: list[str],
) -> dict[str, str]:

    normalized_columns = {
        normalize_column_name(column): column
        for column in columns
    }

    resolved: dict[str, str] = {}

    for required_feature, aliases in COLUMN_ALIASES.items():

        for alias in aliases:

            normalized_alias = (
                normalize_column_name(alias)
            )

            if normalized_alias in normalized_columns:

                resolved[required_feature] = (
                    normalized_columns[
                        normalized_alias
                    ]
                )

                break

    return resolved


def load_model_quietly(
    path: Path,
    model_name: str,
) -> Any:

    validate_file(path)

    print(
        f"Loading {model_name}..."
    )

    # These are known serialization compatibility warnings from
    # older training environments.
    #
    # We suppress ONLY these warning classes/messages during load.
    # Real exceptions still terminate the program.

    with warnings.catch_warnings():

        warnings.filterwarnings(
            "ignore",
            message="Trying to unpickle estimator .*",
            category=UserWarning,
        )

        warnings.filterwarnings(
            "ignore",
            message=".*serialized model.*older version of XGBoost.*",
            category=UserWarning,
        )

        model = joblib.load(
            path
        )

    print(
        f"  {model_name} loaded."
    )

    if not hasattr(
        model,
        "predict",
    ):

        raise TypeError(
            f"{model_name} does not expose predict()."
        )

    if not hasattr(
        model,
        "predict_proba",
    ):

        raise TypeError(
            f"{model_name} does not expose predict_proba()."
        )

    return model


def get_classes(
    model: Any,
) -> list[int]:

    classes = getattr(
        model,
        "classes_",
        None,
    )

    if classes is None:

        raise RuntimeError(
            "Model has no classes_ attribute."
        )

    return [
        int(value)
        for value in np.asarray(
            classes
        ).tolist()
    ]


def class_label(
    value: int,
) -> str:

    if value == 0:

        return "VEGETATION"

    return f"ORIGINAL_CLASS_{value}"


def source_category(
    value: int,
) -> str:

    if value == 0:

        return "VEGETATION"

    return "STATISTICAL_LAND_SOURCE"


def find_timestamp_columns(
    columns: list[str],
) -> tuple[str | None, str | None]:

    normalized = {
        normalize_column_name(column): column
        for column in columns
    }

    date_column = None
    time_column = None

    for candidate in [
        "acq_date",
        "acquisition_date",
        "date",
    ]:

        key = normalize_column_name(candidate)

        if key in normalized:

            date_column = normalized[key]

            break

    for candidate in [
        "acq_time",
        "acquisition_time",
        "time",
    ]:

        key = normalize_column_name(candidate)

        if key in normalized:

            time_column = normalized[key]

            break

    return date_column, time_column


def build_observation_timestamp(
    df: pd.DataFrame,
) -> pd.Series:

    date_column, time_column = (
        find_timestamp_columns(
            list(df.columns)
        )
    )

    if date_column is None:

        raise ValueError(
            "Could not find FIRMS acquisition date column."
        )

    if time_column is None:

        raise ValueError(
            "Could not find FIRMS acquisition time column."
        )

    date_values = (
        df[date_column]
        .astype(str)
        .str.strip()
    )

    time_values = (
        df[time_column]
        .astype(str)
        .str.strip()
    )

    # FIRMS acq_time is commonly HHMM.
    # Normalize values such as 811 -> 0811.
    time_values = (
        time_values
        .str.replace(
            r"\.0$",
            "",
            regex=True,
        )
        .str.zfill(4)
    )

    timestamp = pd.to_datetime(
        date_values
        + " "
        + time_values.str.slice(0, 2)
        + ":"
        + time_values.str.slice(2, 4),
        errors="coerce",
        utc=True,
    )

    return timestamp


# ============================================================
# MAIN
# ============================================================

def main() -> None:

    print("=" * 80)
    print("NASA FIRMS NOAA-21 CLASSIFICATION")
    print("=" * 80)

    # ========================================================
    # STEP 1/9
    # ========================================================

    print(
        "\n[1/9] Validating artifacts and raw FIRMS input..."
    )

    validate_file(SCALER_PATH)
    validate_file(XGB_PATH)
    validate_file(LGB_PATH)
    validate_file(RF_PATH)
    validate_file(INPUT_PATH)

    print("All required files found.")

    # ========================================================
    # STEP 2/9
    # ========================================================

    print(
        "\n[2/9] Loading scaler and classifiers..."
    )

    with warnings.catch_warnings():

        warnings.filterwarnings(
            "ignore",
            message="Trying to unpickle estimator .*",
            category=UserWarning,
        )

        scaler = joblib.load(
            SCALER_PATH
        )

    if not hasattr(
        scaler,
        "transform",
    ):

        raise TypeError(
            "classification_scaler.pkl is not a valid scaler."
        )

    xgb_model = load_model_quietly(
        XGB_PATH,
        "XGBoost",
    )

    lgb_model = load_model_quietly(
        LGB_PATH,
        "LightGBM",
    )

    rf_model = load_model_quietly(
        RF_PATH,
        "RandomForest",
    )

    # ========================================================
    # STEP 3/9
    # ========================================================

    print(
        "\n[3/9] Validating classifier class contracts..."
    )

    models = {
        "XGB": xgb_model,
        "LGB": lgb_model,
        "RF": rf_model,
    }

    for name, model in models.items():

        classes = get_classes(
            model
        )

        print(
            f"  {name}: classes={classes}"
        )

        if classes != EXPECTED_CLASSES:

            raise RuntimeError(
                f"{name} class contract mismatch.\n"
                f"Expected: {EXPECTED_CLASSES}\n"
                f"Found   : {classes}"
            )

    # ========================================================
    # STEP 4/9
    # ========================================================

    print(
        "\n[4/9] Loading raw NOAA-21 FIRMS observations..."
    )

    print(
        f"Input:\n{INPUT_PATH}"
    )

    df = pd.read_csv(
        INPUT_PATH
    )

    print(
        f"Raw observations loaded: {len(df):,}"
    )

    print(
        f"Input columns: {len(df.columns)}"
    )

    # ========================================================
    # STEP 5/9
    # ========================================================

    print(
        "\n[5/9] Resolving raw FIRMS classifier features..."
    )

    resolved = resolve_feature_columns(
        list(df.columns)
    )

    for feature in MODEL_FEATURES:

        actual = resolved.get(
            feature
        )

        if actual is None:

            print(
                f"  MISSING: {feature}"
            )

        else:

            print(
                f"  {feature:12s} <- {actual}"
            )

    missing = [
        feature
        for feature in MODEL_FEATURES
        if feature not in resolved
    ]

    if missing:

        print(
            "\nAvailable columns:"
        )

        for column in df.columns:

            print(
                f"  - {column}"
            )

        raise ValueError(
            "Could not resolve required classifier features:\n"
            + "\n".join(
                f"  - {feature}"
                for feature in missing
            )
        )

    # ========================================================
    # STEP 6/9
    # ========================================================

    print(
        "\n[6/9] Selecting the latest 24 hours of raw FIRMS data..."
    )

    df = df.copy()

    df["_observation_timestamp"] = (
        build_observation_timestamp(
            df
        )
    )

    valid_timestamp_count = int(
        df[
            "_observation_timestamp"
        ].notna().sum()
    )

    print(
        "Rows with valid timestamps: "
        f"{valid_timestamp_count:,}"
    )

    if valid_timestamp_count == 0:

        raise RuntimeError(
            "No valid FIRMS acquisition timestamps could be parsed."
        )

    df = df.loc[
        df[
            "_observation_timestamp"
        ].notna()
    ].copy()

    latest_timestamp = (
        df[
            "_observation_timestamp"
        ].max()
    )

    current_start = (
        latest_timestamp
        - pd.Timedelta(
            hours=24
        )
    )

    current_mask = (
        df[
            "_observation_timestamp"
        ] > current_start
    ) & (
        df[
            "_observation_timestamp"
        ] <= latest_timestamp
    )

    current_df = (
        df.loc[
            current_mask
        ].copy()
    )

    print(
        f"Latest observation UTC : "
        f"{latest_timestamp}"
    )

    print(
        f"24h window UTC         : "
        f"{current_start} -> {latest_timestamp}"
    )

    print(
        f"Rows in 24h window     : "
        f"{len(current_df):,}"
    )

    if current_df.empty:

        raise RuntimeError(
            "No FIRMS observations found in the latest 24-hour window."
        )

    # ========================================================
    # STEP 7/9
    # ========================================================

    print(
        "\n[7/9] Preparing features and applying StandardScaler..."
    )

    result = current_df.copy()

    for feature in MODEL_FEATURES:

        actual_column = resolved[
            feature
        ]

        result[
            f"_model_{feature}"
        ] = pd.to_numeric(
            result[
                actual_column
            ],
            errors="coerce",
        )

    model_columns = [
        f"_model_{feature}"
        for feature in MODEL_FEATURES
    ]

    valid_feature_mask = (
        result[
            model_columns
        ]
        .notna()
        .all(axis=1)
    )

    dropped = int(
        (~valid_feature_mask).sum()
    )

    if dropped > 0:

        print(
            f"Rows dropped for invalid features: {dropped:,}"
        )

    result = result.loc[
        valid_feature_mask
    ].copy()

    if result.empty:

        raise RuntimeError(
            "No valid observations remain after feature validation."
        )

    X_current = result[
        model_columns
    ].copy()

    X_current.columns = MODEL_FEATURES

    X_scaled = scaler.transform(
        X_current
    )

    X_scaled = np.asarray(
        X_scaled,
        dtype=np.float64,
    )

    print(
        f"Model matrix shape : {X_current.shape}"
    )

    print(
        f"Scaled matrix shape: {X_scaled.shape}"
    )

    # ========================================================
    # STEP 8/9
    # ========================================================

    print(
        "\n[8/9] Running XGB + LGBM + RF and building ensemble..."
    )

    # Preserve feature names for LightGBM because the serialized
    # model was trained with named feature columns.

    X_scaled_df = pd.DataFrame(
        X_scaled,
        columns=MODEL_FEATURES,
        index=X_current.index,
    )

    xgb_class = np.asarray(
        xgb_model.predict(
            X_scaled
        )
    ).astype(np.int64)

    lgb_class = np.asarray(
        lgb_model.predict(
            X_scaled_df
        )
    ).astype(np.int64)

    rf_class = np.asarray(
        rf_model.predict(
            X_scaled
        )
    ).astype(np.int64)

    xgb_proba = np.asarray(
        xgb_model.predict_proba(
            X_scaled
        ),
        dtype=np.float64,
    )

    lgb_proba = np.asarray(
        lgb_model.predict_proba(
            X_scaled_df
        ),
        dtype=np.float64,
    )

    rf_proba = np.asarray(
        rf_model.predict_proba(
            X_scaled
        ),
        dtype=np.float64,
    )

    expected_probability_shape = (
        len(X_current),
        4,
    )

    for name, matrix in [
        ("XGBoost", xgb_proba),
        ("LightGBM", lgb_proba),
        ("RandomForest", rf_proba),
    ]:

        if matrix.shape != expected_probability_shape:

            raise RuntimeError(
                f"{name} probability matrix mismatch.\n"
                f"Expected: {expected_probability_shape}\n"
                f"Found: {matrix.shape}"
            )

    prediction_matrix = np.column_stack(
        [
            xgb_class,
            lgb_class,
            rf_class,
        ]
    )

    ensemble_classes = []
    ensemble_votes = []

    for row in prediction_matrix:

        values, counts = np.unique(
            row,
            return_counts=True,
        )

        max_count = int(
            counts.max()
        )

        winners = values[
            counts == max_count
        ]

        winner = int(
            winners.min()
        )

        ensemble_classes.append(
            winner
        )

        ensemble_votes.append(
            max_count
        )

    ensemble_class = np.asarray(
        ensemble_classes,
        dtype=np.int64,
    )

    ensemble_votes = np.asarray(
        ensemble_votes,
        dtype=np.int64,
    )

    vote_confidence = (
        ensemble_votes / 3.0
    )

    row_indices = np.arange(
        len(X_current)
    )

    ensemble_probability = (
        xgb_proba[
            row_indices,
            ensemble_class,
        ]
        + lgb_proba[
            row_indices,
            ensemble_class,
        ]
        + rf_proba[
            row_indices,
            ensemble_class,
        ]
    ) / 3.0

    # --------------------------------------------------------
    # Attach predictions
    # --------------------------------------------------------

    result["xgb_class"] = xgb_class
    result["lgb_class"] = lgb_class
    result["rf_class"] = rf_class

    result["classifier_class"] = (
        ensemble_class
    )

    result["classifier_label"] = [
        class_label(
            int(value)
        )
        for value in ensemble_class
    ]

    result["source_category"] = [
        source_category(
            int(value)
        )
        for value in ensemble_class
    ]

    result["ensemble_votes"] = (
        ensemble_votes
    )

    result["ensemble_vote_confidence"] = (
        vote_confidence
    )

    result["ensemble_probability"] = (
        ensemble_probability
    )

    # --------------------------------------------------------
    # Individual model probabilities
    # --------------------------------------------------------

    for class_id in EXPECTED_CLASSES:

        result[
            f"xgb_probability_class_{class_id}"
        ] = xgb_proba[
            :,
            class_id,
        ]

        result[
            f"lgb_probability_class_{class_id}"
        ] = lgb_proba[
            :,
            class_id,
        ]

        result[
            f"rf_probability_class_{class_id}"
        ] = rf_proba[
            :,
            class_id,
        ]

    # --------------------------------------------------------
    # Coordinate ID for anomaly fusion
    # --------------------------------------------------------

    result["coordinate_id"] = (
        result[
            "_model_latitude"
        ].round(3).map(
            lambda value: f"{value:.3f}"
        )
        + "_"
        + result[
            "_model_longitude"
        ].round(3).map(
            lambda value: f"{value:.3f}"
        )
    )

    # --------------------------------------------------------
    # Provenance
    # --------------------------------------------------------

    input_hash = sha256_file(
        INPUT_PATH
    )

    result[
        "classification_model_version"
    ] = MODEL_VERSION

    result[
        "classification_scaler_version"
    ] = SCALER_VERSION

    result[
        "classification_input_file"
    ] = str(INPUT_PATH)

    result[
        "classification_input_sha256"
    ] = input_hash

    result[
        "classification_window_start_utc"
    ] = str(
        current_start
    )

    result[
        "classification_window_end_utc"
    ] = str(
        latest_timestamp
    )

    # --------------------------------------------------------
    # Remove internal helper columns
    # --------------------------------------------------------

    result = result.drop(
        columns=[
            column
            for column in [
                "_model_latitude",
                "_model_longitude",
                "_model_bright_ti4",
                "_model_frp",
                "_observation_timestamp",
            ]
            if column in result.columns
        ]
    )

    # ========================================================
    # STEP 9/9
    # ========================================================

    print(
        "\n[9/9] Saving classification outputs..."
    )

    result.to_csv(
        OUTPUT_PATH,
        index=False,
    )

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    class_counts = (
        result[
            "classifier_class"
        ]
        .value_counts()
        .sort_index()
    )

    category_counts = (
        result[
            "source_category"
        ]
        .value_counts()
    )

    unanimous = (
        (xgb_class == lgb_class)
        & (lgb_class == rf_class)
    )

    unanimous_count = int(
        unanimous.sum()
    )

    summary_records = []

    for class_id in EXPECTED_CLASSES:

        summary_records.append(
            {
                "classifier_class": class_id,
                "classifier_label": class_label(
                    class_id
                ),
                "source_category": source_category(
                    class_id
                ),
                "observation_count": int(
                    class_counts.get(
                        class_id,
                        0,
                    )
                ),
                "total_observations": len(
                    result
                ),
                "input_file": str(
                    INPUT_PATH
                ),
                "input_sha256": input_hash,
                "window_start_utc": str(
                    current_start
                ),
                "window_end_utc": str(
                    latest_timestamp
                ),
                "classification_model_version": (
                    MODEL_VERSION
                ),
                "classification_scaler_version": (
                    SCALER_VERSION
                ),
            }
        )

    summary_df = pd.DataFrame(
        summary_records
    )

    summary_df.to_csv(
        SUMMARY_PATH,
        index=False,
    )

    # --------------------------------------------------------
    # FINAL REPORT
    # --------------------------------------------------------

    print(
        "\n" + "=" * 80
    )

    print(
        "CLASSIFICATION COMPLETE"
    )

    print(
        "=" * 80
    )

    print(
        f"\nRaw rows loaded       : {len(df):,}"
    )

    print(
        f"Latest 24h rows       : {len(current_df):,}"
    )

    print(
        f"Classified rows       : {len(result):,}"
    )

    print(
        f"Rows dropped          : {dropped:,}"
    )

    print(
        "\nEnsemble class distribution:"
    )

    for class_id in EXPECTED_CLASSES:

        count = int(
            class_counts.get(
                class_id,
                0,
            )
        )

        print(
            f"  Class {class_id} "
            f"({class_label(class_id)}): "
            f"{count:,}"
        )

    print(
        "\nSource-category distribution:"
    )

    for category, count in (
        category_counts.items()
    ):

        print(
            f"  {category}: {int(count):,}"
        )

    print(
        "\nModel agreement:"
    )

    print(
        f"  All three agree : "
        f"{unanimous_count:,}"
    )

    print(
        f"  Not unanimous   : "
        f"{len(result) - unanimous_count:,}"
    )

    print(
        "\nMean ensemble vote confidence: "
        f"{vote_confidence.mean():.4f}"
    )

    print(
        "Mean ensemble probability: "
        f"{ensemble_probability.mean():.4f}"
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
