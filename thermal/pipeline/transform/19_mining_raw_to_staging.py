from __future__ import annotations

import json
import os
import re
import sys
import uuid
from datetime import datetime

import psycopg2


# ============================================================
# 19_mining_raw_to_staging.py
#
# PURPOSE
#   Normalize Mining facility-related RAW records into
#   staging.industrial_records.
#
# SOURCES PROMOTED TO GENERIC INDUSTRIAL STAGING
#   1. NGDR_MINING_FACILITIES       2460
#   2. GEM_COAL_MINE_TRACKER         366
#   3. GEM_IRON_ORE_MINE_TRACKER     225
#
# NOT PROMOTED HERE
#   NGDR_MINING_LEASE_BOUNDARIES    2495
#
# WHY
#   Lease GeoJSON is a geometry-specific source and already has
#   the deterministic relationship:
#
#       facility_id = mine_code
#
#   It will be validated and loaded into core.mining_leases
#   during the Mining CORE load stage.
#
# IMPORTANT
#   - Writes ONLY to staging.industrial_records + audit tables.
#   - Does not write CORE.
#   - Does not create polygons.
#   - Does not perform entity resolution.
#   - Does not force GEM coal/iron records to become new facilities.
#   - India-only screening is applied to all three facility sources.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "MINING_RAW_TO_STAGING"
PIPELINE_VERSION = "1.0.0"
STAGE_ORDER = 19


MINING_SOURCES = {
    "NGDR_MINING_FACILITIES": {
        "role": "CANONICAL_MINING_FACILITY",
        "expected": 2460,
    },
    "GEM_COAL_MINE_TRACKER": {
        "role": "SUPPLEMENTARY_COAL_INVENTORY",
        "expected": 366,
    },
    "GEM_IRON_ORE_MINE_TRACKER": {
        "role": "SUPPLEMENTARY_IRON_ORE_INVENTORY",
        "expected": 225,
    },
}


LEASE_SOURCE = "NGDR_MINING_LEASE_BOUNDARIES"


# ------------------------------------------------------------
# India coordinate screening bounds
# ------------------------------------------------------------
# This is only a screening rule.
# It is NOT the authoritative India boundary polygon.
# ------------------------------------------------------------

INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ============================================================
# Utility functions
# ============================================================

def clean_text(value):
    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        return value if value else None

    return str(value).strip() or None


