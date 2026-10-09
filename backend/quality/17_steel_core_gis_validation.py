from __future__ import annotations

import os
import sys
from datetime import datetime

import psycopg2


# ============================================================
# STEP 17 — STEEL CORE / GIS VALIDATION
#
# Reads:
#   core.facilities
#   core.facility_category_map
#   core.facility_categories
#   core.facility_coordinates
#   core.facility_geometries
#   core.facility_sources
#   core.facility_units
#   core.steel_plant_details
#
# Validates:
#   - Steel facility count
#   - current coordinates
#   - coordinate ranges
#   - PostGIS point validity
#   - source lineage
#   - category mapping
#   - duplicate coordinate groups
#   - current facility polygons/geometries
#   - Steel detail coverage
#   - unexpected foreign-looking coordinates using a conservative
#     India bounding-box screening only
#
# IMPORTANT:
#   - Read-only against CORE.
#   - Writes only audit records.
#   - Does not alter facilities, coordinates, geometry, or sources.
#   - No polygon is required; missing polygons are a warning,
#     not an error, because we never fabricate geometry.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "STEEL_CORE_GIS_VALIDATION"
PIPELINE_VERSION = "1.0.0"

STEEL_CATEGORY = "STEEL"
EXPECTED_STEEL_FACILITIES = 77

# Conservative screening box for India.
# This is NOT the final authoritative international boundary.
INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ============================================================
# DATABASE
# ============================================================

def connect_database():
    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual_db = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual_db}\n"
            "Expected database: industrial_thermal_intelligence"
        )

    return conn


# ============================================================
# AUDIT
# ============================================================

