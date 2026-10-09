from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime

import psycopg2


# ============================================================
# 20_mining_staging_validation.py
#
# PURPOSE
#   Validate Mining staging records and the Mining lease RAW
#   relationship before any Mining records are promoted to CORE.
#
# VALIDATES
#   1. Mining staging population
#   2. Source-specific row counts
#   3. Validation status
#   4. Missing names
#   5. Missing / invalid coordinates
#   6. India coordinate screening
#   7. Duplicate source_record_id values
#   8. Pipeline-stage linkage
#   9. Mining category consistency
#  10. NGDR facility_id uniqueness
#  11. Lease GeoJSON feature count
#  12. Lease mine_code completeness
#  13. Unique lease mine_code count
#  14. Exact facility_id <-> mine_code overlap
#  15. Multiple polygons per mine_code
#  16. Lease geometry structure
#
# IMPORTANT
#   - Reads Mining staging + Mining RAW only.
#   - Does NOT modify CORE.
#   - Does NOT perform entity resolution.
#   - Does NOT collapse multiple lease polygons.
#   - Shared staging table is filtered strictly to Mining sources.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "MINING_STAGING_VALIDATION"
PIPELINE_VERSION = "1.0.0"
STAGE_ORDER = 20


NGDR_SOURCE = "NGDR_MINING_FACILITIES"
COAL_SOURCE = "GEM_COAL_MINE_TRACKER"
IRON_SOURCE = "GEM_IRON_ORE_MINE_TRACKER"
LEASE_SOURCE = "NGDR_MINING_LEASE_BOUNDARIES"

MINING_SOURCES = (
    NGDR_SOURCE,
    COAL_SOURCE,
    IRON_SOURCE,
)

EXPECTED_COUNTS = {
    NGDR_SOURCE: 2460,
    COAL_SOURCE: 366,
    IRON_SOURCE: 225,
}

EXPECTED_TOTAL_STAGING = 3051
EXPECTED_LEASE_FEATURES = 2495
EXPECTED_UNIQUE_MINE_CODES = 2460

INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ============================================================
# Database
# ============================================================