def to_float(value):
    if value is None or value == "":
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_text(value):
    value = clean_text(value)

    if not value:
        return None

    value = value.upper()
    value = re.sub(r"[^A-Z0-9]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value or None


def india_coordinate_check(latitude, longitude):
    if latitude is None or longitude is None:
        return False

    if not (INDIA_MIN_LAT <= latitude <= INDIA_MAX_LAT):
        return False

    if not (INDIA_MIN_LON <= longitude <= INDIA_MAX_LON):
        return False

    return True


# ============================================================
# Database connection
# ============================================================

def connect_database():
    print("\n[1/7] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    # Safety check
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


# ============================================================
# Audit: pipeline run + stage
# ============================================================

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
                "MINING_RAW_TO_STAGING",
                STAGE_ORDER,
            ),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


# ============================================================
# Verify RAW source counts
# ============================================================

def verify_raw_sources(conn):
    print("\n[2/7] Verifying Mining RAW sources...")

    result = {}

    with conn.cursor() as cur:

        for source_name, metadata in MINING_SOURCES.items():

            cur.execute(
                """
                SELECT
                    source_file_id,
                    COUNT(*) AS record_count
                FROM raw.official_records
                WHERE source_name = %s
                GROUP BY source_file_id
                ORDER BY source_file_id DESC;
                """,
                (source_name,),
            )

            rows = cur.fetchall()

            if not rows:
                raise RuntimeError(
                    f"No RAW records found for source: {source_name}"
                )

            if len(rows) != 1:
                raise RuntimeError(
                    f"Expected exactly one RAW source_file_id for "
                    f"{source_name}; found {len(rows)}."
                )

            source_file_id, record_count = rows[0]

            record_count = int(record_count)

            if record_count != metadata["expected"]:
                raise RuntimeError(
                    f"RAW count mismatch for {source_name}: "
                    f"expected {metadata['expected']}, "
                    f"found {record_count}"
                )

            result[source_name] = {
                "source_file_id": source_file_id,
                "record_count": record_count,
            }

            print(
                f"  {source_name}: "
                f"source_file_id={source_file_id}, "
                f"records={record_count}"
            )

        # Verify lease data exists in RAW
        cur.execute(
            """
            SELECT COUNT(*)
            FROM raw.official_records
            WHERE source_name = %s;
            """,
            (LEASE_SOURCE,),
        )

        lease_count = int(cur.fetchone()[0])

        if lease_count != 2495:
            raise RuntimeError(
                f"Lease RAW count mismatch: "
                f"expected 2495, "
                f"found {lease_count}"
            )

        print(
            f"  {LEASE_SOURCE}: "
            f"records={lease_count} "
            f"(kept in RAW for geometry-specific loading)"
        )

    return result


# ============================================================
# Make sure Mining staging is not already loaded
# ============================================================

def verify_staging_is_clean(conn):
    print("\n[3/7] Checking existing Mining staging records...")

    source_list = tuple(MINING_SOURCES.keys())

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
            (source_list,),
        )

        rows = cur.fetchall()

    if rows:

        details = ", ".join(
            f"{source}={count}"
            for source, count in rows
        )

        raise RuntimeError(
            "Mining staging records already exist: "
            f"{details}\n"
            "Stopping to prevent duplicate staging ingestion."
        )

    print("  No existing Mining staging records found.")


# ============================================================
# Read RAW facility records
# ============================================================

def fetch_raw_records(conn):
    print("\n[4/7] Reading Mining RAW facility records...")

    source_list = tuple(MINING_SOURCES.keys())

    with conn.cursor() as cur:

        # IMPORTANT:
        # Actual RAW primary-key column is raw_official_id.
        # There is NO official_record_id column.
        cur.execute(
            """
            SELECT
                raw_official_id,
                source_file_id,
                source_name,
                dataset_name,
                source_record_id,
                payload
            FROM raw.official_records
            WHERE source_name IN %s
            ORDER BY source_name, raw_official_id;
            """,
            (source_list,),
        )

        rows = cur.fetchall()

    expected_total = sum(
        metadata["expected"]
        for metadata in MINING_SOURCES.values()
    )

    if len(rows) != expected_total:
        raise RuntimeError(
            f"Expected {expected_total} Mining facility RAW records, "
            f"found {len(rows)}."
        )

    print(
        f"  Total RAW facility records read: {len(rows)}"
    )

    return rows


# ============================================================
# Transform one RAW record
# ============================================================

