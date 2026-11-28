from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime

import psycopg2
from psycopg2.extras import Json


# ============================================================
# 10_thermal_power_core_gis_validation.py
# SIH 2026 — Thermal Power CORE GIS Validation
#
# PURPOSE
#   Validate the canonical thermal-power facilities created by
#   Step 09 before FIRMS spatial association.
#
#   This step is VALIDATION / QUALITY CONTROL only.
#   It does not create facilities, coordinates, or polygons.
#
# CHECKS
#   1. Expected THERMAL_POWER facility population
#   2. Exactly one current coordinate per facility
#   3. Latitude/longitude validity
#   4. Generated PostGIS point validity
#   5. Coordinate coverage
#   6. Category integrity
#   7. Unit linkage
#   8. Annual metric linkage
#   9. Current-coordinate uniqueness
#  10. GIST spatial index presence
#  11. No fabricated facility polygon requirement
#
# IMPORTANT
#   Coordinates and facility_geometries are separate layers in the
#   schema. This script validates the coordinate point layer only.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

EXPECTED_DATABASE = "industrial_thermal_intelligence"

PIPELINE_NAME = "THERMAL_POWER_CORE_GIS_VALIDATION"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "THERMAL_POWER_CORE_GIS_VALIDATION"

CATEGORY_CODE = "THERMAL_POWER"
SOURCE_NAME = "CHETNA_POWER_PLANTS"


def connect_db():
    print("\n[1/6] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD is not set in this PowerShell session."
        )

    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

    if conn.info.dbname != EXPECTED_DATABASE:
        actual = conn.info.dbname
        conn.close()
        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            f"Expected database: {EXPECTED_DATABASE}"
        )

    print(f"Connected database: {conn.info.dbname}")
    return conn


def create_pipeline_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:8]}"
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit.pipeline_runs (
                run_id,
                pipeline_name,
                pipeline_version,
                status,
                metadata
            )
            VALUES (
                %s,
                %s,
                %s,
                'RUNNING',
                %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                Json(
                    {
                        "source_name": SOURCE_NAME,
                        "category_code": CATEGORY_CODE,
                        "purpose": (
                            "Pre-FIRMS geospatial validation of "
                            "canonical thermal-power facility points"
                        ),
                        "mutation": "validation_only",
                        "polygon_policy": (
                            "do not fabricate facility polygons"
                        ),
                    }
                ),
            ),
        )

        run_pk = cur.fetchone()[0]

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
                %s,
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (
                run_pk,
                STAGE_NAME,
            ),
        )

        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


