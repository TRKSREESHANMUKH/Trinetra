"""
Historical backtest for the coordinate-wise FIRMS anomaly detector.

For each historical 24h test window:
    1. Use the preceding 30 complete calendar days as baseline.
    2. Train coordinate-wise median/MAD statistics.
    3. Score the next 24 hours using the production inference logic.
    4. Record anomaly statistics.

No industry data is used.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

BACKTEST_OUTPUT = (
    OUTPUT_DIR
    / "coordinate_anomaly_backtest.csv"
)

SUMMARY_OUTPUT = (
    OUTPUT_DIR
    / "coordinate_anomaly_backtest_summary.csv"
)


# =====================================================================
# PRODUCTION CONFIGURATION
# =====================================================================

FEATURES = [
    "fire_count",
    "avg_frp",
    "max_frp",
    "avg_bright_ti4",
    "max_bright_ti4",
]

FEATURE_WEIGHTS = {
    "fire_count": 0.50,
    "avg_frp": 0.20,
    "max_frp": 0.15,
    "avg_bright_ti4": 0.10,
    "max_bright_ti4": 0.05,
}

ANOMALY_THRESHOLD = 3.0
HIGH_THRESHOLD = 5.0
MEDIUM_THRESHOLD = 3.0
MAX_FEATURE_SCORE = 10.0
ZERO_MAD_BASE = 1.0


# =====================================================================
# HELPERS
# =====================================================================

def mad(values: np.ndarray) -> float:

    median = np.median(values)

    return float(
        np.median(
            np.abs(values - median)
        )
    )


def positive_score(
    current: float,
    median: float,
    historical_mad: float,
) -> float:

    if not np.isfinite(current):
        return 0.0

    if not np.isfinite(median):
        return 0.0

    if not np.isfinite(historical_mad):
        return 0.0

    difference = current - median

    if difference <= 0:
        return 0.0

    if historical_mad > 0:

        scale = 1.4826 * historical_mad

        if scale > 0:

            score = difference / scale

            if np.isfinite(score):

                return float(
                    min(
                        score,
                        MAX_FEATURE_SCORE,
                    )
                )

    denominator = max(
        abs(median),
        ZERO_MAD_BASE,
    )

    increase_ratio = (
        difference / denominator
    )

    if increase_ratio <= 0:
        return 0.0

    score = (
        2.0
        + 1.5
        * np.log1p(
            increase_ratio
        )
    )

    if not np.isfinite(score):
        return MAX_FEATURE_SCORE

    return float(
        min(
            score,
            MAX_FEATURE_SCORE,
        )
    )


def aggregate_daily(
    frame: pd.DataFrame,
) -> pd.DataFrame:

    frame = frame.copy()

    frame["date"] = pd.to_datetime(
        frame["acq_date"],
        errors="coerce",
    ).dt.date

    frame["latitude_3"] = frame[
        "latitude"
    ].round(3)

    frame["longitude_3"] = frame[
        "longitude"
    ].round(3)

    frame["coordinate_id"] = (
        frame["latitude_3"].map(
            lambda x: f"{x:.3f}"
        )
        + "_"
        + frame["longitude_3"].map(
            lambda x: f"{x:.3f}"
        )
    )

    for column in [
        "frp",
        "bright_ti4",
    ]:
        frame[column] = pd.to_numeric(
            frame[column],
            errors="coerce",
        )

    grouped = (
        frame.groupby(
            [
                "coordinate_id",
                "latitude_3",
                "longitude_3",
                "date",
            ],
            as_index=False,
        )
        .agg(
            fire_count=(
                "coordinate_id",
                "size",
            ),
            avg_frp=(
                "frp",
                "mean",
            ),
            max_frp=(
                "frp",
                "max",
            ),
            avg_bright_ti4=(
                "bright_ti4",
                "mean",
            ),
            max_bright_ti4=(
                "bright_ti4",
                "max",
            ),
        )
    )

    grouped[
        [
            "avg_frp",
            "max_frp",
            "avg_bright_ti4",
            "max_bright_ti4",
        ]
    ] = grouped[
        [
            "avg_frp",
            "max_frp",
            "avg_bright_ti4",
            "max_bright_ti4",
        ]
    ].fillna(0.0)

    return grouped


def build_complete_baseline(
    daily: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> pd.DataFrame:

    history = daily[
        (
            daily["date"] >= start_date.date()
        )
        & (
            daily["date"] <= end_date.date()
        )
    ].copy()

    coordinates = (
        history[
            [
                "coordinate_id",
                "latitude_3",
                "longitude_3",
            ]
        ]
        .drop_duplicates()
    )

    dates = pd.DataFrame(
        {
            "date": pd.date_range(
                start_date,
                end_date,
                freq="D",
            ).date
        }
    )

    coordinates["_key"] = 1
    dates["_key"] = 1

    complete = coordinates.merge(
        dates,
        on="_key",
    ).drop(
        columns="_key"
    )

    complete = complete.merge(
        history,
        on=[
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "date",
        ],
        how="left",
    )

    complete[FEATURES] = complete[
        FEATURES
    ].fillna(0.0)

    return complete


def build_baseline_stats(
    baseline_daily: pd.DataFrame,
) -> dict[str, dict[str, tuple[float, float]]]:

    result = {}

    for coordinate_id, group in baseline_daily.groupby(
        "coordinate_id"
    ):

        result[coordinate_id] = {}

        for feature in FEATURES:

            values = group[
                feature
            ].to_numpy(
                dtype=float
            )

            result[coordinate_id][
                feature
            ] = (
                float(np.median(values)),
                mad(values),
            )

    return result


def score_test_day(
    current_daily: pd.DataFrame,
    stats,
) -> dict:

    anomaly_count = 0
    normal_count = 0
    new_location_count = 0
    high_count = 0
    medium_count = 0
    low_count = 0

    scores = []

    for _, row in current_daily.iterrows():

        coordinate_id = row[
            "coordinate_id"
        ]

        if coordinate_id not in stats:

            new_location_count += 1
            continue

        feature_scores = {}

        for feature in FEATURES:

            historical_median, historical_mad = (
                stats[coordinate_id][feature]
            )

            feature_scores[feature] = positive_score(
                current=float(row[feature]),
                median=historical_median,
                historical_mad=historical_mad,
            )

        weighted_score = sum(
            FEATURE_WEIGHTS[feature]
            * feature_scores[feature]
            for feature in FEATURES
        )

        weighted_score = float(
            min(
                max(
                    weighted_score,
                    0.0,
                ),
                MAX_FEATURE_SCORE,
            )
        )

        scores.append(
            weighted_score
        )

        if weighted_score >= ANOMALY_THRESHOLD:

            anomaly_count += 1

            if weighted_score >= HIGH_THRESHOLD:
                high_count += 1

            elif weighted_score >= MEDIUM_THRESHOLD:
                medium_count += 1

            else:
                low_count += 1

        else:

            normal_count += 1

    total = (
        anomaly_count
        + normal_count
        + new_location_count
    )

    return {
        "current_coordinates": total,
        "anomaly_count": anomaly_count,
        "normal_count": normal_count,
        "new_location_count": new_location_count,
        "high_count": high_count,
        "medium_count": medium_count,
        "low_count": low_count,
        "anomaly_rate": (
            anomaly_count / total
            if total > 0
            else 0.0
        ),
        "mean_score": (
            float(np.mean(scores))
            if scores
            else 0.0
        ),
        "max_score": (
            float(np.max(scores))
            if scores
            else 0.0
        ),
    }


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print("FIRMS COORDINATE ANOMALY BACKTEST")
    print("=" * 72)

    files = sorted(
        RAW_DIR.glob(
            "viirs_noaa21_nrt_*.csv"
        )
    )

    if not files:

        raise RuntimeError(
            f"No FIRMS files found in {RAW_DIR}"
        )

    frames = []

    for path in files:

        print(
            f"Reading: {path.name}"
        )

        frames.append(
            pd.read_csv(path)
        )

    raw = pd.concat(
        frames,
        ignore_index=True,
    )

    raw["acq_date"] = pd.to_datetime(
        raw["acq_date"],
        errors="coerce",
    )

    raw = raw.dropna(
        subset=[
            "acq_date",
            "latitude",
            "longitude",
        ]
    )

    daily = aggregate_daily(
        raw
    )

    min_date = pd.Timestamp(
        daily["date"].min()
    )

    max_date = pd.Timestamp(
        daily["date"].max()
    )

    first_test_date = (
        min_date
        + pd.Timedelta(days=30)
    )

    last_test_date = max_date

    test_dates = pd.date_range(
        first_test_date,
        last_test_date,
        freq="D",
    )

    results = []

    for test_date in test_dates:

        baseline_start = (
            test_date
            - pd.Timedelta(days=30)
        )

        baseline_end = (
            test_date
            - pd.Timedelta(days=1)
        )

        baseline_daily = build_complete_baseline(
            daily=daily,
            start_date=baseline_start,
            end_date=baseline_end,
        )

        current_daily = daily[
            daily["date"]
            == test_date.date()
        ].copy()

        if current_daily.empty:
            continue

        stats = build_baseline_stats(
            baseline_daily
        )

        metrics = score_test_day(
            current_daily=current_daily,
            stats=stats,
        )

        results.append(
            {
                "test_date": test_date.date(),
                "baseline_start": baseline_start.date(),
                "baseline_end": baseline_end.date(),
                **metrics,
            }
        )

        print(
            f"{test_date.date()} | "
            f"coords={metrics['current_coordinates']} | "
            f"anomalies={metrics['anomaly_count']} | "
            f"new={metrics['new_location_count']} | "
            f"max={metrics['max_score']:.4f}"
        )

    if not results:

        raise RuntimeError(
            "Backtest produced no evaluation windows."
        )

    result_df = pd.DataFrame(
        results
    )

    summary = pd.DataFrame(
        [
            {
                "backtest_windows": len(result_df),
                "mean_anomaly_rate": result_df[
                    "anomaly_rate"
                ].mean(),
                "median_anomaly_rate": result_df[
                    "anomaly_rate"
                ].median(),
                "mean_anomalies_per_window": result_df[
                    "anomaly_count"
                ].mean(),
                "mean_new_locations_per_window": result_df[
                    "new_location_count"
                ].mean(),
                "total_anomalies": result_df[
                    "anomaly_count"
                ].sum(),
                "total_high": result_df[
                    "high_count"
                ].sum(),
                "total_medium": result_df[
                    "medium_count"
                ].sum(),
                "total_low": result_df[
                    "low_count"
                ].sum(),
                "max_observed_score": result_df[
                    "max_score"
                ].max(),
                "mean_window_max_score": result_df[
                    "max_score"
                ].mean(),
                "anomaly_threshold": ANOMALY_THRESHOLD,
                "high_threshold": HIGH_THRESHOLD,
                "medium_threshold": MEDIUM_THRESHOLD,
            }
        ]
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    result_df.to_csv(
        BACKTEST_OUTPUT,
        index=False,
    )

    summary.to_csv(
        SUMMARY_OUTPUT,
        index=False,
    )

    print("\n" + "=" * 72)
    print("BACKTEST COMPLETE")
    print("=" * 72)

    print(
        f"Windows              : {len(result_df):,}"
    )

    print(
        f"Mean anomaly rate    : "
        f"{result_df['anomaly_rate'].mean():.4f}"
    )

    print(
        f"Mean anomalies/day   : "
        f"{result_df['anomaly_count'].mean():.2f}"
    )

    print(
        f"Total anomalies      : "
        f"{result_df['anomaly_count'].sum():,}"
    )

    print(
        f"Total HIGH           : "
        f"{result_df['high_count'].sum():,}"
    )

    print(
        f"Total MEDIUM         : "
        f"{result_df['medium_count'].sum():,}"
    )

    print(
        f"Max observed score   : "
        f"{result_df['max_score'].max():.4f}"
    )

    print(
        f"\nDetailed output      : {BACKTEST_OUTPUT}"
    )

    print(
        f"Summary output       : {SUMMARY_OUTPUT}"
    )

    return 0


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