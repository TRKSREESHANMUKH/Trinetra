"""
FIRMS Anomaly Preprocessing

Transforms the rolling raw FIRMS snapshots into:

    data/processed/firms/anomaly/
        baseline_daily.csv
        current_24h.csv
        preprocess_metadata.csv

Temporal design
---------------
Current:
    latest observation - 24 hours -> latest observation

Baseline:
    30 complete calendar days ending on the calendar day BEFORE
    the calendar day containing current_start.

This guarantees that the baseline does not overlap the rolling
24-hour inference window.

Industry data is never used.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
)


# =====================================================================
# CONFIGURATION
# =====================================================================

REQUIRED_COLUMNS = {
    "latitude",
    "longitude",
    "bright_ti4",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "bright_ti5",
    "frp",
    "daynight",
}

DB_NAME = "industrial_thermal_intelligence"

DB_HOST = os.getenv(
    "POSTGRES_HOST",
    "localhost",
)

DB_PORT = int(
    os.getenv(
        "POSTGRES_PORT",
        "5432",
    )
)

DB_USER = os.getenv(
    "POSTGRES_USER",
    "postgres",
)

DB_PASSWORD = os.getenv(
    "POSTGRES_PASSWORD"
)

COORD_DECIMALS = 3

BASELINE_DAYS = 30

CURRENT_HOURS = 24


# =====================================================================
# DATABASE
# =====================================================================

def get_connection():

    if not DB_PASSWORD:

        raise RuntimeError(
            "POSTGRES_PASSWORD is not set."
        )

    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )


def discover_boundary_column(
    connection,
) -> str:

    query = """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'reference'
          AND table_name = 'india_boundary'
          AND udt_name = 'geometry'
        ORDER BY ordinal_position;
    """

    with connection.cursor() as cursor:

        cursor.execute(query)

        rows = cursor.fetchall()

    if not rows:

        raise RuntimeError(
            "No geometry column found in "
            "reference.india_boundary."
        )

    if len(rows) > 1:

        raise RuntimeError(
            "Multiple geometry columns found in "
            "reference.india_boundary."
        )

    return rows[0][0]


def validate_india_boundary(
    connection,
    geometry_column: str,
) -> None:

    query = f"""
        SELECT
            COUNT(*) AS row_count,
            MIN(ST_SRID({geometry_column})) AS srid,
            MIN(GeometryType({geometry_column})) AS geometry_type,
            BOOL_AND(
                ST_IsValid({geometry_column})
            ) AS all_valid,
            BOOL_AND(
                NOT ST_IsEmpty({geometry_column})
            ) AS all_nonempty
        FROM reference.india_boundary;
    """

    with connection.cursor() as cursor:

        cursor.execute(query)

        row = cursor.fetchone()

    (
        row_count,
        srid,
        geometry_type,
        all_valid,
        all_nonempty,
    ) = row

    if row_count != 1:

        raise RuntimeError(
            "reference.india_boundary must contain exactly one row."
        )

    if srid != 4326:

        raise RuntimeError(
            f"India boundary SRID must be 4326, got {srid}."
        )

    if geometry_type not in {
        "POLYGON",
        "MULTIPOLYGON",
    }:

        raise RuntimeError(
            f"Unexpected India boundary geometry type: "
            f"{geometry_type}"
        )

    if not all_valid:

        raise RuntimeError(
            "India boundary geometry is invalid."
        )

    if not all_nonempty:

        raise RuntimeError(
            "India boundary geometry is empty."
        )


def filter_india(
    frame: pd.DataFrame,
    connection,
    geometry_column: str,
) -> pd.DataFrame:

    if frame.empty:

        return frame.copy()

    temp_table = (
        "tmp_firms_anomaly_points"
    )

    with connection.cursor() as cursor:

        cursor.execute(
            f"""
            DROP TABLE IF EXISTS {temp_table};

            CREATE TEMP TABLE {temp_table} (
                row_id BIGINT,
                latitude DOUBLE PRECISION,
                longitude DOUBLE PRECISION
            );
            """
        )

        records = [
            (
                int(index),
                float(row.latitude),
                float(row.longitude),
            )
            for index, row in frame[
                [
                    "latitude",
                    "longitude",
                ]
            ].iterrows()
        ]

        execute_values(
            cursor,
            f"""
            INSERT INTO {temp_table}
                (
                    row_id,
                    latitude,
                    longitude
                )
            VALUES %s
            """,
            records,
        )

        query = f"""
            SELECT
                p.row_id
            FROM {temp_table} p
            JOIN reference.india_boundary b
              ON ST_Covers(
                    b.{geometry_column},
                    ST_SetSRID(
                        ST_Point(
                            p.longitude,
                            p.latitude
                        ),
                        4326
                    )
                );
        """

        cursor.execute(query)

        valid_ids = {
            int(row[0])
            for row in cursor.fetchall()
        }

    return frame[
        frame.index.isin(valid_ids)
    ].copy()


# =====================================================================
# LOAD
# =====================================================================

def load_all_snapshots() -> pd.DataFrame:

    if not INPUT_DIR.exists():

        raise RuntimeError(
            f"Input directory does not exist:\n{INPUT_DIR}"
        )

    files = sorted(
        INPUT_DIR.glob("*.csv")
    )

    if not files:

        raise RuntimeError(
            "No FIRMS anomaly-history CSV files found:\n"
            f"{INPUT_DIR}"
        )

    print(
        f"Found {len(files)} FIRMS snapshot files."
    )

    frames = []

    for path in files:

        print(
            f"Reading: {path.name}"
        )

        frame = pd.read_csv(
            path
        )

        missing = (
            REQUIRED_COLUMNS
            - set(frame.columns)
        )

        if missing:

            raise RuntimeError(
                f"{path.name} is missing columns: "
                f"{sorted(missing)}"
            )

        frame[
            "source_snapshot"
        ] = path.name

        frames.append(
            frame
        )

    result = pd.concat(
        frames,
        ignore_index=True,
    )

    print(
        f"Total raw records loaded: "
        f"{len(result):,}"
    )

    return result


# =====================================================================
# CLEAN
# =====================================================================

def clean_firms(
    frame: pd.DataFrame,
) -> pd.DataFrame:

    df = frame.copy()

    numeric_columns = [
        "latitude",
        "longitude",
        "bright_ti4",
        "bright_ti5",
        "frp",
    ]

    for column in numeric_columns:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce",
        )

    df["acq_date"] = pd.to_datetime(
        df["acq_date"],
        errors="coerce",
    )

    time_text = (
        df["acq_time"]
        .astype(str)
        .str.replace(
            r"\.0$",
            "",
            regex=True,
        )
        .str.zfill(4)
    )

    time_parsed = pd.to_datetime(
        time_text,
        format="%H%M",
        errors="coerce",
    )

    df["acquisition_ts"] = (
        df["acq_date"]
        + pd.to_timedelta(
            time_parsed.dt.hour,
            unit="h",
        )
        + pd.to_timedelta(
            time_parsed.dt.minute,
            unit="m",
        )
    )

    df = df.dropna(
        subset=[
            "latitude",
            "longitude",
            "acquisition_ts",
        ]
    )

    df = df[
        df["latitude"].between(
            -90,
            90,
        )
        &
        df["longitude"].between(
            -180,
            180,
        )
    ]

    df = df.drop_duplicates(
        subset=[
            "latitude",
            "longitude",
            "acquisition_ts",
            "satellite",
            "instrument",
            "frp",
            "bright_ti4",
        ],
        keep="first",
    )

    df["latitude_3"] = (
        df["latitude"]
        .round(
            COORD_DECIMALS
        )
    )

    df["longitude_3"] = (
        df["longitude"]
        .round(
            COORD_DECIMALS
        )
    )

    df["coordinate_id"] = (
        df["latitude_3"].map(
            lambda value:
            f"{value:.3f}"
        )
        + "_"
        +
        df["longitude_3"].map(
            lambda value:
            f"{value:.3f}"
        )
    )

    df["acquisition_date"] = (
        df["acquisition_ts"]
        .dt.floor("D")
    )

    return df.reset_index(
        drop=True
    )


# =====================================================================
# BASELINE DAILY
# =====================================================================

def aggregate_baseline_daily(
    frame: pd.DataFrame,
) -> pd.DataFrame:

    if frame.empty:

        return pd.DataFrame(
            columns=[
                "coordinate_id",
                "latitude_3",
                "longitude_3",
                "date",
                "fire_count",
                "avg_frp",
                "max_frp",
                "avg_bright_ti4",
                "max_bright_ti4",
                "avg_bright_ti5",
                "max_bright_ti5",
                "day_count",
                "night_count",
            ]
        )

    result = (
        frame.groupby(
            [
                "coordinate_id",
                "latitude_3",
                "longitude_3",
                "acquisition_date",
            ],
            dropna=False,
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
            avg_bright_ti5=(
                "bright_ti5",
                "mean",
            ),
            max_bright_ti5=(
                "bright_ti5",
                "max",
            ),
            day_count=(
                "daynight",
                lambda values:
                values.astype(str)
                .str.upper()
                .eq("D")
                .sum(),
            ),
            night_count=(
                "daynight",
                lambda values:
                values.astype(str)
                .str.upper()
                .eq("N")
                .sum(),
            ),
        )
        .reset_index()
        .rename(
            columns={
                "acquisition_date": "date"
            }
        )
    )

    return result


# =====================================================================
# CURRENT 24H
# =====================================================================

def aggregate_current_24h(
    frame: pd.DataFrame,
) -> pd.DataFrame:

    if frame.empty:

        return pd.DataFrame(
            columns=[
                "coordinate_id",
                "latitude_3",
                "longitude_3",
                "window_start",
                "window_end",
                "fire_count",
                "avg_frp",
                "max_frp",
                "avg_bright_ti4",
                "max_bright_ti4",
                "avg_bright_ti5",
                "max_bright_ti5",
                "day_count",
                "night_count",
            ]
        )

    latest_ts = (
        frame["acquisition_ts"]
        .max()
    )

    window_start = (
        latest_ts
        - pd.Timedelta(
            hours=CURRENT_HOURS
        )
    )

    current = frame[
        (
            frame["acquisition_ts"]
            > window_start
        )
        &
        (
            frame["acquisition_ts"]
            <= latest_ts
        )
    ].copy()

    if current.empty:

        return pd.DataFrame()

    result = (
        current.groupby(
            [
                "coordinate_id",
                "latitude_3",
                "longitude_3",
            ],
            dropna=False,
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
            avg_bright_ti5=(
                "bright_ti5",
                "mean",
            ),
            max_bright_ti5=(
                "bright_ti5",
                "max",
            ),
            day_count=(
                "daynight",
                lambda values:
                values.astype(str)
                .str.upper()
                .eq("D")
                .sum(),
            ),
            night_count=(
                "daynight",
                lambda values:
                values.astype(str)
                .str.upper()
                .eq("N")
                .sum(),
            ),
        )
        .reset_index()
    )

    result["window_start"] = (
        window_start
    )

    result["window_end"] = (
        latest_ts
    )

    result = result[
        [
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "window_start",
            "window_end",
            "fire_count",
            "avg_frp",
            "max_frp",
            "avg_bright_ti4",
            "max_bright_ti4",
            "avg_bright_ti5",
            "max_bright_ti5",
            "day_count",
            "night_count",
        ]
    ]

    return result.sort_values(
        "coordinate_id"
    ).reset_index(
        drop=True
    )


# =====================================================================
# EXACT 30-DAY BASELINE GRID
# =====================================================================

def create_30_day_baseline(
    daily: pd.DataFrame,
    baseline_start: pd.Timestamp,
    baseline_end: pd.Timestamp,
) -> pd.DataFrame:

    if daily.empty:

        return daily.copy()

    dates = pd.date_range(
        start=baseline_start,
        end=baseline_end,
        freq="D",
    )

    if len(dates) != BASELINE_DAYS:

        raise RuntimeError(
            "Baseline date range does not contain exactly "
            f"{BASELINE_DAYS} days."
        )

    coordinates = (
        daily[
            [
                "coordinate_id",
                "latitude_3",
                "longitude_3",
            ]
        ]
        .drop_duplicates()
        .reset_index(
            drop=True
        )
    )

    date_frame = pd.DataFrame(
        {
            "date": dates
        }
    )

    coordinates["_grid"] = 1
    date_frame["_grid"] = 1

    grid = (
        coordinates
        .merge(
            date_frame,
            on="_grid",
        )
        .drop(
            columns="_grid"
        )
    )

    result = grid.merge(
        daily,
        on=[
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "date",
        ],
        how="left",
    )

    zero_columns = [
        "fire_count",
        "avg_frp",
        "max_frp",
        "avg_bright_ti4",
        "max_bright_ti4",
        "avg_bright_ti5",
        "max_bright_ti5",
        "day_count",
        "night_count",
    ]

    result[
        zero_columns
    ] = result[
        zero_columns
    ].fillna(0)

    result = result.sort_values(
        [
            "coordinate_id",
            "date",
        ]
    ).reset_index(
        drop=True
    )

    expected_rows = (
        len(coordinates)
        * BASELINE_DAYS
    )

    if len(result) != expected_rows:

        raise RuntimeError(
            "Baseline row-count validation failed. "
            f"Expected {expected_rows:,}, "
            f"got {len(result):,}."
        )

    return result


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "FIRMS 30-DAY ANOMALY PREPROCESSING"
    )
    print("=" * 72)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # ---------------------------------------------------------------
    # Load + clean
    # ---------------------------------------------------------------

    df = load_all_snapshots()

    df = clean_firms(
        df
    )

    print(
        f"Records after basic validation: "
        f"{len(df):,}"
    )

    if df.empty:

        raise RuntimeError(
            "No valid FIRMS observations remain."
        )

    latest_ts = (
        df["acquisition_ts"]
        .max()
    )

    print(
        f"Latest FIRMS observation: "
        f"{latest_ts}"
    )

    # ---------------------------------------------------------------
    # Current rolling 24h
    # ---------------------------------------------------------------

    current_start = (
        latest_ts
        - pd.Timedelta(
            hours=CURRENT_HOURS
        )
    )

    print(
        f"Current 24h window: "
        f"{current_start} -> {latest_ts}"
    )

    # ---------------------------------------------------------------
    # Non-overlapping baseline
    #
    # Example:
    # current start = 2026-09-07 20:57
    #
    # baseline = 2026-08-08 -> 2026-09-06
    #
    # Sep 7 belongs to the transition/current period and is therefore
    # excluded from the baseline.
    # ---------------------------------------------------------------

    baseline_end = (
        current_start.normalize()
        - pd.Timedelta(
            days=1
        )
    )

    baseline_start = (
        baseline_end
        - pd.Timedelta(
            days=BASELINE_DAYS - 1
        )
    )

    print(
        f"Baseline dates: "
        f"{baseline_start.date()} -> "
        f"{baseline_end.date()}"
    )

    # ---------------------------------------------------------------
    # Temporal split
    # ---------------------------------------------------------------

    baseline_raw = df[
        (
            df["acquisition_ts"]
            >= baseline_start
        )
        &
        (
            df["acquisition_ts"]
            < (
                baseline_end
                + pd.Timedelta(days=1)
            )
        )
    ].copy()

    current_raw = df[
        (
            df["acquisition_ts"]
            > current_start
        )
        &
        (
            df["acquisition_ts"]
            <= latest_ts
        )
    ].copy()

    print(
        f"Baseline raw rows: "
        f"{len(baseline_raw):,}"
    )

    print(
        f"Current 24h raw rows: "
        f"{len(current_raw):,}"
    )

    # ---------------------------------------------------------------
    # India filtering
    # ---------------------------------------------------------------

    print(
        "\nValidating India boundary..."
    )

    connection = get_connection()

    try:

        geometry_column = (
            discover_boundary_column(
                connection
            )
        )

        validate_india_boundary(
            connection,
            geometry_column,
        )

        print(
            "India boundary validated."
        )

        print(
            "Filtering baseline to India..."
        )

        baseline_raw = filter_india(
            baseline_raw,
            connection,
            geometry_column,
        )

        print(
            "Filtering current 24h to India..."
        )

        current_raw = filter_india(
            current_raw,
            connection,
            geometry_column,
        )

    finally:

        connection.close()

    print(
        f"Baseline India rows: "
        f"{len(baseline_raw):,}"
    )

    print(
        f"Current India rows: "
        f"{len(current_raw):,}"
    )

    # ---------------------------------------------------------------
    # Aggregate baseline
    # ---------------------------------------------------------------

    baseline_daily = (
        aggregate_baseline_daily(
            baseline_raw
        )
    )

    baseline_daily = (
        create_30_day_baseline(
            baseline_daily,
            baseline_start,
            baseline_end,
        )
    )

    # ---------------------------------------------------------------
    # Aggregate current
    # ---------------------------------------------------------------

    current_24h = (
        aggregate_current_24h(
            current_raw
        )
    )

    # ---------------------------------------------------------------
    # Validation
    # ---------------------------------------------------------------

    baseline_coordinate_count = (
        baseline_daily[
            "coordinate_id"
        ].nunique()
        if not baseline_daily.empty
        else 0
    )

    current_coordinate_count = (
        current_24h[
            "coordinate_id"
        ].nunique()
        if not current_24h.empty
        else 0
    )

    if len(current_24h) != current_coordinate_count:

        raise RuntimeError(
            "Current 24h output contains duplicate coordinates."
        )

    expected_baseline_rows = (
        baseline_coordinate_count
        * BASELINE_DAYS
    )

    if len(baseline_daily) != expected_baseline_rows:

        raise RuntimeError(
            "Final baseline validation failed. "
            f"Expected {expected_baseline_rows:,}, "
            f"got {len(baseline_daily):,}."
        )

    # ---------------------------------------------------------------
    # Final temporal leakage validation
    # ---------------------------------------------------------------

    baseline_max_timestamp = (
        baseline_end
        + pd.Timedelta(days=1)
        - pd.Timedelta(microseconds=1)
    )

    if baseline_max_timestamp >= current_start:

        raise RuntimeError(
            "Temporal leakage detected: "
            "baseline overlaps current inference window."
        )

    # ---------------------------------------------------------------
    # Outputs
    # ---------------------------------------------------------------

    baseline_output = (
        OUTPUT_DIR
        / "baseline_daily.csv"
    )

    current_output = (
        OUTPUT_DIR
        / "current_24h.csv"
    )

    metadata_output = (
        OUTPUT_DIR
        / "preprocess_metadata.csv"
    )

    baseline_daily.to_csv(
        baseline_output,
        index=False,
    )

    current_24h.to_csv(
        current_output,
        index=False,
    )

    metadata = pd.DataFrame(
        [
            {
                "latest_timestamp": latest_ts,
                "baseline_start": baseline_start,
                "baseline_end": baseline_end,
                "baseline_days": BASELINE_DAYS,
                "current_start": current_start,
                "current_end": latest_ts,
                "current_hours": CURRENT_HOURS,
                "baseline_raw_rows": len(
                    baseline_raw
                ),
                "current_raw_rows": len(
                    current_raw
                ),
                "baseline_daily_rows": len(
                    baseline_daily
                ),
                "current_24h_rows": len(
                    current_24h
                ),
                "baseline_coordinates": (
                    baseline_coordinate_count
                ),
                "current_coordinates": (
                    current_coordinate_count
                ),
                "temporal_overlap": False,
            }
        ]
    )

    metadata.to_csv(
        metadata_output,
        index=False,
    )

    # ---------------------------------------------------------------
    # Final report
    # ---------------------------------------------------------------

    print("\n" + "=" * 72)
    print(
        "PREPROCESSING COMPLETE"
    )
    print("=" * 72)

    print(
        f"Baseline coords : "
        f"{baseline_coordinate_count:,}"
    )

    print(
        f"Baseline days   : "
        f"{BASELINE_DAYS}"
    )

    print(
        f"Baseline rows   : "
        f"{len(baseline_daily):,}"
    )

    print(
        f"Current coords  : "
        f"{current_coordinate_count:,}"
    )

    print(
        f"Current rows    : "
        f"{len(current_24h):,}"
    )

    print(
        f"Temporal overlap: "
        f"False"
    )

    print(
        f"Baseline output : "
        f"{baseline_output}"
    )

    print(
        f"Current output  : "
        f"{current_output}"
    )

    print(
        f"Metadata        : "
        f"{metadata_output}"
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