def get_category_id(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT category_id
            FROM core.facility_categories
            WHERE category_code = %s;
            """,
            (CATEGORY_CODE,),
        )
        row = cur.fetchone()

    if not row:
        raise RuntimeError(
            f"Category {CATEGORY_CODE!r} does not exist."
        )

    return row[0]


def validate_database(conn, category_id):
    print("\n[3/6] Running CORE GIS validation checks...")

    results = {}

    with conn.cursor() as cur:
        # --------------------------------------------------------
        # A. Facility count / category integrity
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            WHERE fcm.category_id = %s
              AND fcm.is_primary = TRUE;
            """,
            (category_id,),
        )
        results["facility_count"] = cur.fetchone()[0]

        # --------------------------------------------------------
        # B. Facilities with current coordinates
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(*) AS facilities,
                COUNT(c.coordinate_id) AS with_current_coordinates
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            LEFT JOIN core.facility_coordinates c
              ON c.facility_id = f.facility_id
             AND c.is_current = TRUE;
            """,
            (category_id,),
        )
        facilities, with_coordinates = cur.fetchone()
        results["facilities"] = facilities
        results["with_current_coordinates"] = with_coordinates
        results["missing_current_coordinates"] = (
            facilities - with_coordinates
        )

        # --------------------------------------------------------
        # C. Coordinate value checks
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(*) AS current_coordinates,
                COUNT(*) FILTER (
                    WHERE latitude BETWEEN -90 AND 90
                      AND longitude BETWEEN -180 AND 180
                ) AS valid_coordinate_values,
                COUNT(*) FILTER (
                    WHERE NOT (
                        latitude BETWEEN -90 AND 90
                        AND longitude BETWEEN -180 AND 180
                    )
                ) AS invalid_coordinate_values
            FROM core.facility_coordinates c
            JOIN core.facilities f
              ON f.facility_id = c.facility_id
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            WHERE c.is_current = TRUE;
            """,
            (category_id,),
        )
        row = cur.fetchone()
        results["current_coordinates"] = row[0]
        results["valid_coordinate_values"] = row[1]
        results["invalid_coordinate_values"] = row[2]

        # --------------------------------------------------------
        # D. Generated PostGIS geometry validity
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(*) AS current_points,
                COUNT(*) FILTER (
                    WHERE geometry IS NOT NULL
                      AND ST_SRID(geometry::geometry) = 4326
                      AND ST_IsValid(geometry::geometry)
                ) AS valid_points,
                COUNT(*) FILTER (
                    WHERE geometry IS NULL
                       OR ST_SRID(geometry::geometry) <> 4326
                       OR NOT ST_IsValid(geometry::geometry)
                ) AS invalid_points
            FROM core.facility_coordinates c
            JOIN core.facilities f
              ON f.facility_id = c.facility_id
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            WHERE c.is_current = TRUE;
            """,
            (category_id,),
        )
        row = cur.fetchone()
        results["current_points"] = row[0]
        results["valid_points"] = row[1]
        results["invalid_points"] = row[2]

        # --------------------------------------------------------
        # E. Number of current coordinate rows per facility
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT c.facility_id
                FROM core.facility_coordinates c
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = c.facility_id
                 AND fcm.category_id = %s
                 AND fcm.is_primary = TRUE
                WHERE c.is_current = TRUE
                GROUP BY c.facility_id
                HAVING COUNT(*) <> 1
            ) x;
            """,
            (category_id,),
        )
        results["facilities_with_non_single_current_coordinate"] = (
            cur.fetchone()[0]
        )

        # --------------------------------------------------------
        # F. Duplicate current coordinate values
        # This is diagnostic only. Different plants can legitimately
        # share or nearly share a point, so it is not automatically
        # treated as an error.
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    ROUND(latitude::numeric, 6) AS lat6,
                    ROUND(longitude::numeric, 6) AS lon6,
                    COUNT(*) AS n
                FROM core.facility_coordinates c
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = c.facility_id
                 AND fcm.category_id = %s
                 AND fcm.is_primary = TRUE
                WHERE c.is_current = TRUE
                GROUP BY
                    ROUND(latitude::numeric, 6),
                    ROUND(longitude::numeric, 6)
                HAVING COUNT(*) > 1
            ) d;
            """,
            (category_id,),
        )
        results["duplicate_coordinate_groups_6dp"] = (
            cur.fetchone()[0]
        )

        # --------------------------------------------------------
        # G. Facilities without units
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            LEFT JOIN core.facility_units u
              ON u.facility_id = f.facility_id
            WHERE u.unit_id IS NULL;
            """,
            (category_id,),
        )
        results["facilities_without_units"] = cur.fetchone()[0]

        # --------------------------------------------------------
        # H. Units without annual metrics
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_units u
            JOIN core.facilities f
              ON f.facility_id = u.facility_id
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            LEFT JOIN core.power_unit_metrics m
              ON m.unit_id = u.unit_id
            WHERE m.power_metric_id IS NULL;
            """,
            (category_id,),
        )
        results["units_without_metrics"] = cur.fetchone()[0]

        # --------------------------------------------------------
        # I. Metric rows linked to thermal-power units
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.power_unit_metrics m
            JOIN core.facility_units u
              ON u.unit_id = m.unit_id
            JOIN core.facilities f
              ON f.facility_id = u.facility_id
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            WHERE m.source_name = %s;
            """,
            (category_id, SOURCE_NAME),
        )
        results["power_metrics"] = cur.fetchone()[0]

        # --------------------------------------------------------
        # J. Metric source IDs should be unique
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_metrics,
                COUNT(DISTINCT (
                    m.unit_id,
                    m.fiscal_year,
                    m.source_name,
                    m.source_record_id
                )) AS unique_metric_keys
            FROM core.power_unit_metrics m
            JOIN core.facility_units u
              ON u.unit_id = m.unit_id
            JOIN core.facilities f
              ON f.facility_id = u.facility_id
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            WHERE m.source_name = %s;
            """,
            (category_id, SOURCE_NAME),
        )
        total_metrics, unique_metric_keys = cur.fetchone()
        results["total_metric_keys"] = total_metrics
        results["unique_metric_keys"] = unique_metric_keys

        # --------------------------------------------------------
        # K. Provenance coverage
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(DISTINCT f.facility_id) AS facilities,
                COUNT(DISTINCT fs.facility_id) AS facilities_with_sources
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            LEFT JOIN core.facility_sources fs
              ON fs.facility_id = f.facility_id
             AND fs.source_name = %s;
            """,
            (category_id, SOURCE_NAME),
        )
        facility_total, facilities_with_sources = cur.fetchone()
        results["facilities_with_sources"] = facilities_with_sources
        results["facilities_without_sources"] = (
            facility_total - facilities_with_sources
        )

        # --------------------------------------------------------
        # L. GIST index presence
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_indexes
                WHERE schemaname = 'core'
                  AND tablename = 'facility_coordinates'
                  AND indexname = 'ix_facility_coordinates_geom'
            );
            """
        )
        results["gist_index_present"] = cur.fetchone()[0]

        # --------------------------------------------------------
        # M. Current facility geometry layer
        # We do not require polygons. This is a diagnostic count only.
        # --------------------------------------------------------
        cur.execute(
            """
            SELECT
                COUNT(*) AS current_geometries,
                COUNT(*) FILTER (
                    WHERE geometry_type IN (
                        'POLYGON',
                        'MULTIPOLYGON'
                    )
                ) AS polygon_geometries
            FROM core.facility_geometries fg
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fg.facility_id
             AND fcm.category_id = %s
             AND fcm.is_primary = TRUE
            WHERE fg.is_current = TRUE;
            """,
            (category_id,),
        )
        current_geometries, polygon_geometries = cur.fetchone()
        results["current_facility_geometries"] = current_geometries
        results["current_polygon_geometries"] = polygon_geometries

    # ------------------------------------------------------------
    # Overall pass/fail policy
    # ------------------------------------------------------------

    hard_failures = []

    if results["facility_count"] == 0:
        hard_failures.append("No THERMAL_POWER facilities found.")

    if results["missing_current_coordinates"] != 0:
        hard_failures.append(
            "Some THERMAL_POWER facilities lack a current coordinate."
        )

    if results["invalid_coordinate_values"] != 0:
        hard_failures.append("Invalid latitude/longitude values found.")

    if results["invalid_points"] != 0:
        hard_failures.append(
            "Invalid generated PostGIS point geometries found."
        )

    if results["facilities_with_non_single_current_coordinate"] != 0:
        hard_failures.append(
            "At least one facility does not have exactly one current coordinate."
        )

    if results["facilities_without_units"] != 0:
        hard_failures.append(
            "At least one facility has no canonical unit."
        )

    if results["units_without_metrics"] != 0:
        hard_failures.append(
            "At least one canonical unit has no annual power metric."
        )

    if results["total_metric_keys"] != results["unique_metric_keys"]:
        hard_failures.append(
            "Duplicate annual power-metric keys detected."
        )

    if not results["gist_index_present"]:
        hard_failures.append(
            "Expected GIST index ix_facility_coordinates_geom is missing."
        )

    # Coordinate duplicates and absent polygons are warnings, not failures.
    warnings = []

    if results["duplicate_coordinate_groups_6dp"] > 0:
        warnings.append(
            "Some facilities share the same 6-decimal coordinate. "
            "This is diagnostic only and requires source/context review."
        )

    if results["current_polygon_geometries"] == 0:
        warnings.append(
            "No current facility polygons are present for thermal power. "
            "This is acceptable because polygons are not fabricated."
        )

    overall_status = "FAIL" if hard_failures else (
        "WARN" if warnings else "PASS"
    )

    results["hard_failures"] = hard_failures
    results["warnings"] = warnings
    results["overall_status"] = overall_status

    return results


def write_dq(conn, stage_pk, results):
    print("\n[4/6] Recording GIS data-quality results...")

    rules = [
        (
            "THERMAL_POWER_FACILITY_COUNT",
            results["facility_count"],
            0,
            {"facility_count": results["facility_count"]},
        ),
        (
            "THERMAL_POWER_COORDINATE_COVERAGE",
            results["facilities"],
            results["missing_current_coordinates"],
            {
                "facilities": results["facilities"],
                "with_current_coordinates": (
                    results["with_current_coordinates"]
                ),
                "missing_current_coordinates": (
                    results["missing_current_coordinates"]
                ),
            },
        ),
        (
            "THERMAL_POWER_COORDINATE_VALIDITY",
            results["current_coordinates"],
            results["invalid_coordinate_values"],
            {
                "current_coordinates": results["current_coordinates"],
                "valid_coordinate_values": (
                    results["valid_coordinate_values"]
                ),
                "invalid_coordinate_values": (
                    results["invalid_coordinate_values"]
                ),
            },
        ),
        (
            "THERMAL_POWER_POSTGIS_POINT_VALIDITY",
            results["current_points"],
            results["invalid_points"],
            {
                "current_points": results["current_points"],
                "valid_points": results["valid_points"],
                "invalid_points": results["invalid_points"],
            },
        ),
        (
            "THERMAL_POWER_UNIT_LINKAGE",
            results["facilities"],
            results["facilities_without_units"],
            {
                "facilities_without_units": (
                    results["facilities_without_units"]
                ),
            },
        ),
        (
            "THERMAL_POWER_METRIC_LINKAGE",
            results["power_metrics"],
            results["units_without_metrics"],
            {
                "power_metrics": results["power_metrics"],
                "units_without_metrics": results["units_without_metrics"],
            },
        ),
        (
            "THERMAL_POWER_METRIC_KEY_UNIQUENESS",
            results["total_metric_keys"],
            results["total_metric_keys"] - results["unique_metric_keys"],
            {
                "total_metric_keys": results["total_metric_keys"],
                "unique_metric_keys": results["unique_metric_keys"],
            },
        ),
        (
            "THERMAL_POWER_GIST_INDEX",
            1,
            0 if results["gist_index_present"] else 1,
            {"gist_index_present": results["gist_index_present"]},
        ),
        (
            "THERMAL_POWER_SOURCE_LINEAGE",
            results["facilities"],
            results["facilities_without_sources"],
            {
                "facilities": results["facilities"],
                "facilities_with_sources": (
                    results["facilities_with_sources"]
                ),
                "facilities_without_sources": (
                    results["facilities_without_sources"]
                ),
            },
        ),
    ]

    with conn.cursor() as cur:
        for rule_name, checked, failed, details in rules:
            status = "PASS" if failed == 0 else "FAIL"

            cur.execute(
                """
                INSERT INTO audit.data_quality_results (
                    pipeline_stage_id,
                    dataset_name,
                    rule_name,
                    status,
                    records_checked,
                    records_failed,
                    details
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s
                );
                """,
                (
                    stage_pk,
                    "THERMAL_POWER_CORE",
                    rule_name,
                    status,
                    checked,
                    failed,
                    Json(details),
                ),
            )

    conn.commit()


def finish_run(conn, run_pk, stage_pk, results):
    status = results["overall_status"]

    stage_records = results["facility_count"]
    rejected = len(results["hard_failures"])

    message = (
        f"GIS validation={status}; "
        f"facilities={results['facility_count']}; "
        f"coordinates={results['with_current_coordinates']}; "
        f"units_without_metrics={results['units_without_metrics']}; "
        f"gist_index={results['gist_index_present']}; "
        f"coordinate_duplicate_groups="
        f"{results['duplicate_coordinate_groups_6dp']}; "
        f"polygon_geometries={results['current_polygon_geometries']}"
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = %s,
                records_in = %s,
                records_out = %s,
                records_rejected = %s,
                message = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                "SUCCESS" if status in {"PASS", "WARN"} else "FAILED",
                stage_records,
                stage_records,
                rejected,
                message,
                stage_pk,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = %s,
                records_read = %s,
                records_written = %s,
                records_rejected = %s,
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                "SUCCESS" if status in {"PASS", "WARN"} else "FAILED",
                stage_records,
                stage_records,
                rejected,
                (
                    "; ".join(results["hard_failures"])
                    if results["hard_failures"]
                    else None
                ),
                run_pk,
            ),
        )

    conn.commit()


def mark_failure(conn, run_pk, stage_pk, message):
    conn.rollback()

    with conn.cursor() as cur:
        if stage_pk is not None:
            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    message = %s
                WHERE pipeline_stage_id = %s;
                """,
                (str(message)[:4000], stage_pk),
            )

        if run_pk is not None:
            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (str(message)[:4000], run_pk),
            )

    conn.commit()


