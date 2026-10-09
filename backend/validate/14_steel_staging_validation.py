from __future__ import annotations

import os
import sys
from datetime import datetime

import psycopg2


# ============================================================
# STEP 14 — STEEL STAGING VALIDATION
#
# Reads ONLY Steel records from:
#   staging.industrial_records
#
# Steel sources:
#   GEM_GLOBAL_IRON_STEEL_TRACKER
#   STEEL_PLANTS_SUPPLEMENTARY
#
# Validates:
#   - Steel row population
#   - source counts
#   - source_record_id uniqueness
#   - missing facility names
#   - coordinate completeness
#   - coordinate ranges
#   - unexpected geometry
#   - pipeline_stage_id completeness
#   - category values
#   - operational statuses
#   - REVIEW records
#
# Writes ONLY:
#   audit.pipeline_runs
#   audit.pipeline_stages
#
# DOES NOT MODIFY:
#   raw
#   staging
#   core
#
# IMPORTANT:
#   staging.industrial_records is shared by multiple industries.
#   Therefore this script ALWAYS filters to Steel source names.
# ============================================================


# ============================================================
# DATABASE CONFIGURATION
# ============================================================

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "STEEL_STAGING_VALIDATION"
PIPELINE_VERSION = "1.0.3"


# Steel source names already used by Step 12 / Step 13.
GEM_SOURCE = "GEM_GLOBAL_IRON_STEEL_TRACKER"
SUPP_SOURCE = "STEEL_PLANTS_SUPPLEMENTARY"


# Expected population established during source discovery
# and Step 12/13.
EXPECTED_TOTAL = 107
EXPECTED_GEM = 77
EXPECTED_SUPP = 30


# ============================================================
# DATABASE CONNECTION
# ============================================================

def connect_database():

    if not DB_CONFIG["password"]:

        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(
        **DB_CONFIG
    )

    # Safety check.
    if conn.info.dbname != "industrial_thermal_intelligence":

        actual_database = conn.info.dbname

        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual_database}\n"
            "Expected database: "
            "industrial_thermal_intelligence"
        )

    return conn


# ============================================================
# CREATE AUDIT RUN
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
                'STEEL_STAGING_VALIDATION',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (
                pipeline_run_id,
            ),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return (
        pipeline_run_id,
        pipeline_stage_id,
        run_id,
    )


# ============================================================
# SUMMARY
# ============================================================

def get_summary(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                COUNT(*) AS total_rows,

                COUNT(*) FILTER (
                    WHERE validation_status = 'VALID'
                ) AS valid_rows,

                COUNT(*) FILTER (
                    WHERE validation_status = 'REVIEW'
                ) AS review_rows,

                COUNT(*) FILTER (
                    WHERE validation_status = 'INVALID'
                ) AS invalid_rows,

                COUNT(*) FILTER (
                    WHERE duplicate_candidate = TRUE
                ) AS duplicate_candidates

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            );
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchone()


# ============================================================
# SOURCE COUNTS
# ============================================================

def get_source_counts(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_name,
                COUNT(*) AS record_count

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            )

            GROUP BY
                source_name

            ORDER BY
                source_name;
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchall()


# ============================================================
# DUPLICATE SOURCE RECORD IDS
# ============================================================

def get_duplicate_source_ids(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_name,
                source_record_id,
                COUNT(*) AS duplicate_count

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            )

            GROUP BY
                source_name,
                source_record_id

            HAVING COUNT(*) > 1

            ORDER BY
                source_name,
                source_record_id;
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchall()


# ============================================================
# FIELD QUALITY
# ============================================================

def get_quality_metrics(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT

                COUNT(*) FILTER (
                    WHERE site_name_raw IS NULL
                       OR btrim(site_name_raw) = ''
                ) AS missing_name,

                COUNT(*) FILTER (
                    WHERE latitude_raw IS NULL
                       OR longitude_raw IS NULL
                ) AS missing_coordinates,

                COUNT(*) FILTER (
                    WHERE latitude_raw IS NOT NULL
                      AND (
                          latitude_raw < -90
                          OR latitude_raw > 90
                      )
                ) AS invalid_latitude,

                COUNT(*) FILTER (
                    WHERE longitude_raw IS NOT NULL
                      AND (
                          longitude_raw < -180
                          OR longitude_raw > 180
                      )
                ) AS invalid_longitude,

                COUNT(*) FILTER (
                    WHERE geometry_raw IS NOT NULL
                ) AS geometry_values_present,

                COUNT(*) FILTER (
                    WHERE pipeline_stage_id IS NULL
                ) AS missing_pipeline_stage_id

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            );
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchone()


# ============================================================
# CATEGORY DISTRIBUTION
# ============================================================

