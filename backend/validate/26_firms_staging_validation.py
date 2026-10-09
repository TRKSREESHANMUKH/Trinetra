import os
import sys
import json
from datetime import datetime, timezone

import psycopg2


# ============================================================
# STEP 26
# NASA FIRMS STAGING VALIDATION
#
# Database: industrial_thermal_intelligence
# Source snapshot: source_file_id = 10
#
# This script is an independent QUALITY GATE.
#
# It does not transform or modify FIRMS staging records.
# It validates staging before promotion to THERMAL.
# ============================================================


DB_NAME = "industrial_thermal_intelligence"

SOURCE_NAME = "NASA_FIRMS"
EXPECTED_SOURCE_FILE_ID = 10

PIPELINE_NAME = "FIRMS_STAGING_VALIDATION"
PIPELINE_VERSION = "1.0.0"

EXPECTED_TOTAL = 979
EXPECTED_VALID = 504
EXPECTED_INVALID = 475


def fail(message):
    print(f"ERROR: {message}")
    sys.exit(1)


def get_connection():
    password = os.environ.get("POSTGRES_PASSWORD")

    if not password:
        fail(
            "POSTGRES_PASSWORD environment variable is not configured."
        )

    return psycopg2.connect(
        host="localhost",
        port=5432,
        dbname=DB_NAME,
        user="postgres",
        password=password,
    )


