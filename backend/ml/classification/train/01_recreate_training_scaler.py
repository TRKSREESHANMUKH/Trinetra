from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATA_PATH = (
    PROJECT_ROOT
    / "logs"
    / "firms_snapshots"
    / "historical"
    / "viirs-jpss1_2024_India_4dc6c62485066902.csv"
)

ARTIFACT_DIR = (
    PROJECT_ROOT
    / "ml"
    / "classification"
    / "artifacts"
)

ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

SCALER_PATH = ARTIFACT_DIR / "classification_scaler.pkl"
METADATA_PATH = ARTIFACT_DIR / "classification_scaler_metadata.csv"


# ============================================================
# NOTEBOOK TRAINING CONTRACT
# ============================================================

FEATURES = [
    "latitude",
    "longitude",
    "bright_ti4",
    "frp",
]

TARGET = "type"

TEST_SIZE = 0.20
RANDOM_STATE = 42

SCALER_VERSION = "standard_scaler_recreated_v1"


# ============================================================
# HELPERS
# ============================================================

def sha256_file(path: Path) -> str:
    """
    Calculate SHA-256 hash of a file.
    """
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


# ============================================================
# MAIN
# ============================================================

def main() -> None:
    print("=" * 80)
    print("RECREATE CLASSIFICATION TRAINING SCALER")
    print("=" * 80)

    # --------------------------------------------------------
    # 1. Validate dataset
    # --------------------------------------------------------

    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Training dataset not found:\n{DATA_PATH}"
        )

    print(f"\nDataset:")
    print(DATA_PATH)

    # --------------------------------------------------------
    # 2. Load dataset
    # --------------------------------------------------------

    print("\n[1/7] Loading dataset...")

    df = pd.read_csv(DATA_PATH)

    print(f"Rows loaded    : {len(df):,}")
    print(f"Columns loaded : {len(df.columns)}")

    # --------------------------------------------------------
    # 3. Validate required columns
    # --------------------------------------------------------

    print("\n[2/7] Validating required columns...")

    required_columns = FEATURES + [TARGET]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            "Required columns are missing from the dataset:\n"
            + "\n".join(f"  - {column}" for column in missing_columns)
        )

    print("Required columns found:")
    for column in required_columns:
        print(f"  OK: {column}")

    # --------------------------------------------------------
    # 4. Reproduce notebook preprocessing
    # --------------------------------------------------------

    print("\n[3/7] Reproducing notebook preprocessing...")

    # Keep only the columns actually used by the classifier.
    df = df[required_columns].copy()

    rows_before_cleaning = len(df)

    # Notebook preprocessing:
    #   1. dropna()
    #   2. drop_duplicates()
    df = df.dropna()

    rows_after_dropna = len(df)

    df = df.drop_duplicates()

    rows_after_duplicates = len(df)

    removed_by_dropna = (
        rows_before_cleaning - rows_after_dropna
    )

    removed_by_duplicates = (
        rows_after_dropna - rows_after_duplicates
    )

    print(
        f"Rows before cleaning       : {rows_before_cleaning:,}"
    )
    print(
        f"Removed by dropna           : {removed_by_dropna:,}"
    )
    print(
        f"Removed by drop_duplicates  : {removed_by_duplicates:,}"
    )
    print(
        f"Rows after cleaning        : {rows_after_duplicates:,}"
    )

    # --------------------------------------------------------
    # 5. Build X and y
    # --------------------------------------------------------

    print("\n[4/7] Building feature matrix and target...")

    X = df[FEATURES].copy()
    y = df[TARGET].copy()

    print(f"Feature matrix shape : {X.shape}")
    print(f"Target shape         : {y.shape}")

    print("\nClass distribution:")
    print(y.value_counts().sort_index())

    # --------------------------------------------------------
    # 6. Reproduce train/test split
    # --------------------------------------------------------

    print("\n[5/7] Reproducing train/test split...")

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
    )

    print(f"Training rows : {len(X_train):,}")
    print(f"Testing rows  : {len(X_test):,}")

    # Avoid unused-variable warnings while retaining the exact
    # notebook split contract.
    _ = y_train
    _ = y_test

    # --------------------------------------------------------
    # 7. Fit StandardScaler ONLY on X_train
    # --------------------------------------------------------

    print("\n[6/7] Fitting StandardScaler on X_train only...")

    scaler = StandardScaler()

    scaler.fit(X_train)

    # --------------------------------------------------------
    # Convert optional sklearn attributes into concrete lists.
    #
    # This removes the Pylance warning caused by sklearn's type
    # definitions exposing mean_ / scale_ as optional arrays.
    # --------------------------------------------------------

    if scaler.mean_ is None:
        raise RuntimeError(
            "StandardScaler.mean_ is None after fit()."
        )

    if scaler.scale_ is None:
        raise RuntimeError(
            "StandardScaler.scale_ is None after fit()."
        )

    means: list[float] = [
        float(value)
        for value in scaler.mean_
    ]

    scales: list[float] = [
        float(value)
        for value in scaler.scale_
    ]

    print("\nScaler parameters:")

    for feature, mean, scale in zip(
        FEATURES,
        means,
        scales,
    ):
        print(
            f"{feature:15s} "
            f"mean={mean:.12f} "
            f"scale={scale:.12f}"
        )

    # --------------------------------------------------------
    # Sanity check
    # --------------------------------------------------------

    if len(means) != len(FEATURES):
        raise RuntimeError(
            "Number of scaler means does not match "
            "number of features."
        )

    if len(scales) != len(FEATURES):
        raise RuntimeError(
            "Number of scaler scales does not match "
            "number of features."
        )

    # --------------------------------------------------------
    # 8. Save scaler + metadata
    # --------------------------------------------------------

    print("\n[7/7] Saving scaler artifact...")

    joblib.dump(scaler, SCALER_PATH)

    dataset_hash = sha256_file(DATA_PATH)

    metadata: dict[str, Any] = {
        "scaler_version": SCALER_VERSION,
        "dataset_path": str(DATA_PATH),
        "dataset_sha256": dataset_hash,
        "dataset_rows_loaded": len(df),
        "training_rows": len(X_train),
        "testing_rows": len(X_test),
        "test_size": TEST_SIZE,
        "random_state": RANDOM_STATE,
        "features": "|".join(FEATURES),
        "target": TARGET,
        "scaler_type": "StandardScaler",
    }

    metadata_df = pd.DataFrame([metadata])

    metadata_df.to_csv(
        METADATA_PATH,
        index=False,
    )

    # --------------------------------------------------------
    # Final verification
    # --------------------------------------------------------

    if not SCALER_PATH.exists():
        raise RuntimeError(
            f"Scaler artifact was not created:\n{SCALER_PATH}"
        )

    if not METADATA_PATH.exists():
        raise RuntimeError(
            f"Metadata file was not created:\n{METADATA_PATH}"
        )

    print("\nArtifacts created successfully:")
    print(f"Scaler   : {SCALER_PATH}")
    print(f"Metadata : {METADATA_PATH}")

    print("\n" + "=" * 80)
    print("SCALER RECREATION COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    main()