def main():
    print("=" * 72)
    print("SIH 2026 — THERMAL POWER CORE GIS VALIDATION")
    print("=" * 72)

    conn = connect_db()
    run_pk = None
    stage_pk = None

    try:
        print("\n[2/6] Creating ETL audit records...")

        run_pk, stage_pk, run_id = create_pipeline_run(conn)

        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID            : {run_id}")

        category_id = get_category_id(conn)

        results = validate_database(
            conn,
            category_id,
        )

        print("\nGIS VALIDATION SUMMARY")
        print("-" * 50)

        print(
            f"Thermal facilities              : "
            f"{results['facility_count']}"
        )
        print(
            f"Current coordinates             : "
            f"{results['with_current_coordinates']}"
        )
        print(
            f"Missing current coordinates     : "
            f"{results['missing_current_coordinates']}"
        )
        print(
            f"Invalid coordinate values       : "
            f"{results['invalid_coordinate_values']}"
        )
        print(
            f"Valid PostGIS points             : "
            f"{results['valid_points']}"
        )
        print(
            f"Invalid PostGIS points           : "
            f"{results['invalid_points']}"
        )
        print(
            f"Facilities without units         : "
            f"{results['facilities_without_units']}"
        )
        print(
            f"Units without annual metrics    : "
            f"{results['units_without_metrics']}"
        )
        print(
            f"Power metrics                   : "
            f"{results['power_metrics']}"
        )
        print(
            f"Unique metric keys              : "
            f"{results['unique_metric_keys']}"
        )
        print(
            f"Facilities with source lineage  : "
            f"{results['facilities_with_sources']}"
        )
        print(
            f"Duplicate coordinate groups     : "
            f"{results['duplicate_coordinate_groups_6dp']}"
        )
        print(
            f"GIST index present              : "
            f"{results['gist_index_present']}"
        )
        print(
            f"Current facility geometries     : "
            f"{results['current_facility_geometries']}"
        )
        print(
            f"Current polygon geometries      : "
            f"{results['current_polygon_geometries']}"
        )

        if results["warnings"]:
            print("\nWARNINGS")
            for warning in results["warnings"]:
                print(f"  - {warning}")

        if results["hard_failures"]:
            print("\nFAILURES")
            for failure in results["hard_failures"]:
                print(f"  - {failure}")

        print(f"\nOverall GIS validation: {results['overall_status']}")

        write_dq(
            conn,
            stage_pk,
            results,
        )

        print("\n[5/6] Completing audit records...")

        finish_run(
            conn,
            run_pk,
            stage_pk,
            results,
        )

        print("\n[6/6] Thermal Power CORE GIS validation completed.")

        if results["overall_status"] == "FAIL":
            raise RuntimeError(
                "THERMAL POWER CORE GIS VALIDATION FAILED."
            )

        print("\n" + "=" * 72)
        print(
            "THERMAL POWER CORE GIS VALIDATION "
            f"{results['overall_status']}"
        )
        print("=" * 72)

    except Exception as exc:
        print("\nTHERMAL POWER CORE GIS VALIDATION FAILED")
        print(exc)

        try:
            mark_failure(
                conn,
                run_pk,
                stage_pk,
                exc,
            )
        except Exception:
            conn.rollback()

        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