def connect_database():
    print("\n[1/8] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            "Expected database: industrial_thermal_intelligence"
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
                %s,
                %s,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (
                pipeline_run_id,
                "MINING_STAGING_VALIDATION",
                STAGE_ORDER,
            ),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


# ============================================================
# Step 2: staging population
# ============================================================

def validate_staging_population(conn):
    print("\n[2/8] Validating Mining staging population...")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                source_name,
                COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
            GROUP BY source_name
            ORDER BY source_name;
            """,
            (MINING_SOURCES,),
        )

        counts = dict(cur.fetchall())

    failures = []

    for source_name in MINING_SOURCES:
        actual = int(counts.get(source_name, 0))
        expected = EXPECTED_COUNTS[source_name]

        status = "OK" if actual == expected else "FAIL"

        print(
            f"  {source_name:32} "
            f"expected={expected:4} "
            f"actual={actual:4} "
            f"{status}"
        )

        if actual != expected:
            failures.append(
                f"{source_name}: expected {expected}, found {actual}"
            )

    total = sum(int(v) for v in counts.values())

    print(
        f"\n  Total Mining staging records: "
        f"{total} (expected {EXPECTED_TOTAL_STAGING})"
    )

    if total != EXPECTED_TOTAL_STAGING:
        failures.append(
            f"Total staging count expected "
            f"{EXPECTED_TOTAL_STAGING}, found {total}"
        )

    return {
        "counts": counts,
        "total": total,
        "failures": failures,
    }


# ============================================================
# Step 3: staging quality
# ============================================================

def validate_staging_fields(conn):
    print("\n[3/8] Validating Mining staging fields...")

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                validation_status,
                COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
            GROUP BY validation_status
            ORDER BY validation_status;
            """,
            (MINING_SOURCES,),
        )

        status_counts = dict(cur.fetchall())

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND (
                  site_name_raw IS NULL
                  OR BTRIM(site_name_raw) = ''
              );
            """,
            (MINING_SOURCES,),
        )

        missing_names = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND (
                  latitude_raw IS NULL
                  OR longitude_raw IS NULL
              );
            """,
            (MINING_SOURCES,),
        )

        missing_coordinates = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND (
                  latitude_raw IS NULL
                  OR longitude_raw IS NULL
                  OR latitude_raw < -90
                  OR latitude_raw > 90
                  OR longitude_raw < -180
                  OR longitude_raw > 180
              );
            """,
            (MINING_SOURCES,),
        )

        invalid_coordinate_values = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND (
                  latitude_raw IS NULL
                  OR longitude_raw IS NULL
                  OR latitude_raw < %s
                  OR latitude_raw > %s
                  OR longitude_raw < %s
                  OR longitude_raw > %s
              );
            """,
            (
                MINING_SOURCES,
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        india_screen_anomalies = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    source_name,
                    source_record_id
                FROM staging.industrial_records
                WHERE source_name IN %s
                GROUP BY source_name, source_record_id
                HAVING COUNT(*) > 1
            ) duplicates;
            """,
            (MINING_SOURCES,),
        )

        duplicate_source_id_groups = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND pipeline_stage_id IS NULL;
            """,
            (MINING_SOURCES,),
        )

        missing_pipeline_stage = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND (
                  category_raw IS NULL
                  OR LOWER(BTRIM(category_raw)) <> 'mining'
              );
            """,
            (MINING_SOURCES,),
        )

        category_anomalies = int(cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN %s
              AND duplicate_candidate = TRUE;
            """,
            (MINING_SOURCES,),
        )

        duplicate_candidates = int(cur.fetchone()[0])

    print(
        f"  VALID records                 : "
        f"{int(status_counts.get('VALID', 0))}"
    )

    print(
        f"  REVIEW records                : "
        f"{int(status_counts.get('REVIEW', 0))}"
    )

    print(
        f"  INVALID records               : "
        f"{int(status_counts.get('INVALID', 0))}"
    )

    print(
        f"  Missing facility names        : "
        f"{missing_names}"
    )

    print(
        f"  Missing coordinates           : "
        f"{missing_coordinates}"
    )

    print(
        f"  Invalid coordinate values     : "
        f"{invalid_coordinate_values}"
    )

    print(
        f"  India-screen anomalies        : "
        f"{india_screen_anomalies}"
    )

    print(
        f"  Duplicate source-ID groups    : "
        f"{duplicate_source_id_groups}"
    )

    print(
        f"  Missing pipeline-stage links  : "
        f"{missing_pipeline_stage}"
    )

    print(
        f"  Category anomalies            : "
        f"{category_anomalies}"
    )

    print(
        f"  Duplicate candidates          : "
        f"{duplicate_candidates}"
    )

    return {
        "status_counts": status_counts,
        "missing_names": missing_names,
        "missing_coordinates": missing_coordinates,
        "invalid_coordinate_values": invalid_coordinate_values,
        "india_screen_anomalies": india_screen_anomalies,
        "duplicate_source_id_groups": duplicate_source_id_groups,
        "missing_pipeline_stage": missing_pipeline_stage,
        "category_anomalies": category_anomalies,
        "duplicate_candidates": duplicate_candidates,
    }


# ============================================================
# Step 4: NGDR facility ID integrity
# ============================================================

def validate_ngdr_ids(conn):
    print("\n[4/8] Validating NGDR facility IDs...")

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                COUNT(*),
                COUNT(DISTINCT source_record_id)
            FROM staging.industrial_records
            WHERE source_name = %s;
            """,
            (NGDR_SOURCE,),
        )

        total, unique_ids = cur.fetchone()

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name = %s
              AND (
                  source_record_id IS NULL
                  OR BTRIM(source_record_id) = ''
                  OR source_record_id NOT LIKE 'MINE_%%'
              );
            """,
            (NGDR_SOURCE,),
        )

        malformed_ids = int(cur.fetchone()[0])

    total = int(total)
    unique_ids = int(unique_ids)

    print(f"  NGDR records          : {total}")
    print(f"  Unique source IDs     : {unique_ids}")
    print(
        f"  Expected unique IDs   : "
        f"{EXPECTED_COUNTS[NGDR_SOURCE]}"
    )
    print(f"  Malformed source IDs  : {malformed_ids}")

    failures = []

    if total != EXPECTED_COUNTS[NGDR_SOURCE]:
        failures.append(
            f"NGDR total expected {EXPECTED_COUNTS[NGDR_SOURCE]}, "
            f"found {total}"
        )

    if unique_ids != total:
        failures.append(
            "NGDR source_record_id values are not unique"
        )

    if malformed_ids:
        failures.append(
            f"{malformed_ids} malformed NGDR source_record_id values"
        )

    return failures