def transform_record(row):

    (
        raw_official_id,
        source_file_id,
        source_name,
        dataset_name,
        source_record_id,
        payload,
    ) = row

    # JSONB should normally arrive as dict from psycopg2.
    # Defensive conversion in case it arrives as string.
    if isinstance(payload, str):
        payload = json.loads(payload)

    payload = payload or {}

    latitude = to_float(
        payload.get("latitude")
    )

    longitude = to_float(
        payload.get("longitude")
    )

    # --------------------------------------------------------
    # Canonical NGDR mining master
    # --------------------------------------------------------

    if source_name == "NGDR_MINING_FACILITIES":

        company_raw = clean_text(
            payload.get("owner")
        )

        site_name_raw = clean_text(
            payload.get("name")
        )

        unit_name_raw = None

        corporate_address_raw = None
        factory_address_raw = None

        state_raw = clean_text(
            payload.get("state")
        )

        district_raw = clean_text(
            payload.get("district")
        )

        city_raw = None
        locality_raw = None
        pincode_raw = None

        category_raw = (
            clean_text(payload.get("category"))
            or "mining"
        )

        # NGDR source does not provide an operational
        # status field in the inspected schema.
        operational_status_raw = None

    # --------------------------------------------------------
    # GEM Coal
    # --------------------------------------------------------

    elif source_name == "GEM_COAL_MINE_TRACKER":

        company_raw = clean_text(
            payload.get("owner")
        )

        site_name_raw = clean_text(
            payload.get("name")
        )

        unit_name_raw = None

        corporate_address_raw = None
        factory_address_raw = None
        state_raw = None
        district_raw = None
        city_raw = None
        locality_raw = None
        pincode_raw = None

        category_raw = (
            clean_text(payload.get("category"))
            or "mining"
        )

        operational_status_raw = clean_text(
            payload.get("status")
        )

    # --------------------------------------------------------
    # GEM Iron Ore
    # --------------------------------------------------------

    elif source_name == "GEM_IRON_ORE_MINE_TRACKER":

        company_raw = clean_text(
            payload.get("owner")
        )

        site_name_raw = clean_text(
            payload.get("name")
        )

        unit_name_raw = None

        corporate_address_raw = None
        factory_address_raw = None
        state_raw = None
        district_raw = None
        city_raw = None
        locality_raw = None
        pincode_raw = None

        category_raw = (
            clean_text(payload.get("category"))
            or "mining"
        )

        operational_status_raw = clean_text(
            payload.get("status")
        )

    else:
        raise RuntimeError(
            f"Unexpected source encountered: {source_name}"
        )

    # --------------------------------------------------------
    # Normalization
    # --------------------------------------------------------

    company_normalized = normalize_text(
        company_raw
    )

    site_normalized = normalize_text(
        site_name_raw
    )

    unit_normalized = normalize_text(
        unit_name_raw
    )

    state_normalized = normalize_text(
        state_raw
    )

    district_normalized = normalize_text(
        district_raw
    )

    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    reasons = []

    validation_status = "VALID"

    if site_name_raw is None:
        reasons.append(
            "MISSING_FACILITY_NAME"
        )

    if latitude is None or longitude is None:

        reasons.append(
            "MISSING_COORDINATES"
        )

    elif not india_coordinate_check(
        latitude,
        longitude,
    ):

        reasons.append(
            "OUTSIDE_INDIA_SCREEN"
        )

    # Missing name is invalid for canonical facility use.
    # Outside-India is REVIEW rather than silent rejection.
    if reasons:

        if "OUTSIDE_INDIA_SCREEN" in reasons:
            validation_status = "REVIEW"
        else:
            validation_status = "INVALID"

    duplicate_candidate = False

    rejection_reason = (
        ";".join(reasons)
        if reasons
        else None
    )

    return {
        "source_name": source_name,
        "source_record_id": source_record_id,

        "company_raw": company_raw,
        "site_name_raw": site_name_raw,
        "unit_name_raw": unit_name_raw,

        "corporate_address_raw": corporate_address_raw,
        "factory_address_raw": factory_address_raw,

        "state_raw": state_raw,
        "district_raw": district_raw,
        "city_raw": city_raw,
        "locality_raw": locality_raw,
        "pincode_raw": pincode_raw,

        "category_raw": category_raw,

        "latitude_raw": latitude,
        "longitude_raw": longitude,

        "geometry_raw": None,

        "company_normalized": company_normalized,
        "site_normalized": site_normalized,
        "unit_normalized": unit_normalized,

        "state_normalized": state_normalized,
        "district_normalized": district_normalized,

        "operational_status_raw": operational_status_raw,

        "validation_status": validation_status,
        "duplicate_candidate": duplicate_candidate,
        "rejection_reason": rejection_reason,
    }


# ============================================================
# Duplicate candidate detection
# ============================================================