def verify_database(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT current_database();")
        current_db = cur.fetchone()[0]

    if current_db != DB_NAME:
        fail(
            f"Database safety check failed. "
            f"Expected '{DB_NAME}', got '{current_db}'."
        )


def create_audit_run(conn):
    with conn.cursor() as cur:

        run_id = (
            f"FIRMS_VALIDATE_"
            f"{datetime.now(timezone.utc):%Y%m%d_%H%M%S_%f}"
        )

        cur.execute(
            """
            INSERT INTO audit.pipeline_runs (
                run_id,
                pipeline_name,
                pipeline_version,
                source_snapshot,
                status,
                records_read,
                records_written,
                records_rejected,
                metadata
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                'RUNNING',
                0,
                0,
                0,
                %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                f"source_file_id={EXPECTED_SOURCE_FILE_ID}",
                json.dumps(
                    {
                        "source": SOURCE_NAME,
                        "source_file_id": EXPECTED_SOURCE_FILE_ID,
                        "expected_total": EXPECTED_TOTAL,
                        "expected_valid": EXPECTED_VALID,
                        "expected_invalid": EXPECTED_INVALID,
                        "purpose": "independent_staging_quality_gate",
                    }
                ),
            ),
        )

        pipeline_run_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id


def create_audit_stage(conn, pipeline_run_id):
    with conn.cursor() as cur:

        cur.execute(
            """
            INSERT INTO audit.pipeline_stages (
                pipeline_run_id,
                stage_name,
                stage_order,
                status,
                records_in,
                records_out,
                records_rejected
            )
            VALUES (
                %s,
                'STAGING_VALIDATION',
                1,
                'RUNNING',
                0,
                0,
                0
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_stage_id


def update_audit_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
    records_rejected,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                pipeline_stage_id,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                pipeline_run_id,
            ),
        )

    conn.commit()


def update_audit_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET status = 'FAILED'
            WHERE pipeline_stage_id = %s;
            """,
            (pipeline_stage_id,),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status = 'FAILED',
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                str(error_message)[:4000],
                pipeline_run_id,
            ),
        )

    conn.commit()


def main():

    print("=" * 72)
    print("STEP 26 - NASA FIRMS STAGING VALIDATION")
    print("=" * 72)
    print()

    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        conn = get_connection()
        verify_database(conn)

        # --------------------------------------------------------
        # Verify India boundary reference
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM reference.india_boundary
                WHERE country_code = 'IND'
                  AND boundary_level = 'ADM0'
                  AND ST_SRID(geom) = 4326
                  AND ST_IsValid(geom)
                  AND NOT ST_IsEmpty(geom);
                """
            )

            boundary_count = cur.fetchone()[0]

        if boundary_count != 1:
            raise RuntimeError(
                "Validated India ADM0 boundary reference is unavailable."
            )

        print("India boundary reference : VERIFIED")

        # --------------------------------------------------------
        # Audit
        # --------------------------------------------------------

        pipeline_run_id = create_audit_run(conn)

        pipeline_stage_id = create_audit_stage(
            conn,
            pipeline_run_id,
        )

        print(f"Pipeline Run ID   : {pipeline_run_id}")
        print(f"Pipeline Stage ID : {pipeline_stage_id}")
        print()

        # --------------------------------------------------------
        # 1. Overall staging counts
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (
                        WHERE source = %s
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'INVALID'
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'REVIEW'
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'PENDING'
                    )
                FROM staging.firms_records;
                """,
                (SOURCE_NAME,),
            )

            (
                total,
                source_count,
                valid_count,
                invalid_count,
                review_count,
                pending_count,
            ) = cur.fetchone()

        print("===== BASIC COUNTS =====")
        print(f"Total staging records : {total}")
        print(f"NASA FIRMS records    : {source_count}")
        print(f"VALID                 : {valid_count}")
        print(f"INVALID               : {invalid_count}")
        print(f"REVIEW                : {review_count}")
        print(f"PENDING               : {pending_count}")
        print()

        # --------------------------------------------------------
        # 2. Unexpected source values
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records
                WHERE source <> %s;
                """,
                (SOURCE_NAME,),
            )

            unexpected_source = cur.fetchone()[0]

        # --------------------------------------------------------
        # 3. Duplicate source IDs
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM (
                    SELECT source_record_id
                    FROM staging.firms_records
                    WHERE source = %s
                    GROUP BY source_record_id
                    HAVING COUNT(*) > 1
                ) AS d;
                """,
                (SOURCE_NAME,),
            )

            duplicate_groups = cur.fetchone()[0]

        # --------------------------------------------------------
        # 4. RAW lineage coverage
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                LEFT JOIN raw.firms_records r
                  ON r.source_record_id = s.source_record_id
                WHERE s.source = %s
                  AND r.raw_firms_id IS NULL;
                """,
                (SOURCE_NAME,),
            )

            staging_without_raw = cur.fetchone()[0]

        # --------------------------------------------------------
        # 5. Wrong RAW source snapshot
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                JOIN raw.firms_records r
                  ON r.source_record_id = s.source_record_id
                WHERE s.source = %s
                  AND r.source_file_id <> %s;
                """,
                (
                    SOURCE_NAME,
                    EXPECTED_SOURCE_FILE_ID,
                ),
            )

            wrong_source_snapshot = cur.fetchone()[0]

        # --------------------------------------------------------
        # 6. Coordinate validation
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                          AND (
                              latitude IS NULL
                              OR longitude IS NULL
                          )
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                          AND (
                              latitude < -90
                              OR latitude > 90
                              OR longitude < -180
                              OR longitude > 180
                          )
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                          AND geometry IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                          AND geometry IS NOT NULL
                          AND ST_SRID(
                              geometry::geometry
                          ) <> 4326
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                          AND geometry IS NOT NULL
                          AND NOT ST_IsValid(
                              geometry::geometry
                          )
                    )
                FROM staging.firms_records
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            (
                valid_null_coordinates,
                valid_bad_coordinates,
                valid_null_geometry,
                valid_wrong_srid,
                valid_invalid_geometry,
            ) = cur.fetchone()

        # --------------------------------------------------------
        # 7. VALID records inside India
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                CROSS JOIN reference.india_boundary b
                WHERE s.source = %s
                  AND s.validation_status = 'VALID'
                  AND s.geometry IS NOT NULL
                  AND NOT ST_Covers(
                      b.geom,
                      s.geometry::geometry
                  );
                """,
                (SOURCE_NAME,),
            )

            valid_outside_india = cur.fetchone()[0]

        # --------------------------------------------------------
        # 8. INVALID records correctly explained
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records
                WHERE source = %s
                  AND validation_status = 'INVALID'
                  AND (
                      rejection_reason IS NULL
                      OR BTRIM(rejection_reason) = ''
                  );
                """,
                (SOURCE_NAME,),
            )

            invalid_without_reason = cur.fetchone()[0]

        # --------------------------------------------------------
        # 9. INVALID outside-India reconciliation
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                JOIN raw.firms_records r
                  ON r.source_record_id = s.source_record_id
                CROSS JOIN reference.india_boundary b
                WHERE s.source = %s
                  AND s.validation_status = 'INVALID'
                  AND s.rejection_reason =
                      'OUTSIDE_INDIA_BOUNDARY'
                  AND s.latitude IS NOT NULL
                  AND s.longitude IS NOT NULL
                  AND ST_Covers(
                      b.geom,
                      ST_SetSRID(
                          ST_MakePoint(
                              s.longitude,
                              s.latitude
                          ),
                          4326
                      )
                  );
                """,
                (SOURCE_NAME,),
            )

            invalid_claimed_outside_but_inside = cur.fetchone()[0]

        # --------------------------------------------------------
        # 10. Acquisition timestamp consistency
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records
                WHERE source = %s
                  AND validation_status = 'VALID'
                  AND (
                      acquisition_date IS NULL
                      OR acquisition_time IS NULL
                      OR acquisition_timestamp IS NULL
                  );
                """,
                (SOURCE_NAME,),
            )

            valid_missing_time_fields = cur.fetchone()[0]

        # --------------------------------------------------------
        # 11. Validation status sanity
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records
                WHERE source = %s
                  AND validation_status NOT IN (
                      'VALID',
                      'INVALID',
                      'REVIEW',
                      'PENDING'
                  );
                """,
                (SOURCE_NAME,),
            )

            invalid_status_values = cur.fetchone()[0]

        # --------------------------------------------------------
        # Print detailed QA
        # --------------------------------------------------------

        print("===== LINEAGE / UNIQUENESS =====")
        print(f"Unexpected source rows       : {unexpected_source}")
        print(f"Duplicate source ID groups   : {duplicate_groups}")
        print(f"Staging without RAW lineage  : {staging_without_raw}")
        print(f"Wrong RAW source snapshot    : {wrong_source_snapshot}")
        print()

        print("===== GEOMETRY / COORDINATE QA =====")
        print(f"VALID null coordinates       : {valid_null_coordinates}")
        print(f"VALID bad coordinates        : {valid_bad_coordinates}")
        print(f"VALID null geometry          : {valid_null_geometry}")
        print(f"VALID wrong SRID             : {valid_wrong_srid}")
        print(f"VALID invalid geometry       : {valid_invalid_geometry}")
        print(f"VALID outside India          : {valid_outside_india}")
        print()

        print("===== VALIDATION REASON QA =====")
        print(f"INVALID without reason       : {invalid_without_reason}")
        print(
            "Outside-labelled but inside : "
            f"{invalid_claimed_outside_but_inside}"
        )
        print()

        print("===== TIME QA =====")
        print(
            "VALID missing date/time/timestamp : "
            f"{valid_missing_time_fields}"
        )
        print()

        print("===== STATUS QA =====")
        print(f"Unexpected status values     : {invalid_status_values}")
        print()

        # --------------------------------------------------------
        # Hard quality gates
        # --------------------------------------------------------

        failures = []

        if total != EXPECTED_TOTAL:
            failures.append(
                f"Expected {EXPECTED_TOTAL} staging records, got {total}"
            )

        if source_count != EXPECTED_TOTAL:
            failures.append(
                f"Expected {EXPECTED_TOTAL} NASA FIRMS records, "
                f"got {source_count}"
            )

        if valid_count != EXPECTED_VALID:
            failures.append(
                f"Expected {EXPECTED_VALID} VALID records, "
                f"got {valid_count}"
            )

        if invalid_count != EXPECTED_INVALID:
            failures.append(
                f"Expected {EXPECTED_INVALID} INVALID records, "
                f"got {invalid_count}"
            )

        if review_count != 0:
            failures.append(
                f"Unexpected REVIEW records: {review_count}"
            )

        if pending_count != 0:
            failures.append(
                f"Unexpected PENDING records: {pending_count}"
            )

        if unexpected_source != 0:
            failures.append(
                f"Unexpected source rows: {unexpected_source}"
            )

        if duplicate_groups != 0:
            failures.append(
                f"Duplicate source_record_id groups: "
                f"{duplicate_groups}"
            )

        if staging_without_raw != 0:
            failures.append(
                f"Staging rows without RAW lineage: "
                f"{staging_without_raw}"
            )

        if wrong_source_snapshot != 0:
            failures.append(
                f"Rows linked to wrong source snapshot: "
                f"{wrong_source_snapshot}"
            )

        if valid_null_coordinates != 0:
            failures.append(
                f"VALID rows with null coordinates: "
                f"{valid_null_coordinates}"
            )

        if valid_bad_coordinates != 0:
            failures.append(
                f"VALID rows with bad coordinates: "
                f"{valid_bad_coordinates}"
            )

        if valid_null_geometry != 0:
            failures.append(
                f"VALID rows with null geometry: "
                f"{valid_null_geometry}"
            )

        if valid_wrong_srid != 0:
            failures.append(
                f"VALID rows with wrong SRID: "
                f"{valid_wrong_srid}"
            )

        if valid_invalid_geometry != 0:
            failures.append(
                f"VALID rows with invalid geometry: "
                f"{valid_invalid_geometry}"
            )

        if valid_outside_india != 0:
            failures.append(
                f"VALID rows outside India boundary: "
                f"{valid_outside_india}"
            )

        if invalid_without_reason != 0:
            failures.append(
                f"INVALID rows without rejection reason: "
                f"{invalid_without_reason}"
            )

        if invalid_claimed_outside_but_inside != 0:
            failures.append(
                "Records marked OUTSIDE_INDIA_BOUNDARY "
                "but geometrically inside India."
            )

        if valid_missing_time_fields != 0:
            failures.append(
                f"VALID rows missing acquisition time data: "
                f"{valid_missing_time_fields}"
            )

        if invalid_status_values != 0:
            failures.append(
                f"Unexpected validation status values: "
                f"{invalid_status_values}"
            )

        # --------------------------------------------------------
        # Final result
        # --------------------------------------------------------

        if failures:

            print("=" * 72)
            print("STEP 26 QUALITY GATE: FAILED")
            print("=" * 72)

            for failure in failures:
                print(f"- {failure}")

            update_audit_failure(
                conn,
                pipeline_run_id,
                pipeline_stage_id,
                " | ".join(failures),
            )

            sys.exit(1)

        # --------------------------------------------------------
        # Success
        # --------------------------------------------------------

        update_audit_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            total,
            valid_count,
            invalid_count,
        )

        print("=" * 72)
        print("STEP 26 QUALITY GATE: PASSED")
        print("=" * 72)
        print()
        print("STAGING is approved for the THERMAL promotion stage.")

    except Exception as exc:

        print()
        print("=" * 72)
        print("STEP 26 FAILED")
        print("=" * 72)
        print(str(exc))

        if conn is not None:

            try:
                conn.rollback()
            except Exception:
                pass

            if (
                pipeline_run_id is not None
                and pipeline_stage_id is not None
            ):
                try:
                    update_audit_failure(
                        conn,
                        pipeline_run_id,
                        pipeline_stage_id,
                        str(exc),
                    )
                except Exception:
                    pass

        sys.exit(1)

    finally:

        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()