# ============================================================
# Step 5: Lease RAW integrity
# ============================================================

def validate_lease_raw(conn):
    print("\n[5/8] Validating Mining lease RAW data...")

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                raw_official_id,
                source_record_id,
                payload
            FROM raw.official_records
            WHERE source_name = %s
            ORDER BY raw_official_id;
            """,
            (LEASE_SOURCE,),
        )

        rows = cur.fetchall()

    feature_count = len(rows)
    unique_mine_codes = set()

    missing_mine_code = 0
    missing_geometry = 0
    invalid_feature_type = 0
    invalid_geometry_structure = 0

    geometry_type_counts = {}
    polygons_per_mine = {}

    for raw_official_id, source_record_id, payload in rows:

        if isinstance(payload, str):
            payload = json.loads(payload)

        payload = payload or {}

        properties = payload.get("properties") or {}
        geometry = payload.get("geometry")

        mine_code = properties.get("mine_code")

        if mine_code is None or str(mine_code).strip() == "":
            missing_mine_code += 1

        else:
            mine_code = str(mine_code).strip()

            unique_mine_codes.add(mine_code)

            polygons_per_mine[mine_code] = (
                polygons_per_mine.get(mine_code, 0) + 1
            )

        if payload.get("feature_type") != "Feature":
            invalid_feature_type += 1

        if geometry is None:
            missing_geometry += 1
            continue

        geometry_type = geometry.get("type")

        if not geometry_type:
            invalid_geometry_structure += 1
            geometry_type = "UNKNOWN"

        geometry_type_counts[geometry_type] = (
            geometry_type_counts.get(geometry_type, 0) + 1
        )

        coordinates = geometry.get("coordinates")

        if coordinates is None:
            invalid_geometry_structure += 1

    repeated_feature_refs = sum(
        count - 1
        for count in polygons_per_mine.values()
        if count > 1
    )

    multi_polygon_mine_count = sum(
        1
        for count in polygons_per_mine.values()
        if count > 1
    )

    max_polygons_per_mine = max(
        polygons_per_mine.values(),
        default=0,
    )

    print(
        f"  Lease features                 : "
        f"{feature_count}"
    )

    print(
        f"  Expected lease features        : "
        f"{EXPECTED_LEASE_FEATURES}"
    )

    print(
        f"  Unique mine_code values        : "
        f"{len(unique_mine_codes)}"
    )

    print(
        f"  Expected unique mine_code      : "
        f"{EXPECTED_UNIQUE_MINE_CODES}"
    )

    print(
        f"  Missing mine_code              : "
        f"{missing_mine_code}"
    )

    print(
        f"  Missing geometry               : "
        f"{missing_geometry}"
    )

    print(
        f"  Invalid feature type           : "
        f"{invalid_feature_type}"
    )

    print(
        f"  Invalid geometry structure     : "
        f"{invalid_geometry_structure}"
    )

    print(
        f"  Repeated mine_code references  : "
        f"{repeated_feature_refs}"
    )

    print(
        f"  Mine codes with >1 polygon     : "
        f"{multi_polygon_mine_count}"
    )

    print(
        f"  Maximum polygons for one mine  : "
        f"{max_polygons_per_mine}"
    )

    print(
        f"  Geometry types                 : "
        f"{geometry_type_counts}"
    )

    failures = []

    if feature_count != EXPECTED_LEASE_FEATURES:
        failures.append(
            f"Lease feature count expected "
            f"{EXPECTED_LEASE_FEATURES}, "
            f"found {feature_count}"
        )

    if len(unique_mine_codes) != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"Unique mine_code count expected "
            f"{EXPECTED_UNIQUE_MINE_CODES}, "
            f"found {len(unique_mine_codes)}"
        )

    if missing_mine_code:
        failures.append(
            f"{missing_mine_code} lease features missing mine_code"
        )

    if missing_geometry:
        failures.append(
            f"{missing_geometry} lease features missing geometry"
        )

    if invalid_feature_type:
        failures.append(
            f"{invalid_feature_type} lease records are not GeoJSON Features"
        )

    if invalid_geometry_structure:
        failures.append(
            f"{invalid_geometry_structure} lease geometries have "
            "invalid structure"
        )

    return {
        "mine_codes": unique_mine_codes,
        "polygons_per_mine": polygons_per_mine,
        "multi_polygon_mine_count": multi_polygon_mine_count,
        "repeated_feature_refs": repeated_feature_refs,
        "failures": failures,
    }


# ============================================================
# Step 6: Exact facility_id <-> mine_code linkage
# ============================================================

def validate_facility_lease_linkage(
    conn,
    lease_result,
):
    print(
        "\n[6/8] Validating exact facility_id <-> mine_code linkage..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT source_record_id
            FROM staging.industrial_records
            WHERE source_name = %s
            ORDER BY staging_industrial_id;
            """,
            (NGDR_SOURCE,),
        )

        staging_id_rows = cur.fetchall()

    staging_facility_ids = set()
    malformed = 0

    for (source_record_id,) in staging_id_rows:

        if (
            source_record_id is None
            or not str(source_record_id).startswith("MINE_")
        ):
            malformed += 1
            continue

        facility_id = str(
            source_record_id
        )[len("MINE_"):].strip()

        if facility_id:
            staging_facility_ids.add(
                facility_id
            )
        else:
            malformed += 1

    lease_mine_codes = lease_result["mine_codes"]

    only_facilities = (
        staging_facility_ids
        - lease_mine_codes
    )

    only_leases = (
        lease_mine_codes
        - staging_facility_ids
    )

    overlap = (
        staging_facility_ids
        & lease_mine_codes
    )

    print(
        f"  NGDR facility IDs              : "
        f"{len(staging_facility_ids)}"
    )

    print(
        f"  Lease unique mine_codes        : "
        f"{len(lease_mine_codes)}"
    )

    print(
        f"  Exact overlap                  : "
        f"{len(overlap)}"
    )

    print(
        f"  Facilities without lease       : "
        f"{len(only_facilities)}"
    )

    print(
        f"  Lease mine_codes without master: "
        f"{len(only_leases)}"
    )

    print(
        f"  Malformed staging IDs          : "
        f"{malformed}"
    )

    failures = []

    if malformed:
        failures.append(
            f"{malformed} malformed NGDR staging IDs"
        )

    if only_facilities:
        failures.append(
            f"{len(only_facilities)} facility IDs have no "
            "matching lease mine_code"
        )

    if only_leases:
        failures.append(
            f"{len(only_leases)} lease mine_codes have no "
            "matching NGDR facility ID"
        )

    if len(overlap) != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"Expected exact facility/lease overlap of "
            f"{EXPECTED_UNIQUE_MINE_CODES}, "
            f"found {len(overlap)}"
        )

    return failures


