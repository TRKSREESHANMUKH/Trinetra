from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import pandas as pd
from .config import (
    BASELINE_DAILY,
    FINAL_DATASET,
    RAW_FIRMS_DIR,
    VALID_CLASSIFICATIONS,
)
from .values import event_id_for_coordinate


class ThermalRepository:
    """
    File-backed repository for the MVP.

    The repository automatically reloads when:
      - the final fused dataset changes, or
      - the newest FIRMS raw file changes.

    This allows the ETL/ML pipeline to refresh the API data
    without restarting FastAPI.
    """

    def __init__(self) -> None:
        self.final_df = pd.DataFrame()
        self.raw_df = pd.DataFrame()
        self.baseline_df = pd.DataFrame()

        self.final_mtime: Optional[float] = None
        self.raw_path: Optional[Path] = None
        self.raw_mtime: Optional[float] = None
        self.baseline_mtime: Optional[float] = None

        self.loaded_at: Optional[datetime] = None

    # ---------------------------------------------------------------------
    # Raw FIRMS discovery
    # ---------------------------------------------------------------------

    def discover_latest_raw(self) -> Optional[Path]:
        """Select the newest usable NOAA-21 FIRMS CSV."""
        if not RAW_FIRMS_DIR.exists():
            return None

        files = sorted(
            RAW_FIRMS_DIR.glob(
                "viirs_noaa21_nrt_*.csv"
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

        required_columns = {
            "latitude",
            "longitude",
            "frp",
            "bright_ti4",
            "acq_date",
            "acq_time",
        }

        for path in files:
            if path.stat().st_size <= 0:
                continue

            try:
                sample = pd.read_csv(path, nrows=1)
            except Exception:
                continue

            if sample.empty:
                continue

            if not required_columns.issubset(sample.columns):
                continue

            return path

        return None

    # ---------------------------------------------------------------------
    # Change detection
    # ---------------------------------------------------------------------

    def needs_reload(self) -> bool:

        if not FINAL_DATASET.exists():
            return True

        current_final_mtime = FINAL_DATASET.stat().st_mtime

        latest_raw = self.discover_latest_raw()

        current_raw_mtime = (
            latest_raw.stat().st_mtime
            if latest_raw is not None
            else None
        )

        current_baseline_mtime = (
            BASELINE_DAILY.stat().st_mtime
            if BASELINE_DAILY.exists()
            else None
        )

        if self.final_df.empty:
            return True

        if current_final_mtime != self.final_mtime:
            return True

        if latest_raw != self.raw_path:
            return True

        if current_raw_mtime != self.raw_mtime:
            return True

        if current_baseline_mtime != self.baseline_mtime:
            return True

        return False

    # ---------------------------------------------------------------------
    # Loading
    # ---------------------------------------------------------------------

    def ensure_loaded(self) -> None:

        if self.needs_reload():
            self.reload()

    def reload(self) -> None:

        if not FINAL_DATASET.exists():
            raise FileNotFoundError(
                f"Final dataset not found: {FINAL_DATASET}"
            )

        final_df = pd.read_csv(
            FINAL_DATASET
        )

        required_columns = {
            "coordinate_id",
            "latitude",
            "longitude",
            "fusion_status",
            "fusion_score",
            "fusion_severity",
            "industry_match",
            "nearest_industry_distance_m",
            "nearest_facility_name",
            "anomaly_evidence",
            "new_location",
            "fusion_evidence_score",
            "fusion_priority",
            "landcover_class_code",
            "landcover_class_name",
            "landcover_status",
            "historical_active_days",
            "historical_fire_count",
            "baseline_days",
            "persistence_ratio",
            "persistent_source",
            "final_classification",
            "classification_reason",
            "mean_vote_confidence",
            "mean_ensemble_probability",
            "classification_observation_count",
            "classification_majority_class",
            "vegetation_fraction",
            "land_source_fraction",
        }

        missing = sorted(
            required_columns - set(final_df.columns)
        )

        if missing:
            raise ValueError(
                "Final dataset missing columns: "
                + ", ".join(missing)
            )

        self.final_df = final_df.copy()

        # Normalize numeric columns.
        numeric_columns = [
            "latitude",
            "longitude",
            "fusion_score",
            "nearest_industry_distance_m",
            "fusion_evidence_score",
            "landcover_class_code",
            "historical_active_days",
            "historical_fire_count",
            "baseline_days",
            "persistence_ratio",
            "mean_vote_confidence",
            "mean_ensemble_probability",
            "classification_observation_count",
            "classification_majority_class",
            "vegetation_fraction",
            "land_source_fraction",
        ]

        for column in numeric_columns:
            self.final_df[column] = pd.to_numeric(
                self.final_df[column],
                errors="coerce",
            )

        # Keep only supported six-class application labels.
        self.final_df["final_classification"] = (
            self.final_df["final_classification"]
            .fillna("uncertain")
            .astype(str)
            .str.strip()
            .str.lower()
        )

        invalid_classes = (
            ~self.final_df["final_classification"]
            .isin(VALID_CLASSIFICATIONS)
        )

        self.final_df.loc[
            invalid_classes,
            "final_classification"
        ] = "uncertain"

        # India scope:
        # OUTSIDE_INDIA is explicitly excluded from the India API.
        self.final_df = self.final_df[
            self.final_df["landcover_status"]
            .fillna("")
            .astype(str)
            .str.upper()
            != "OUTSIDE_INDIA"
        ].copy()

        self.final_df.reset_index(
            drop=True,
            inplace=True,
        )

        # Load latest FIRMS raw data.
        self.raw_path = self.discover_latest_raw()

        if self.raw_path is not None:
            self.raw_df = self.load_raw_firms(
                self.raw_path
            )
        else:
            self.raw_df = pd.DataFrame()

        # Load baseline daily dataset.
        if BASELINE_DAILY.exists():
            self.baseline_df = pd.read_csv(
                BASELINE_DAILY
            )

        else:
            self.baseline_df = pd.DataFrame()

        self.final_mtime = (
            FINAL_DATASET.stat().st_mtime
        )

        self.raw_mtime = (
            self.raw_path.stat().st_mtime
            if self.raw_path is not None
            else None
        )

        self.baseline_mtime = (
            BASELINE_DAILY.stat().st_mtime
            if BASELINE_DAILY.exists()
            else None
        )

        self.loaded_at = datetime.now(
            timezone.utc
        )

    # ---------------------------------------------------------------------
    # FIRMS raw parsing
    # ---------------------------------------------------------------------

    @staticmethod
    def load_raw_firms(
        path: Path,
    ) -> pd.DataFrame:

        raw = pd.read_csv(path)

        required = {
            "latitude",
            "longitude",
            "frp",
            "bright_ti4",
            "acq_date",
            "acq_time",
        }

        missing = sorted(
            required - set(raw.columns)
        )

        if missing:
            return pd.DataFrame()

        raw["latitude"] = pd.to_numeric(
            raw["latitude"],
            errors="coerce",
        )

        raw["longitude"] = pd.to_numeric(
            raw["longitude"],
            errors="coerce",
        )

        raw["frp"] = pd.to_numeric(
            raw["frp"],
            errors="coerce",
        )

        raw["bright_ti4"] = pd.to_numeric(
            raw["bright_ti4"],
            errors="coerce",
        )

        latitude_id = raw["latitude"].round(3).map(
            lambda value:
            f"{value:.3f}"
            if pd.notna(value)
            else None
        )

        longitude_id = raw["longitude"].round(3).map(
            lambda value:
            f"{value:.3f}"
            if pd.notna(value)
            else None
        )

        raw["coordinate_id"] = (
            latitude_id.astype("string")
            + "_"
            + longitude_id.astype("string")
        )

        date_text = (
            raw["acq_date"]
            .astype(str)
            .str.strip()
        )

        time_text = (
            raw["acq_time"]
            .astype(str)
            .str.replace(
                r"\.0$",
                "",
                regex=True,
            )
            .str.zfill(4)
        )

        raw["observed_at"] = pd.to_datetime(
            date_text + " " + time_text,
            format="%Y-%m-%d %H%M",
            errors="coerce",
            utc=True,
        )

        raw = raw.dropna(
            subset=[
                "coordinate_id",
                "observed_at",
            ]
        )

        if raw.empty:
            return pd.DataFrame()

        aggregate_map: dict[str, tuple[str, str]] = {
            "detection_count": (
                "coordinate_id",
                "count",
            ),
            "max_frp_mw": (
                "frp",
                "max",
            ),
            "mean_frp_mw": (
                "frp",
                "mean",
            ),
            "max_bright_ti4_k": (
                "bright_ti4",
                "max",
            ),
            "mean_bright_ti4_k": (
                "bright_ti4",
                "mean",
            ),
            "observed_at": (
                "observed_at",
                "max",
            ),
        }

        grouped = (
            raw
            .groupby("coordinate_id", as_index=False)
            .agg(
                detection_count=(
                    "coordinate_id",
                    "count",
                ),
                max_frp_mw=(
                    "frp",
                    "max",
                ),
                mean_frp_mw=(
                    "frp",
                    "mean",
                ),
                max_bright_ti4_k=(
                    "bright_ti4",
                    "max",
                ),
                mean_bright_ti4_k=(
                    "bright_ti4",
                    "mean",
                ),
                observed_at=(
                    "observed_at",
                    "max",
                ),
            )
        )

        del aggregate_map

        return grouped

    # ---------------------------------------------------------------------
    # Current observation context
    # ---------------------------------------------------------------------

    def enriched_data(self) -> pd.DataFrame:

        self.ensure_loaded()

        df = self.final_df.copy()

        if not self.raw_df.empty:
            df = df.merge(
                self.raw_df,
                on="coordinate_id",
                how="left",
            )

        return df

    # ---------------------------------------------------------------------
    # Event lookup
    # ---------------------------------------------------------------------

    def get_event(
        self,
        event_id: str,
    ) -> Optional[pd.Series]:

        df = self.enriched_data()

        for _, row in df.iterrows():

            expected = event_id_for_coordinate(
                str(row["coordinate_id"])
            )

            if expected == event_id:
                return row

        return None


repository = ThermalRepository()
