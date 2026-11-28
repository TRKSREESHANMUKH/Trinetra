"""
FIRMS Combined Anomaly -> Industrial Facility Spatial Matching

Purpose
-------
Match FINAL FIRMS anomaly coordinates from the combined ML/statistical
anomaly detector against the current industrial facility layer.

Input
-----
data/output/firms/anomaly/combined_anomaly_results.csv

Only records with:

    final_status = ANOMALY

are matched.

Database source
---------------
core.v_current_facility_locations

Output
------
data/output/firms/anomaly/industry_matches.csv
data/output/firms/anomaly/industry_match_summary.csv

Important
---------
- Robust + ML anomaly detection happens BEFORE this stage.
- Industry information is NOT used for anomaly scoring.
- NEW_LOCATION records are excluded.
- PostgreSQL/PostGIS performs spatial matching.
- Matching uses geography and meters.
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

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ANOMALY_INPUT = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
    / "combined_anomaly_results.csv"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

MATCH_OUTPUT = (
    OUTPUT_DIR
    / "industry_matches.csv"
)

SUMMARY_OUTPUT = (
    OUTPUT_DIR
    / "industry_match_summary.csv"
)


# =====================================================================
# DATABASE CONFIGURATION
# =====================================================================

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


# =====================================================================
# MATCH CONFIGURATION
# =====================================================================

MATCH_RADIUS_METERS = 375

MAX_MATCHES_PER_ANOMALY = 5


# =====================================================================
# DATABASE CONNECTION
# =====================================================================

def get_connection():
    """
    Create PostgreSQL connection.
    """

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


# =====================================================================
# INPUT VALIDATION
# =====================================================================

def load_anomalies() -> pd.DataFrame:
    """
    Load the combined anomaly output and retain only final anomalies.
    """

    if not ANOMALY_INPUT.exists():

        raise RuntimeError(
            "Combined anomaly result file not found:\n"
            f"{ANOMALY_INPUT}"
        )

    df = pd.read_csv(
        ANOMALY_INPUT
    )

    required = {
        "coordinate_id",
        "latitude",
        "longitude",
        "final_status",
        "final_severity",
        "combined_score",
        "anomaly_reason",
    }

    missing = (
        required
        - set(df.columns)
    )

    if missing:

        raise RuntimeError(
            "Combined anomaly results are missing columns: "
            f"{sorted(missing)}"
        )

    anomalies = df[
        df["final_status"]
        == "ANOMALY"
    ].copy()

    if anomalies.empty:

        print(
            "No FINAL ANOMALY records available for matching."
        )

        return anomalies

    anomalies["latitude"] = pd.to_numeric(
        anomalies["latitude"],
        errors="coerce",
    )

    anomalies["longitude"] = pd.to_numeric(
        anomalies["longitude"],
        errors="coerce",
    )

    anomalies["combined_score"] = pd.to_numeric(
        anomalies["combined_score"],
        errors="coerce",
    )

    anomalies = anomalies.dropna(
        subset=[
            "latitude",
            "longitude",
            "combined_score",
        ]
    )

    if anomalies[
        "coordinate_id"
    ].duplicated().any():

        raise RuntimeError(
            "Combined anomaly results contain duplicate "
            "coordinate IDs."
        )

    anomalies = anomalies.reset_index(
        drop=True
    )

    return anomalies


# =====================================================================
# FACILITY SCHEMA VALIDATION
# =====================================================================

def validate_facility_view(
    connection,
) -> None:
    """
    Confirm that the selected facility view contains
    the expected fields.
    """

    query = """
        SELECT
            column_name
        FROM information_schema.columns
        WHERE table_schema = 'core'
          AND table_name = 'v_current_facility_locations'
        ORDER BY ordinal_position;
    """

    with connection.cursor() as cursor:

        cursor.execute(
            query
        )

        columns = {
            row[0]
            for row in cursor.fetchall()
        }

    required = {
        "facility_id",
        "facility_code",
        "facility_name",
        "facility_level",
        "latitude",
        "longitude",
    }

    missing = (
        required
        - columns
    )

    if missing:

        raise RuntimeError(
            "core.v_current_facility_locations is missing "
            f"required columns: {sorted(missing)}"
        )


# =====================================================================
# SPATIAL MATCHING
# =====================================================================

def match_anomalies(
    connection,
    anomalies: pd.DataFrame,
) -> pd.DataFrame:
    """
    Match final anomalies to nearby industrial facilities.

    PostGIS geography is used so MATCH_RADIUS_METERS is interpreted
    directly in meters.
    """

    if anomalies.empty:

        return pd.DataFrame(
            columns=[
                "coordinate_id",
                "latitude",
                "longitude",
                "final_severity",
                "combined_score",
                "anomaly_reason",
                "facility_id",
                "facility_code",
                "facility_name",
                "facility_level",
                "facility_latitude",
                "facility_longitude",
                "distance_m",
                "match_rank",
                "match_radius_m",
            ]
        )

    records = []

    for _, row in anomalies.iterrows():

        records.append(
            (
                str(
                    row["coordinate_id"]
                ),
                float(
                    row["latitude"]
                ),
                float(
                    row["longitude"]
                ),
                str(
                    row["final_severity"]
                ),
                float(
                    row["combined_score"]
                ),
                str(
                    row["anomaly_reason"]
                ),
            )
        )

    with connection.cursor() as cursor:

        # -------------------------------------------------------------
        # Temporary anomaly table
        # -------------------------------------------------------------

        cursor.execute(
            """
            DROP TABLE IF EXISTS
                tmp_firms_combined_anomalies;
            """
        )

        cursor.execute(
            """
            CREATE TEMP TABLE tmp_firms_combined_anomalies (
                coordinate_id TEXT,
                latitude DOUBLE PRECISION,
                longitude DOUBLE PRECISION,
                final_severity TEXT,
                combined_score DOUBLE PRECISION,
                anomaly_reason TEXT
            );
            """
        )

        execute_values(
            cursor,
            """
            INSERT INTO tmp_firms_combined_anomalies
                (
                    coordinate_id,
                    latitude,
                    longitude,
                    final_severity,
                    combined_score,
                    anomaly_reason
                )
            VALUES %s
            """,
            records,
        )

        # -------------------------------------------------------------
        # PostGIS matching
        # -------------------------------------------------------------

        query = f"""
            WITH anomaly_points AS (
                SELECT
                    coordinate_id,
                    latitude,
                    longitude,
                    final_severity,
                    combined_score,
                    anomaly_reason,

                    ST_SetSRID(
                        ST_Point(
                            longitude,
                            latitude
                        ),
                        4326
                    )::geography AS point_geog

                FROM tmp_firms_combined_anomalies
            ),

            facilities AS (
                SELECT
                    facility_id,
                    facility_code,
                    facility_name,
                    facility_level,
                    latitude,
                    longitude,

                    ST_SetSRID(
                        ST_Point(
                            longitude,
                            latitude
                        ),
                        4326
                    )::geography AS facility_geog

                FROM core.v_current_facility_locations

                WHERE latitude IS NOT NULL
                  AND longitude IS NOT NULL
                  AND latitude BETWEEN -90 AND 90
                  AND longitude BETWEEN -180 AND 180
            ),

            nearby AS (
                SELECT
                    a.coordinate_id,
                    a.latitude,
                    a.longitude,
                    a.final_severity,
                    a.combined_score,
                    a.anomaly_reason,

                    f.facility_id,
                    f.facility_code,
                    f.facility_name,
                    f.facility_level,
                    f.latitude AS facility_latitude,
                    f.longitude AS facility_longitude,

                    ST_Distance(
                        a.point_geog,
                        f.facility_geog
                    ) AS distance_m

                FROM anomaly_points a

                JOIN facilities f
                  ON ST_DWithin(
                        a.point_geog,
                        f.facility_geog,
                        {MATCH_RADIUS_METERS}
                     )
            ),

            ranked AS (
                SELECT
                    *,
                    ROW_NUMBER() OVER (
                        PARTITION BY coordinate_id
                        ORDER BY
                            distance_m ASC,
                            facility_id ASC
                    ) AS match_rank

                FROM nearby
            )

            SELECT
                coordinate_id,
                latitude,
                longitude,
                final_severity,
                combined_score,
                anomaly_reason,

                facility_id,
                facility_code,
                facility_name,
                facility_level,

                facility_latitude,
                facility_longitude,

                ROUND(
                    distance_m::numeric,
                    2
                ) AS distance_m,

                match_rank,

                {MATCH_RADIUS_METERS}
                    AS match_radius_m

            FROM ranked

            WHERE match_rank <=
                {MAX_MATCHES_PER_ANOMALY}

            ORDER BY
                CASE final_severity
                    WHEN 'HIGH' THEN 1
                    WHEN 'MEDIUM' THEN 2
                    WHEN 'LOW' THEN 3
                    ELSE 4
                END,

                combined_score DESC,
                distance_m ASC;
        """

        cursor.execute(
            query
        )

        rows = cursor.fetchall()

    columns = [
        "coordinate_id",
        "latitude",
        "longitude",
        "final_severity",
        "combined_score",
        "anomaly_reason",
        "facility_id",
        "facility_code",
        "facility_name",
        "facility_level",
        "facility_latitude",
        "facility_longitude",
        "distance_m",
        "match_rank",
        "match_radius_m",
    ]

    return pd.DataFrame(
        rows,
        columns=columns,
    )


# =====================================================================
# SUMMARY
# =====================================================================

def create_summary(
    anomalies: pd.DataFrame,
    matches: pd.DataFrame,
) -> pd.DataFrame:

    total_anomalies = len(
        anomalies
    )

    matched_coordinates = (
        matches[
            "coordinate_id"
        ].nunique()
        if not matches.empty
        else 0
    )

    unmatched_coordinates = (
        total_anomalies
        - matched_coordinates
    )

    total_facility_matches = (
        len(matches)
    )

    high_anomalies = int(
        (
            anomalies[
                "final_severity"
            ]
            == "HIGH"
        ).sum()
    )

    medium_anomalies = int(
        (
            anomalies[
                "final_severity"
            ]
            == "MEDIUM"
        ).sum()
    )

    low_anomalies = int(
        (
            anomalies[
                "final_severity"
            ]
            == "LOW"
        ).sum()
    )

    match_rate = (
        matched_coordinates
        / total_anomalies
        if total_anomalies > 0
        else 0.0
    )

    nearest_distance = (
        float(
            matches[
                "distance_m"
            ].min()
        )
        if not matches.empty
        else None
    )

    return pd.DataFrame(
        [
            {
                "total_anomalies":
                    total_anomalies,

                "high_anomalies":
                    high_anomalies,

                "medium_anomalies":
                    medium_anomalies,

                "low_anomalies":
                    low_anomalies,

                "matched_anomaly_coordinates":
                    matched_coordinates,

                "unmatched_anomaly_coordinates":
                    unmatched_coordinates,

                "total_facility_matches":
                    total_facility_matches,

                "coordinate_match_rate":
                    round(
                        match_rate,
                        6,
                    ),

                "match_radius_m":
                    MATCH_RADIUS_METERS,

                "max_matches_per_anomaly":
                    MAX_MATCHES_PER_ANOMALY,

                "nearest_facility_distance_m":
                    nearest_distance,
            }
        ]
    )


# =====================================================================
# EMPTY OUTPUT HANDLING
# =====================================================================

def write_empty_outputs() -> None:

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    empty_matches = pd.DataFrame(
        columns=[
            "coordinate_id",
            "latitude",
            "longitude",
            "final_severity",
            "combined_score",
            "anomaly_reason",
            "facility_id",
            "facility_code",
            "facility_name",
            "facility_level",
            "facility_latitude",
            "facility_longitude",
            "distance_m",
            "match_rank",
            "match_radius_m",
        ]
    )

    empty_matches.to_csv(
        MATCH_OUTPUT,
        index=False,
    )

    summary = pd.DataFrame(
        [
            {
                "total_anomalies": 0,
                "high_anomalies": 0,
                "medium_anomalies": 0,
                "low_anomalies": 0,
                "matched_anomaly_coordinates": 0,
                "unmatched_anomaly_coordinates": 0,
                "total_facility_matches": 0,
                "coordinate_match_rate": 0.0,
                "match_radius_m":
                    MATCH_RADIUS_METERS,
                "max_matches_per_anomaly":
                    MAX_MATCHES_PER_ANOMALY,
                "nearest_facility_distance_m":
                    None,
            }
        ]
    )

    summary.to_csv(
        SUMMARY_OUTPUT,
        index=False,
    )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print(
        "=" * 72
    )

    print(
        "FIRMS COMBINED ANOMALY -> INDUSTRIAL FACILITY MATCHING"
    )

    print(
        "=" * 72
    )

    print(
        f"Anomaly input : "
        f"{ANOMALY_INPUT}"
    )

    print(
        "Facility source: "
        "core.v_current_facility_locations"
    )

    print(
        f"Radius        : "
        f"{MATCH_RADIUS_METERS} m"
    )

    print(
        f"Max matches   : "
        f"{MAX_MATCHES_PER_ANOMALY}"
    )

    # ---------------------------------------------------------------
    # Load final anomalies
    # ---------------------------------------------------------------

    anomalies = load_anomalies()

    print(
        f"FINAL ANOMALY coordinates: "
        f"{len(anomalies):,}"
    )

    if anomalies.empty:

        write_empty_outputs()

        print(
            "\nNo final anomalies to match."
        )

        return 0

    # ---------------------------------------------------------------
    # Database
    # ---------------------------------------------------------------

    connection = get_connection()

    try:

        validate_facility_view(
            connection
        )

        print(
            "Facility view validated."
        )

        print(
            "\nRunning PostGIS spatial matching..."
        )

        matches = match_anomalies(
            connection,
            anomalies,
        )

    finally:

        connection.close()

    # ---------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------

    summary = create_summary(
        anomalies,
        matches,
    )

    # ---------------------------------------------------------------
    # Write outputs
    # ---------------------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    matches.to_csv(
        MATCH_OUTPUT,
        index=False,
    )

    summary.to_csv(
        SUMMARY_OUTPUT,
        index=False,
    )

    # ---------------------------------------------------------------
    # Counts
    # ---------------------------------------------------------------

    matched_coordinates = (
        matches[
            "coordinate_id"
        ].nunique()
        if not matches.empty
        else 0
    )

    unmatched_coordinates = (
        len(anomalies)
        - matched_coordinates
    )

    # ---------------------------------------------------------------
    # Final output
    # ---------------------------------------------------------------

    print(
        "\n"
        + "=" * 72
    )

    print(
        "INDUSTRY MATCHING COMPLETE"
    )

    print(
        "=" * 72
    )

    print(
        f"Final anomalies         : "
        f"{len(anomalies):,}"
    )

    print(
        f"Matched coordinates     : "
        f"{matched_coordinates:,}"
    )

    print(
        f"Unmatched coordinates   : "
        f"{unmatched_coordinates:,}"
    )

    print(
        f"Facility matches        : "
        f"{len(matches):,}"
    )

    print(
        f"Match radius            : "
        f"{MATCH_RADIUS_METERS} m"
    )

    print(
        f"Matches output          : "
        f"{MATCH_OUTPUT}"
    )

    print(
        f"Summary output          : "
        f"{SUMMARY_OUTPUT}"
    )

    # ---------------------------------------------------------------
    # Top matches
    # ---------------------------------------------------------------

    if not matches.empty:

        print(
            "\nTOP FINAL ANOMALY -> FACILITY MATCHES"
        )

        print(
            "-" * 72
        )

        for _, row in matches.head(
            10
        ).iterrows():

            print(
                f"{row['coordinate_id']} | "
                f"{row['final_severity']} | "
                f"score={row['combined_score']:.4f} | "
                f"reason={row['anomaly_reason']} | "
                f"{row['facility_name']} | "
                f"{row['distance_m']} m"
            )

    else:

        print(
            "\nNo industrial facilities found "
            f"within {MATCH_RADIUS_METERS} m."
        )

    print(
        "\nIndustry information was used ONLY "
        "for post-anomaly spatial matching."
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