def get_category_distribution(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_name,
                category_raw,
                COUNT(*) AS record_count

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            )

            GROUP BY
                source_name,
                category_raw

            ORDER BY
                source_name,
                category_raw;
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchall()


# ============================================================
# STATUS DISTRIBUTION
# ============================================================

def get_status_distribution(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_name,
                operational_status_raw,
                COUNT(*) AS record_count

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            )

            GROUP BY
                source_name,
                operational_status_raw

            ORDER BY
                source_name,
                operational_status_raw;
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchall()


# ============================================================
# REVIEW RECORDS
# ============================================================

def get_review_records(conn):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                staging_industrial_id,
                source_name,
                source_record_id,
                site_name_raw,
                category_raw,
                latitude_raw,
                longitude_raw,
                validation_status,
                duplicate_candidate,
                rejection_reason

            FROM staging.industrial_records

            WHERE source_name IN (
                %s,
                %s
            )

              AND validation_status = 'REVIEW'

            ORDER BY
                staging_industrial_id;
            """,
            (
                GEM_SOURCE,
                SUPP_SOURCE,
            ),
        )

        return cur.fetchall()


# ============================================================
# FINISH SUCCESS
# ============================================================

def finish_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_out,
    records_rejected,
    message=None,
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
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_read,
                records_out,
                records_rejected,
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
                records_rejected = %s,
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_out,
                records_rejected,
                message,
                pipeline_run_id,
            ),
        )

    conn.commit()


# ============================================================
# FINISH FAILURE
# ============================================================

def finish_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    message,
):

    try:

        # Clear any aborted transaction.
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
                (
                    pipeline_stage_id,
                ),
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
        print("STEP 14 — STEEL STAGING VALIDATION")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. CONNECT
        # ----------------------------------------------------

        print(
            "\n[1/7] Connecting to PostgreSQL..."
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
        ) = create_pipeline_run(
            conn
        )

        print(
            f"Pipeline Run ID: {pipeline_run_id}"
        )

        print(
            f"Run ID         : {run_id}"
        )

        # ----------------------------------------------------
        # 2. POPULATION
        # ----------------------------------------------------

        print(
            "\n[2/7] Checking Steel STAGING population..."
        )

        (
            total_rows,
            valid_rows,
            review_rows,
            invalid_rows,
            duplicate_candidates,
        ) = get_summary(
            conn
        )

        print(
            f"Total rows             : {total_rows}"
        )

        print(
            f"VALID                  : {valid_rows}"
        )

        print(
            f"REVIEW                 : {review_rows}"
        )

        print(
            f"INVALID                : {invalid_rows}"
        )

        print(
            f"Duplicate candidates   : "
            f"{duplicate_candidates}"
        )

        if total_rows != EXPECTED_TOTAL:

            raise RuntimeError(
                "Unexpected Steel STAGING total: "
                f"{total_rows}. "
                f"Expected {EXPECTED_TOTAL}."
            )

        # ----------------------------------------------------
        # 3. SOURCE LINEAGE
        # ----------------------------------------------------

        print(
            "\n[3/7] Checking source lineage..."
        )

        source_counts = (
            get_source_counts(conn)
        )

        source_map = {
            source_name: count
            for source_name, count in source_counts
        }

        for source_name, count in source_counts:

            print(
                f"{source_name}: {count}"
            )

        if source_map.get(
            GEM_SOURCE,
            0
        ) != EXPECTED_GEM:

            raise RuntimeError(
                "Unexpected GEM STAGING count: "
                f"{source_map.get(GEM_SOURCE, 0)}. "
                f"Expected {EXPECTED_GEM}."
            )

        if source_map.get(
            SUPP_SOURCE,
            0
        ) != EXPECTED_SUPP:

            raise RuntimeError(
                "Unexpected supplementary STAGING count: "
                f"{source_map.get(SUPP_SOURCE, 0)}. "
                f"Expected {EXPECTED_SUPP}."
            )

        # ----------------------------------------------------
        # 4. ID + FIELD QUALITY
        # ----------------------------------------------------

        print(
            "\n[4/7] Checking IDs and field quality..."
        )

        duplicate_ids = (
            get_duplicate_source_ids(
                conn
            )
        )

        (
            missing_name,
            missing_coordinates,
            invalid_latitude,
            invalid_longitude,
            geometry_values_present,
            missing_pipeline_stage_id,
        ) = get_quality_metrics(
            conn
        )

        print(
            "Duplicate source IDs   : "
            f"{len(duplicate_ids)}"
        )

        print(
            "Missing facility names : "
            f"{missing_name}"
        )

        print(
            "Missing coordinates    : "
            f"{missing_coordinates}"
        )

        print(
            "Invalid latitude values: "
            f"{invalid_latitude}"
        )

        print(
            "Invalid longitude vals : "
            f"{invalid_longitude}"
        )

        print(
            "Geometry values present: "
            f"{geometry_values_present}"
        )

        print(
            "Missing pipeline stage : "
            f"{missing_pipeline_stage_id}"
        )

        if duplicate_ids:

            raise RuntimeError(
                "Duplicate source_record_id values found."
            )

        if missing_coordinates > 0:

            raise RuntimeError(
                "Missing coordinates found."
            )

        if (
            invalid_latitude > 0
            or invalid_longitude > 0
        ):

            raise RuntimeError(
                "Invalid coordinate values found."
            )

        if geometry_values_present > 0:

            raise RuntimeError(
                "Unexpected geometry_raw values found. "
                "Geometry must not be fabricated in this stage."
            )

        if missing_pipeline_stage_id > 0:

            raise RuntimeError(
                "Missing pipeline_stage_id values found."
            )

        # ----------------------------------------------------
        # 5. CATEGORY + STATUS
        # ----------------------------------------------------

        print(
            "\n[5/7] Checking categories and statuses..."
        )

        categories = (
            get_category_distribution(
                conn
            )
        )

        print(
            "\nCategory distribution:"
        )

        for (
            source_name,
            category_raw,
            count,
        ) in categories:

            print(
                f"  {source_name} | "
                f"{category_raw} | "
                f"{count}"
            )

        for (
            source_name,
            category_raw,
            count,
        ) in categories:

            if (
                source_name == GEM_SOURCE
                and category_raw != "iron_steel"
            ):

                raise RuntimeError(
                    "Unexpected GEM category value: "
                    f"{category_raw}"
                )

            if (
                source_name == SUPP_SOURCE
                and category_raw != "steel"
            ):

                raise RuntimeError(
                    "Unexpected supplementary category value: "
                    f"{category_raw}"
                )

        statuses = (
            get_status_distribution(
                conn
            )
        )

        print(
            "\nStatus distribution:"
        )

        for (
            source_name,
            status,
            count,
        ) in statuses:

            print(
                f"  {source_name} | "
                f"{status} | "
                f"{count}"
            )

        # ----------------------------------------------------
        # 6. REVIEW RECORDS
        # ----------------------------------------------------

        print(
            "\n[6/7] Checking REVIEW records..."
        )

        review_records = (
            get_review_records(
                conn
            )
        )

        print(
            f"Review records: {len(review_records)}"
        )

        for record in review_records:

            (
                staging_id,
                source_name,
                source_record_id,
                site_name,
                category,
                latitude,
                longitude,
                validation_status,
                duplicate_candidate,
                rejection_reason,
            ) = record

            print(
                f"  staging_id={staging_id} | "
                f"source={source_name} | "
                f"source_record_id={source_record_id} | "
                f"name={site_name} | "
                f"reason={rejection_reason}"
            )

        # ----------------------------------------------------
        # 7. FINAL RESULT
        # ----------------------------------------------------

        print(
            "\n[7/7] Finalizing Steel STAGING validation..."
        )

        warnings = []

        if review_rows > 0:

            warnings.append(
                f"{review_rows} REVIEW record(s) require attention."
            )

        if duplicate_candidates > 0:

            warnings.append(
                f"{duplicate_candidates} duplicate candidate flag(s)."
            )

        if warnings:

            print(
                "\nSTEEL STAGING VALIDATION: WARN"
            )

            for warning in warnings:

                print(
                    f" - {warning}"
                )

            finish_success(
                conn=conn,
                pipeline_run_id=pipeline_run_id,
                pipeline_stage_id=pipeline_stage_id,
                records_read=total_rows,
                records_out=valid_rows,
                records_rejected=invalid_rows,
                message="; ".join(warnings),
            )

        else:

            print(
                "\nSTEEL STAGING VALIDATION: PASS"
            )

            finish_success(
                conn=conn,
                pipeline_run_id=pipeline_run_id,
                pipeline_stage_id=pipeline_stage_id,
                records_read=total_rows,
                records_out=valid_rows,
                records_rejected=invalid_rows,
                message=None,
            )

        print("-" * 72)

        print(
            f"Rows checked               : "
            f"{total_rows}"
        )

        print(
            f"VALID                     : "
            f"{valid_rows}"
        )

        print(
            f"REVIEW                    : "
            f"{review_rows}"
        )

        print(
            f"INVALID                   : "
            f"{invalid_rows}"
        )

        print(
            f"Duplicate source IDs      : "
            f"{len(duplicate_ids)}"
        )

        print(
            f"Pipeline Run ID            : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL STAGING VALIDATION FAILED"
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