def create_pipeline_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            INSERT INTO audit.pipeline_runs (
                run_id,
                pipeline_name,
                pipeline_version,
                started_at,
                status
            )
            VALUES (
                %s,
                %s,
                %s,
                CURRENT_TIMESTAMP,
                'RUNNING'
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
            ),
        )

        pipeline_run_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO audit.pipeline_stages (
                pipeline_run_id,
                stage_name,
                stage_order,
                status
            )
            VALUES (
                %s,
                'STEEL_CORE_GIS_VALIDATION',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


# ============================================================
# STEEL FACILITY POPULATION
# ============================================================

def get_steel_facility_count(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(DISTINCT f.facility_id)
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return int(cur.fetchone()[0])


def get_steel_facility_ids(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT f.facility_id
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fc.category_code = %s
            ORDER BY f.facility_id;
            """,
            (STEEL_CATEGORY,),
        )

        return [row[0] for row in cur.fetchall()]


# ============================================================
# COORDINATE QUALITY
# ============================================================

def get_coordinate_metrics(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT f.facility_id) AS total_steel,

                COUNT(DISTINCT c.facility_id) FILTER (
                    WHERE c.is_current = TRUE
                ) AS current_coordinates,

                COUNT(DISTINCT f.facility_id) FILTER (
                    WHERE c.facility_id IS NULL
                       OR c.is_current = FALSE
                ) AS missing_current_coordinates,

                COUNT(*) FILTER (
                    WHERE c.is_current = TRUE
                      AND (
                          c.latitude < -90
                          OR c.latitude > 90
                          OR c.longitude < -180
                          OR c.longitude > 180
                      )
                ) AS invalid_coordinate_values,

                COUNT(*) FILTER (
                    WHERE c.is_current = TRUE
                      AND c.geometry IS NULL
                ) AS null_generated_points

            FROM core.facilities f

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            LEFT JOIN core.facility_coordinates c
              ON c.facility_id = f.facility_id
             AND c.is_current = TRUE

            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchone()


def get_postgis_point_metrics(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS current_points,

                COUNT(*) FILTER (
                    WHERE c.geometry IS NOT NULL
                      AND ST_IsValid(c.geometry::geometry)
                ) AS valid_points,

                COUNT(*) FILTER (
                    WHERE c.geometry IS NOT NULL
                      AND NOT ST_IsValid(c.geometry::geometry)
                ) AS invalid_points

            FROM core.facility_coordinates c

            JOIN core.facilities f
              ON f.facility_id = c.facility_id

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            WHERE fc.category_code = %s
              AND c.is_current = TRUE;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchone()


# ============================================================
# CATEGORY / LINEAGE
# ============================================================

def get_category_coverage(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT f.facility_id) AS facilities_with_steel_category
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return int(cur.fetchone()[0])


def get_lineage_coverage(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT f.facility_id) AS total_steel,
                COUNT(DISTINCT fs.facility_id) AS with_source_lineage
            FROM core.facilities f

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            LEFT JOIN core.facility_sources fs
              ON fs.facility_id = f.facility_id

            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchone()


# ============================================================
# DUPLICATE COORDINATES
# ============================================================

def get_duplicate_coordinate_groups(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                ROUND(c.latitude::numeric, 6) AS latitude,
                ROUND(c.longitude::numeric, 6) AS longitude,
                COUNT(DISTINCT c.facility_id) AS facility_count
            FROM core.facility_coordinates c

            JOIN core.facilities f
              ON f.facility_id = c.facility_id

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            WHERE fc.category_code = %s
              AND c.is_current = TRUE

            GROUP BY
                ROUND(c.latitude::numeric, 6),
                ROUND(c.longitude::numeric, 6)

            HAVING COUNT(DISTINCT c.facility_id) > 1

            ORDER BY facility_count DESC;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchall()


# ============================================================
# GEOMETRY
# ============================================================

def get_geometry_metrics(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT fg.facility_id) FILTER (
                    WHERE fg.is_current = TRUE
                ) AS current_geometry_facilities,

                COUNT(*) FILTER (
                    WHERE fg.is_current = TRUE
                      AND ST_IsValid(fg.geom)
                ) AS valid_current_geometries,

                COUNT(*) FILTER (
                    WHERE fg.is_current = TRUE
                      AND NOT ST_IsValid(fg.geom)
                ) AS invalid_current_geometries

            FROM core.facility_geometries fg

            JOIN core.facilities f
              ON f.facility_id = fg.facility_id

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchone()


# ============================================================
# STEEL DETAILS
# ============================================================

def get_steel_detail_coverage(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT f.facility_id) AS total_steel,
                COUNT(DISTINCT spd.facility_id) AS with_steel_details
            FROM core.facilities f

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            LEFT JOIN core.steel_plant_details spd
              ON spd.facility_id = f.facility_id

            WHERE fc.category_code = %s;
            """,
            (STEEL_CATEGORY,),
        )

        return cur.fetchone()


# ============================================================
# INDIA SCREENING
# ============================================================

def get_outside_india_bbox(conn):
    """
    Conservative screening only.

    This does NOT claim exact sovereign-boundary membership.
    It simply identifies clearly out-of-range coordinates.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                f.facility_id,
                f.facility_name,
                c.latitude,
                c.longitude
            FROM core.facilities f

            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id

            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id

            JOIN core.facility_coordinates c
              ON c.facility_id = f.facility_id
             AND c.is_current = TRUE

            WHERE fc.category_code = %s

              AND (
                  c.latitude < %s
                  OR c.latitude > %s
                  OR c.longitude < %s
                  OR c.longitude > %s
              )

            ORDER BY f.facility_id;
            """,
            (
                STEEL_CATEGORY,
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        return cur.fetchall()


# ============================================================
# AUDIT FINISH
# ============================================================

def finish_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    warning_count,
    message,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                status = 'SUCCESS',
                completed_at = CURRENT_TIMESTAMP,
                records_in = %s,
                records_out = %s,
                records_rejected = 0
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_read,
                records_read,
                pipeline_stage_id,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status = 'SUCCESS',
                completed_at = CURRENT_TIMESTAMP,
                records_read = %s,
                records_written = %s,
                records_rejected = 0,
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_read,
                message if warning_count else None,
                pipeline_run_id,
            ),
        )

    conn.commit()


def finish_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    message,
):
    try:
        conn.rollback()

        with conn.cursor() as cur:

            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP
                WHERE pipeline_stage_id = %s;
                """,
                (pipeline_stage_id,),
            )

            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP,
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    message[:4000],
                    pipeline_run_id,
                ),
            )

        conn.commit()

    except Exception:
        conn.rollback()


# ============================================================
# MAIN
# ============================================================

def main():

    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        print("=" * 72)
        print("STEP 17 — STEEL CORE / GIS VALIDATION")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. Connect
        # ----------------------------------------------------

        print(
            "\n[1/8] Connecting to PostgreSQL..."
        )

        conn = connect_database()

        print(
            "Connected database: "
            f"{conn.info.dbname}"
        )

        (
            pipeline_run_id,
            pipeline_stage_id,
            run_id,
        ) = create_pipeline_run(conn)

        print(
            f"Pipeline Run ID: {pipeline_run_id}"
        )

        print(
            f"Run ID         : {run_id}"
        )

        # ----------------------------------------------------
        # 2. Facility count
        # ----------------------------------------------------

        print(
            "\n[2/8] Checking Steel CORE population..."
        )

        steel_count = get_steel_facility_count(
            conn
        )

        print(
            f"Steel facilities: {steel_count}"
        )

        if steel_count != EXPECTED_STEEL_FACILITIES:

            raise RuntimeError(
                "Unexpected Steel CORE facility count: "
                f"{steel_count}. "
                f"Expected {EXPECTED_STEEL_FACILITIES}."
            )

        # ----------------------------------------------------
        # 3. Coordinates
        # ----------------------------------------------------

        print(
            "\n[3/8] Checking current coordinates..."
        )

        (
            total_steel,
            current_coordinates,
            missing_current_coordinates,
            invalid_coordinate_values,
            null_generated_points,
        ) = get_coordinate_metrics(conn)

        print(
            f"Steel facilities             : {total_steel}"
        )

        print(
            f"Current coordinates           : "
            f"{current_coordinates}"
        )

        print(
            f"Missing current coordinates  : "
            f"{missing_current_coordinates}"
        )

        print(
            f"Invalid coordinate values    : "
            f"{invalid_coordinate_values}"
        )

        print(
            f"Null generated PostGIS points: "
            f"{null_generated_points}"
        )

        if current_coordinates != steel_count:
            raise RuntimeError(
                "Not every Steel facility has a current coordinate."
            )

        if missing_current_coordinates > 0:
            raise RuntimeError(
                "Missing current Steel coordinates found."
            )

        if invalid_coordinate_values > 0:
            raise RuntimeError(
                "Invalid Steel coordinate values found."
            )

        if null_generated_points > 0:
            raise RuntimeError(
                "Null generated PostGIS points found."
            )

        # ----------------------------------------------------
        # 4. PostGIS + lineage + category
        # ----------------------------------------------------

        print(
            "\n[4/8] Checking PostGIS points, category and lineage..."
        )

        (
            current_points,
            valid_points,
            invalid_points,
        ) = get_postgis_point_metrics(conn)

        category_coverage = get_category_coverage(
            conn
        )

        (
            lineage_total,
            lineage_covered,
        ) = get_lineage_coverage(conn)

        print(
            f"Current PostGIS points : {current_points}"
        )

        print(
            f"Valid PostGIS points   : {valid_points}"
        )

        print(
            f"Invalid PostGIS points : {invalid_points}"
        )

        print(
            f"Steel category coverage: {category_coverage}"
        )

        print(
            f"Source lineage coverage: "
            f"{lineage_covered}/{lineage_total}"
        )

        if valid_points != current_points:
            raise RuntimeError(
                "One or more current Steel PostGIS points are invalid."
            )

        if category_coverage != steel_count:
            raise RuntimeError(
                "Steel category coverage does not equal Steel facility count."
            )

        if lineage_covered != lineage_total:
            raise RuntimeError(
                "One or more Steel facilities have no source lineage."
            )

        # ----------------------------------------------------
        # 5. Duplicate coordinates
        # ----------------------------------------------------

        print(
            "\n[5/8] Checking duplicate Steel coordinates..."
        )

        duplicate_groups = (
            get_duplicate_coordinate_groups(
                conn
            )
        )

        print(
            f"Duplicate coordinate groups: "
            f"{len(duplicate_groups)}"
        )

        if duplicate_groups:

            for (
                latitude,
                longitude,
                facility_count,
            ) in duplicate_groups[:20]:

                print(
                    f"  ({latitude}, {longitude}) -> "
                    f"{facility_count} facilities"
                )

        # Duplicate coordinates are a warning, not a failure.
        # Multiple real facilities can legitimately share a site
        # or source coordinate.

        # ----------------------------------------------------
        # 6. Geometry
        # ----------------------------------------------------

        print(
            "\n[6/8] Checking facility geometries..."
        )

        (
            current_geometry_facilities,
            valid_current_geometries,
            invalid_current_geometries,
        ) = get_geometry_metrics(conn)

        print(
            "Facilities with current geometry: "
            f"{current_geometry_facilities}"
        )

        print(
            "Valid current geometries         : "
            f"{valid_current_geometries}"
        )

        print(
            "Invalid current geometries       : "
            f"{invalid_current_geometries}"
        )

        if invalid_current_geometries > 0:
            raise RuntimeError(
                "Invalid current Steel facility geometries found."
            )

        # Missing geometry is intentionally allowed.
        if current_geometry_facilities == 0:
            print(
                "No current Steel polygons/geometries found. "
                "Accepted: no geometry was fabricated."
            )

        # ----------------------------------------------------
        # 7. Steel details + India screening
        # ----------------------------------------------------

        print(
            "\n[7/8] Checking Steel details and India scope..."
        )

        (
            details_total,
            details_covered,
        ) = get_steel_detail_coverage(conn)

        outside_bbox = get_outside_india_bbox(
            conn
        )

        print(
            "Steel detail coverage       : "
            f"{details_covered}/{details_total}"
        )

        print(
            "Outside India screening box : "
            f"{len(outside_bbox)}"
        )

        if outside_bbox:

            for (
                facility_id,
                facility_name,
                latitude,
                longitude,
            ) in outside_bbox:

                print(
                    f"  facility_id={facility_id} | "
                    f"name={facility_name} | "
                    f"lat={latitude} | "
                    f"lon={longitude}"
                )

        warnings = []

        if duplicate_groups:
            warnings.append(
                f"{len(duplicate_groups)} duplicate coordinate group(s) "
                "found; review only if spatial association is affected."
            )

        if current_geometry_facilities == 0:
            warnings.append(
                "No current Steel polygons/geometries; expected because "
                "geometry was not fabricated."
            )

        if details_covered < details_total:
            warnings.append(
                f"{details_total - details_covered} Steel facility/facilities "
                "do not have a steel_plant_details row."
            )

        if outside_bbox:
            warnings.append(
                f"{len(outside_bbox)} Steel coordinate(s) fall outside "
                "the conservative India screening box."
            )

        # ----------------------------------------------------
        # 8. Finalize
        # ----------------------------------------------------

        print(
            "\n[8/8] Finalizing Steel CORE/GIS validation..."
        )

        if warnings:

            print(
                "\nSTEEL CORE / GIS VALIDATION: WARN"
            )

            for warning in warnings:
                print(
                    f" - {warning}"
                )

        else:

            print(
                "\nSTEEL CORE / GIS VALIDATION: PASS"
            )

        message = "; ".join(warnings)

        finish_success(
            conn=conn,
            pipeline_run_id=pipeline_run_id,
            pipeline_stage_id=pipeline_stage_id,
            records_read=steel_count,
            warning_count=len(warnings),
            message=message,
        )

        print("-" * 72)

        print(
            f"Steel facilities             : "
            f"{steel_count}"
        )

        print(
            f"Current coordinates           : "
            f"{current_coordinates}"
        )

        print(
            f"Valid PostGIS points          : "
            f"{valid_points}"
        )

        print(
            f"Invalid PostGIS points        : "
            f"{invalid_points}"
        )

        print(
            f"Duplicate coordinate groups   : "
            f"{len(duplicate_groups)}"
        )

        print(
            f"Current facility geometries   : "
            f"{current_geometry_facilities}"
        )

        print(
            f"Steel detail coverage         : "
            f"{details_covered}/{details_total}"
        )

        print(
            f"India screening anomalies     : "
            f"{len(outside_bbox)}"
        )

        print(
            f"Pipeline Run ID               : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL CORE / GIS VALIDATION FAILED"
        )

        print("-" * 72)

        print(
            f"{type(exc).__name__}: {exc}"
        )

        if (
            conn is not None
            and pipeline_run_id is not None
        ):

            finish_failure(
                conn,
                pipeline_run_id,
                pipeline_stage_id,
                str(exc),
            )

        sys.exit(1)

    finally:

        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