# ============================================================
# Multiple-polygon summary
# ============================================================

def print_multipolygon_examples(lease_result):

    polygons_per_mine = lease_result[
        "polygons_per_mine"
    ]

    repeated = sorted(
        (
            (mine_code, count)
            for mine_code, count
            in polygons_per_mine.items()
            if count > 1
        ),
        key=lambda item: (-item[1], item[0]),
    )

    print(
        "\n  Multiple-polygon mine summary:"
    )

    if not repeated:
        print("    None")
        return

    for mine_code, count in repeated:

        print(
            f"    {mine_code}: {count} polygons"
        )


# ============================================================
# Audit success
# ============================================================

def finish_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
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
                records_written,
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
                records_rejected = 0
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_written,
                pipeline_run_id,
            ),
        )

    conn.commit()


# ============================================================
# Audit failure
# ============================================================

def fail_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):

    try:

        with conn.cursor() as cur:

            if pipeline_stage_id is not None:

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

            if pipeline_run_id is not None:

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
                        str(error_message)[:4000],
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

        conn = connect_database()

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
        # 2. Staging population
        # ----------------------------------------------------

        population_result = validate_staging_population(
            conn
        )

        all_failures = list(
            population_result["failures"]
        )

        # ----------------------------------------------------
        # 3. Staging quality
        # ----------------------------------------------------

        field_result = validate_staging_fields(
            conn
        )

        if field_result["missing_names"]:
            all_failures.append(
                f"{field_result['missing_names']} "
                "missing facility names"
            )

        if field_result["missing_coordinates"]:
            all_failures.append(
                f"{field_result['missing_coordinates']} "
                "missing coordinates"
            )

        if field_result["invalid_coordinate_values"]:
            all_failures.append(
                f"{field_result['invalid_coordinate_values']} "
                "invalid coordinate values"
            )

        if field_result["india_screen_anomalies"]:
            all_failures.append(
                f"{field_result['india_screen_anomalies']} "
                "India-screen anomalies"
            )

        if field_result["duplicate_source_id_groups"]:
            all_failures.append(
                f"{field_result['duplicate_source_id_groups']} "
                "duplicate source-ID groups"
            )

        if field_result["missing_pipeline_stage"]:
            all_failures.append(
                f"{field_result['missing_pipeline_stage']} "
                "missing pipeline-stage links"
            )

        if field_result["category_anomalies"]:
            all_failures.append(
                f"{field_result['category_anomalies']} "
                "category anomalies"
            )

        review_count = int(
            field_result["status_counts"].get(
                "REVIEW",
                0,
            )
        )

        invalid_count = int(
            field_result["status_counts"].get(
                "INVALID",
                0,
            )
        )

        if review_count:
            all_failures.append(
                f"{review_count} Mining staging records are REVIEW"
            )

        if invalid_count:
            all_failures.append(
                f"{invalid_count} Mining staging records are INVALID"
            )

        # ----------------------------------------------------
        # 4. NGDR facility IDs
        # ----------------------------------------------------

        all_failures.extend(
            validate_ngdr_ids(conn)
        )

        # ----------------------------------------------------
        # 5. Lease RAW
        # ----------------------------------------------------

        lease_result = validate_lease_raw(
            conn
        )

        all_failures.extend(
            lease_result["failures"]
        )

        # ----------------------------------------------------
        # 6. Facility <-> lease relationship
        # ----------------------------------------------------

        all_failures.extend(
            validate_facility_lease_linkage(
                conn,
                lease_result,
            )
        )

        # ----------------------------------------------------
        # 7. Multiple polygon summary
        # ----------------------------------------------------

        print_multipolygon_examples(
            lease_result
        )

        # ----------------------------------------------------
        # Final validation
        # ----------------------------------------------------

        total_read = (
            population_result["total"]
            + EXPECTED_LEASE_FEATURES
        )

        total_written = population_result["total"]

        if all_failures:

            print(
                "\nMINING STAGING VALIDATION FAILED"
            )

            print(
                "--------------------------------------"
            )

            print(
                f"Failure count: {len(all_failures)}"
            )

            for failure in all_failures:
                print(
                    f"  - {failure}"
                )

            raise RuntimeError(
                "Mining staging validation found "
                f"{len(all_failures)} issue(s)."
            )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read=total_read,
            records_written=total_written,
        )

        print(
            "\n[8/8] MINING STAGING VALIDATION SUCCESS"
        )

        print(
            "------------------------------------------"
        )

        print(
            "Mining staging records validated : "
            f"{population_result['total']}"
        )

        print(
            "Lease RAW features validated     : "
            f"{EXPECTED_LEASE_FEATURES}"
        )

        print(
            "Exact facility/lease overlap     : "
            f"{EXPECTED_UNIQUE_MINE_CODES}"
        )

        print(
            "Multiple-polygon mine codes      : "
            f"{lease_result['multi_polygon_mine_count']}"
        )

        print(
            "Pipeline Run ID                   : "
            f"{pipeline_run_id}"
        )

        print(
            "\nMining is ready for the CORE load stage."
        )

    except Exception as exc:

        print(
            "\nMINING STAGING VALIDATION FAILED"
        )

        print(
            "--------------------------------------"
        )

        print(
            type(exc).__name__
        )

        print(
            exc
        )

        if conn is not None and pipeline_run_id is not None:

            fail_pipeline(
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