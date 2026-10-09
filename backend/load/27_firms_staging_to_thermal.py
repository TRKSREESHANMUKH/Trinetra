import os
import sys
import json
from datetime import datetime, timezone

import psycopg2


# ============================================================
# STEP 27
# NASA FIRMS STAGING -> THERMAL
#
# Database: industrial_thermal_intelligence
# Source: NASA_FIRMS
# Source snapshot: source_file_id = 10
#
# Only VALID India-scoped staging observations are promoted.
#
# IMPORTANT:
# thermal.firms_observations.geometry is a GENERATED column.
# PostgreSQL calculates it automatically from latitude/longitude.
#
# STAGING
#    ↓
# validation_status = VALID
#    ↓
# thermal.firms_observations
#
# This stage does NOT perform:
#   - event clustering
#   - ML
#   - anomaly detection
#   - facility matching
# ============================================================


DB_NAME = "industrial_thermal_intelligence"

SOURCE_NAME = "NASA_FIRMS"
EXPECTED_SOURCE_FILE_ID = 10

PIPELINE_NAME = "FIRMS_STAGING_TO_THERMAL"
PIPELINE_VERSION = "1.1.0"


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
            f"FIRMS_TO_THERMAL_"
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
                        "promotion_rule": "validation_status=VALID",
                        "destination": "thermal.firms_observations",
                        "generated_geometry": True,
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
                'STAGING_TO_THERMAL',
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
            SET
                status = 'FAILED'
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
    print("STEP 27 - NASA FIRMS STAGING -> THERMAL")
    print("=" * 72)
    print("Geometry       : GENERATED BY DATABASE")
    print("Promotion rule : validation_status = VALID")
    print()

    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        # --------------------------------------------------------
        # Database
        # --------------------------------------------------------

        conn = get_connection()

        verify_database(conn)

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
        # Verify staging source snapshot
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*),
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
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status NOT IN (
                            'VALID',
                            'INVALID',
                            'REVIEW',
                            'PENDING'
                        )
                    )
                FROM staging.firms_records
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            (
                staging_total,
                staging_valid,
                staging_invalid,
                staging_review,
                staging_pending,
                unexpected_status_count,
            ) = cur.fetchone()

        print("===== STAGING SOURCE =====")
        print(f"Total staging records : {staging_total}")
        print(f"VALID                 : {staging_valid}")
        print(f"INVALID               : {staging_invalid}")
        print(f"REVIEW                : {staging_review}")
        print(f"PENDING               : {staging_pending}")
        print(
            f"Unexpected statuses   : "
            f"{unexpected_status_count}"
        )
        print()

        if staging_total == 0:
            raise RuntimeError(
                "No NASA FIRMS staging records found."
            )

        if unexpected_status_count != 0:
            raise RuntimeError(
                "Unexpected validation statuses exist."
            )

        if staging_review != 0:
            raise RuntimeError(
                f"Unexpected REVIEW records: {staging_review}"
            )

        if staging_pending != 0:
            raise RuntimeError(
                f"Unexpected PENDING records: {staging_pending}"
            )

        # --------------------------------------------------------
        # Validate VALID rows have RAW lineage
        # and correct source snapshot.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                LEFT JOIN raw.firms_records r
                  ON r.source_record_id = s.source_record_id
                WHERE s.source = %s
                  AND s.validation_status = 'VALID'
                  AND (
                      r.raw_firms_id IS NULL
                      OR r.source_file_id <> %s
                      OR r.source <> %s
                  );
                """,
                (
                    SOURCE_NAME,
                    EXPECTED_SOURCE_FILE_ID,
                    SOURCE_NAME,
                ),
            )

            lineage_failures = cur.fetchone()[0]

        print(
            f"VALID lineage failures : "
            f"{lineage_failures}"
        )

        if lineage_failures != 0:
            raise RuntimeError(
                "VALID staging records have incorrect or missing RAW lineage."
            )

        # --------------------------------------------------------
        # Verify all VALID staging observations are inside India.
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

        print(
            f"VALID outside India     : "
            f"{valid_outside_india}"
        )

        if valid_outside_india != 0:
            raise RuntimeError(
                "VALID staging records outside India detected."
            )

        # --------------------------------------------------------
        # Verify VALID staging geometry itself.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE geometry IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND NOT ST_IsValid(
                              geometry::geometry
                          )
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND ST_SRID(
                              geometry::geometry
                          ) <> 4326
                    )
                FROM staging.firms_records
                WHERE source = %s
                  AND validation_status = 'VALID';
                """,
                (SOURCE_NAME,),
            )

            (
                staging_null_geometry,
                staging_invalid_geometry,
                staging_wrong_srid,
            ) = cur.fetchone()

        print(
            f"VALID null geometry     : "
            f"{staging_null_geometry}"
        )

        print(
            f"VALID invalid geometry  : "
            f"{staging_invalid_geometry}"
        )

        print(
            f"VALID wrong SRID        : "
            f"{staging_wrong_srid}"
        )

        if staging_null_geometry != 0:
            raise RuntimeError(
                "VALID staging observations contain NULL geometry."
            )

        if staging_invalid_geometry != 0:
            raise RuntimeError(
                "VALID staging observations contain invalid geometry."
            )

        if staging_wrong_srid != 0:
            raise RuntimeError(
                "VALID staging observations have SRID != 4326."
            )

        # --------------------------------------------------------
        # Promote VALID records.
        #
        # IMPORTANT:
        # geometry is intentionally excluded because it is a
        # GENERATED column in thermal.firms_observations.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                INSERT INTO thermal.firms_observations (
                    source,
                    source_record_id,
                    acquisition_date,
                    acquisition_time,
                    acquisition_timestamp,
                    latitude,
                    longitude,
                    bright_ti4,
                    bright_ti5,
                    scan,
                    track,
                    frp,
                    satellite,
                    instrument,
                    confidence,
                    daynight,
                    version,
                    raw_firms_id,
                    ingested_at
                )
                SELECT
                    s.source,
                    s.source_record_id,
                    s.acquisition_date,
                    s.acquisition_time,
                    s.acquisition_timestamp,
                    s.latitude,
                    s.longitude,
                    s.bright_ti4,
                    s.bright_ti5,
                    s.scan,
                    s.track,
                    s.frp,
                    s.satellite,
                    s.instrument,
                    s.confidence,
                    s.daynight,
                    s.version,
                    r.raw_firms_id,
                    r.ingested_at
                FROM staging.firms_records s
                JOIN raw.firms_records r
                  ON r.source_record_id = s.source_record_id
                WHERE s.source = %s
                  AND s.validation_status = 'VALID'
                  AND r.source = %s
                  AND r.source_file_id = %s
                ON CONFLICT (source, source_record_id)
                DO UPDATE SET
                    acquisition_date =
                        EXCLUDED.acquisition_date,
                    acquisition_time =
                        EXCLUDED.acquisition_time,
                    acquisition_timestamp =
                        EXCLUDED.acquisition_timestamp,
                    latitude =
                        EXCLUDED.latitude,
                    longitude =
                        EXCLUDED.longitude,
                    bright_ti4 =
                        EXCLUDED.bright_ti4,
                    bright_ti5 =
                        EXCLUDED.bright_ti5,
                    scan =
                        EXCLUDED.scan,
                    track =
                        EXCLUDED.track,
                    frp =
                        EXCLUDED.frp,
                    satellite =
                        EXCLUDED.satellite,
                    instrument =
                        EXCLUDED.instrument,
                    confidence =
                        EXCLUDED.confidence,
                    daynight =
                        EXCLUDED.daynight,
                    version =
                        EXCLUDED.version,
                    raw_firms_id =
                        EXCLUDED.raw_firms_id,
                    ingested_at =
                        EXCLUDED.ingested_at;
                """,
                (
                    SOURCE_NAME,
                    SOURCE_NAME,
                    EXPECTED_SOURCE_FILE_ID,
                ),
            )

            rows_affected = cur.rowcount

        conn.commit()

        # --------------------------------------------------------
        # Final THERMAL QA
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (
                        WHERE source_record_id IS NOT NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE latitude IS NULL
                           OR longitude IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND NOT ST_IsValid(
                              geometry::geometry
                          )
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND ST_SRID(
                              geometry::geometry
                          ) <> 4326
                    ),
                    COUNT(*) FILTER (
                        WHERE frp IS NOT NULL
                          AND frp < 0
                    )
                FROM thermal.firms_observations
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            (
                thermal_total,
                thermal_source_record_count,
                thermal_null_coordinates,
                thermal_null_geometry,
                thermal_invalid_geometry,
                thermal_wrong_srid,
                thermal_negative_frp,
            ) = cur.fetchone()

        # --------------------------------------------------------
        # Source-record uniqueness
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM (
                    SELECT source_record_id
                    FROM thermal.firms_observations
                    WHERE source = %s
                    GROUP BY source_record_id
                    HAVING COUNT(*) > 1
                ) d;
                """,
                (SOURCE_NAME,),
            )

            thermal_duplicate_groups = cur.fetchone()[0]

        # --------------------------------------------------------
        # Verify every promoted VALID staging record exists
        # in THERMAL.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM staging.firms_records s
                LEFT JOIN thermal.firms_observations t
                  ON t.source = s.source
                 AND t.source_record_id = s.source_record_id
                WHERE s.source = %s
                  AND s.validation_status = 'VALID'
                  AND t.observation_id IS NULL;
                """,
                (SOURCE_NAME,),
            )

            missing_promotions = cur.fetchone()[0]

        # --------------------------------------------------------
        # Verify no INVALID staging row was promoted.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM thermal.firms_observations t
                JOIN staging.firms_records s
                  ON s.source = t.source
                 AND s.source_record_id = t.source_record_id
                WHERE t.source = %s
                  AND s.validation_status <> 'VALID';
                """,
                (SOURCE_NAME,),
            )

            invalid_promotions = cur.fetchone()[0]

        # --------------------------------------------------------
        # Final hard QA
        # --------------------------------------------------------

        failures = []

        if thermal_source_record_count != staging_valid:
            failures.append(
                "THERMAL source-record count does not match "
                "VALID STAGING count."
            )

        if thermal_null_coordinates != 0:
            failures.append(
                f"THERMAL NULL coordinates: "
                f"{thermal_null_coordinates}"
            )

        if thermal_null_geometry != 0:
            failures.append(
                f"THERMAL NULL geometry: "
                f"{thermal_null_geometry}"
            )

        if thermal_invalid_geometry != 0:
            failures.append(
                f"THERMAL invalid geometry: "
                f"{thermal_invalid_geometry}"
            )

        if thermal_wrong_srid != 0:
            failures.append(
                f"THERMAL wrong SRID: "
                f"{thermal_wrong_srid}"
            )

        if thermal_negative_frp != 0:
            failures.append(
                f"THERMAL negative FRP: "
                f"{thermal_negative_frp}"
            )

        if thermal_duplicate_groups != 0:
            failures.append(
                f"THERMAL duplicate source-record groups: "
                f"{thermal_duplicate_groups}"
            )

        if missing_promotions != 0:
            failures.append(
                f"Missing VALID promotions: "
                f"{missing_promotions}"
            )

        if invalid_promotions != 0:
            failures.append(
                f"Invalid staging rows promoted: "
                f"{invalid_promotions}"
            )

        if failures:

            raise RuntimeError(
                " | ".join(failures)
            )

        # --------------------------------------------------------
        # Final result
        # --------------------------------------------------------

        print()
        print("=" * 72)
        print("STEP 27 RESULT")
        print("=" * 72)
        print(
            f"STAGING total           : "
            f"{staging_total}"
        )
        print(
            f"VALID promoted          : "
            f"{staging_valid}"
        )
        print(
            f"INVALID retained        : "
            f"{staging_invalid}"
        )
        print(
            f"Rows affected           : "
            f"{rows_affected}"
        )
        print(
            f"THERMAL total           : "
            f"{thermal_total}"
        )
        print(
            f"THERMAL NULL coordinates: "
            f"{thermal_null_coordinates}"
        )
        print(
            f"THERMAL NULL geometry   : "
            f"{thermal_null_geometry}"
        )
        print(
            f"Invalid geometry        : "
            f"{thermal_invalid_geometry}"
        )
        print(
            f"Wrong SRID              : "
            f"{thermal_wrong_srid}"
        )
        print(
            f"Duplicate groups        : "
            f"{thermal_duplicate_groups}"
        )
        print(
            f"Missing promotions      : "
            f"{missing_promotions}"
        )
        print(
            f"Invalid promotions      : "
            f"{invalid_promotions}"
        )

        update_audit_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            staging_total,
            staging_valid,
            staging_invalid,
        )

        print()
        print("STEP 27 COMPLETED SUCCESSFULLY.")

    except Exception as exc:

        print()
        print("=" * 72)
        print("STEP 27 FAILED")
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