def mark_duplicate_candidates(records):
    print(
        "\n[5/7] Checking exact cross-source duplicate candidates..."
    )

    # Deliberately strict.
    #
    # Same normalized site name +
    # coordinates rounded to 4 decimal places.
    #
    # This only flags possible duplicates.
    # It does NOT decide that two records are the same facility.
    buckets = {}

    for index, record in enumerate(records):

        site = record["site_normalized"]

        lat = record["latitude_raw"]
        lon = record["longitude_raw"]

        if not site or lat is None or lon is None:
            continue

        key = (
            site,
            round(lat, 4),
            round(lon, 4),
        )

        buckets.setdefault(
            key,
            []
        ).append(index)

    flagged = 0

    for indices in buckets.values():

        sources = {
            records[index]["source_name"]
            for index in indices
        }

        # Only flag if multiple source systems contain
        # the same strict candidate.
        if len(sources) < 2:
            continue

        for index in indices:

            if not records[index]["duplicate_candidate"]:

                records[index]["duplicate_candidate"] = True

                flagged += 1

    print(
        "  Exact cross-source duplicate candidates: "
        f"{flagged}"
    )

    return records


# ============================================================
# Insert into staging.industrial_records
# ============================================================

def insert_staging_records(
    conn,
    records,
    pipeline_stage_id,
):

    print(
        "\n[6/7] Writing normalized records to staging..."
    )

    insert_sql = """
        INSERT INTO staging.industrial_records (
            source_name,
            source_record_id,

            company_raw,
            site_name_raw,
            unit_name_raw,

            corporate_address_raw,
            factory_address_raw,

            state_raw,
            district_raw,
            city_raw,
            locality_raw,
            pincode_raw,

            category_raw,

            latitude_raw,
            longitude_raw,
            geometry_raw,

            company_normalized,
            site_normalized,
            unit_normalized,

            state_normalized,
            district_normalized,

            operational_status_raw,

            validation_status,
            duplicate_candidate,
            rejection_reason,

            pipeline_stage_id,

            created_at,
            updated_at
        )
        VALUES (
            %s,
            %s,

            %s,
            %s,
            %s,

            %s,
            %s,

            %s,
            %s,
            %s,
            %s,
            %s,

            %s,

            %s,
            %s,
            %s,

            %s,
            %s,
            %s,

            %s,
            %s,

            %s,

            %s,
            %s,
            %s,

            %s,

            CURRENT_TIMESTAMP,
            CURRENT_TIMESTAMP
        );
    """

    inserted = 0

    with conn.cursor() as cur:

        for record in records:

            cur.execute(
                insert_sql,
                (
                    record["source_name"],
                    record["source_record_id"],

                    record["company_raw"],
                    record["site_name_raw"],
                    record["unit_name_raw"],

                    record["corporate_address_raw"],
                    record["factory_address_raw"],

                    record["state_raw"],
                    record["district_raw"],
                    record["city_raw"],
                    record["locality_raw"],
                    record["pincode_raw"],

                    record["category_raw"],

                    record["latitude_raw"],
                    record["longitude_raw"],
                    record["geometry_raw"],

                    record["company_normalized"],
                    record["site_normalized"],
                    record["unit_normalized"],

                    record["state_normalized"],
                    record["district_normalized"],

                    record["operational_status_raw"],

                    record["validation_status"],
                    record["duplicate_candidate"],
                    record["rejection_reason"],

                    pipeline_stage_id,
                ),
            )

            inserted += 1

    conn.commit()

    return inserted


# ============================================================
# Print staging transformation summary
# ============================================================

def summarize_staging(records):

    print(
        "\nStaging transformation summary"
    )

    print(
        "--------------------------------"
    )

    total = len(records)

    valid = sum(
        1
        for record in records
        if record["validation_status"] == "VALID"
    )

    review = sum(
        1
        for record in records
        if record["validation_status"] == "REVIEW"
    )

    invalid = sum(
        1
        for record in records
        if record["validation_status"] == "INVALID"
    )

    missing_names = sum(
        1
        for record in records
        if not record["site_name_raw"]
    )

    missing_coords = sum(
        1
        for record in records
        if (
            record["latitude_raw"] is None
            or record["longitude_raw"] is None
        )
    )

    india_screen_failures = sum(
        1
        for record in records
        if "OUTSIDE_INDIA_SCREEN"
        in (record["rejection_reason"] or "")
    )

    duplicate_candidates = sum(
        1
        for record in records
        if record["duplicate_candidate"]
    )

    print(
        f"Total transformed               : {total}"
    )

    print(
        f"VALID                            : {valid}"
    )

    print(
        f"REVIEW                           : {review}"
    )

    print(
        f"INVALID                          : {invalid}"
    )

    print(
        f"Missing facility names           : {missing_names}"
    )

    print(
        f"Missing coordinates              : {missing_coords}"
    )

    print(
        f"India-screen failures            : {india_screen_failures}"
    )

    print(
        f"Exact cross-source duplicates    : {duplicate_candidates}"
    )

    print(
        "\nSource breakdown:"
    )

    for source_name in MINING_SOURCES:

        subset = [
            record
            for record in records
            if record["source_name"] == source_name
        ]

        source_valid = sum(
            1
            for record in subset
            if record["validation_status"] == "VALID"
        )

        source_review = sum(
            1
            for record in subset
            if record["validation_status"] == "REVIEW"
        )

        source_invalid = sum(
            1
            for record in subset
            if record["validation_status"] == "INVALID"
        )

        print(
            f"  {source_name:32} "
            f"{len(subset):4} total | "
            f"{source_valid:4} valid | "
            f"{source_review:4} review | "
            f"{source_invalid:4} invalid"
        )


# ============================================================
# Finish successful audit
# ============================================================

def finish_pipeline(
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
                completed_at = CURRENT_TIMESTAMP,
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
                completed_at = CURRENT_TIMESTAMP,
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


# ============================================================
# Finish failed audit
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

        # ----------------------------------------------------
        # 1. Connect
        # ----------------------------------------------------

        conn = connect_database()

        (
            pipeline_run_id,
            pipeline_stage_id,
            run_id,
        ) = create_pipeline_run(conn)

        print(
            f"\nPipeline Run ID: {pipeline_run_id}"
        )

        print(
            f"Run ID         : {run_id}"
        )

        # ----------------------------------------------------
        # 2. Verify RAW
        # ----------------------------------------------------

        verify_raw_sources(conn)

        # ----------------------------------------------------
        # 3. Check staging
        # ----------------------------------------------------

        verify_staging_is_clean(conn)

        # ----------------------------------------------------
        # 4. Read RAW
        # ----------------------------------------------------

        raw_rows = fetch_raw_records(conn)

        # ----------------------------------------------------
        # Transform
        # ----------------------------------------------------

        records = [
            transform_record(row)
            for row in raw_rows
        ]

        # ----------------------------------------------------
        # 5. Duplicate candidates
        # ----------------------------------------------------

        records = mark_duplicate_candidates(
            records
        )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summarize_staging(
            records
        )

        # ----------------------------------------------------
        # 6. Insert
        # ----------------------------------------------------

        written = insert_staging_records(
            conn,
            records,
            pipeline_stage_id,
        )

        rejected = sum(
            1
            for record in records
            if record["validation_status"] == "INVALID"
        )

        # ----------------------------------------------------
        # Audit success
        # ----------------------------------------------------

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read=len(raw_rows),
            records_written=written,
            records_rejected=rejected,
        )

        # ----------------------------------------------------
        # 7. Final output
        # ----------------------------------------------------

        print(
            "\n[7/7] MINING RAW → STAGING SUCCESS"
        )

        print(
            "--------------------------------------"
        )

        print(
            f"RAW facility records read : {len(raw_rows)}"
        )

        print(
            f"Staging records written    : {written}"
        )

        print(
            "Expected                   : 3051"
        )

        print(
            f"Pipeline Run ID            : {pipeline_run_id}"
        )

        if written != 3051:

            print(
                "\nWARNING: staging output differs from "
                "the expected 3051 facility-related records."
            )

        print(
            "\nNOTE: 2495 lease GeoJSON features remain in RAW."
        )

        print(
            "They are intentionally not inserted into "
            "staging.industrial_records."
        )

    except Exception as exc:

        print(
            "\nMINING RAW → STAGING FAILED"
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