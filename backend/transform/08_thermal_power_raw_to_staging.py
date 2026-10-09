from __future__ import annotations

import os
import re
import sys
import uuid
from datetime import datetime

import psycopg2
from psycopg2.extras import Json, execute_batch


# ============================================================
# 08_thermal_power_raw_to_staging.py
# SIH 2026 — Industrial Fire & Persistent Thermal Source
# Intelligence Platform
#
# PURPOSE
#   Transform CHETNA thermal-power unit/year RAW records into
#   the common staging.industrial_records table.
#
# IMPORTANT MODEL
#   CHETNA rows are UNIT + FISCAL YEAR records.
#   We preserve that granularity through source_record_id and
#   unit_name_raw. CORE will later separate:
#
#       facility -> facility_units -> power_unit_metrics
#
# THIS SCRIPT DOES NOT WRITE TO CORE.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

EXPECTED_DATABASE = "industrial_thermal_intelligence"

SOURCE_NAME = "CHETNA_POWER_PLANTS"
DATASET_NAME = "CHETNA_THERMAL_POWER_UNIT_YEAR"

PIPELINE_NAME = "THERMAL_POWER_RAW_TO_STAGING"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "THERMAL_POWER_RAW_TO_STAGING"

ALLOWED_TYPES = {
    "THERMAL",
    "THER (GT)",
    "THER (DG)",
    "THER",
}


# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def clean_text(value):
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    return text


def normalize_name(value):
    text = clean_text(value)
    if not text:
        return None

    text = text.casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def to_float(value):
    text = clean_text(value)
    if text is None:
        return None

    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def normalize_power_status(value):
    """
    Map CHETNA unit_status values to the broad status vocabulary
    already used by core.facilities where possible.

    This is a normalization of source semantics, not a change to
    the original RAW value.
    """
    text = clean_text(value)

    if not text:
        return "UNKNOWN"

    upper = text.upper()

    if upper == "OPERATING":
        return "ACTIVE"

    if upper == "RETIRED":
        return "HISTORICAL"

    if upper == "CONSTRUCTION":
        return "UNDER_CONSTRUCTION"

    if upper in {"CANCELLED", "MOTHBALLED", "SHELVED"}:
        return "REQUIRES_VERIFICATION"

    return "REQUIRES_VERIFICATION"


def connect_db():
    print("\n[1/6] Connecting to PostgreSQL...")

    if DB_CONFIG["password"] == "":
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


# ------------------------------------------------------------
# AUDIT
# ------------------------------------------------------------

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
                status,
                metadata
            )
            VALUES (
                %s,
                %s,
                %s,
                CURRENT_TIMESTAMP,
                'RUNNING',
                %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                Json({
                    "source_name": SOURCE_NAME,
                    "dataset_name": DATASET_NAME,
                    "target_table": "staging.industrial_records",
                    "granularity": "unit_year",
                }),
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
            (run_pk, STAGE_NAME),
        )

        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


# ------------------------------------------------------------
# LOAD RAW
# ------------------------------------------------------------

def load_raw_records(conn):
    print("\n[2/6] Loading CHETNA thermal-power RAW records...")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                raw_official_id,
                source_record_id,
                payload
            FROM raw.official_records
            WHERE source_name = %s
              AND dataset_name = %s
            ORDER BY raw_official_id;
            """,
            (SOURCE_NAME, DATASET_NAME),
        )

        records = cur.fetchall()

    if not records:
        raise RuntimeError(
            "No thermal-power RAW records found for "
            f"source_name={SOURCE_NAME!r} and "
            f"dataset_name={DATASET_NAME!r}."
        )

    print(f"RAW records found: {len(records)}")
    return records


# ------------------------------------------------------------
# TRANSFORMATION + VALIDATION
# ------------------------------------------------------------

def transform_record(source_record_id, payload, stage_pk):
    if not isinstance(payload, dict):
        raise RuntimeError(
            f"RAW record {source_record_id!r} payload is not a JSON object."
        )

    plant_name = clean_text(payload.get("plant_name"))
    unit_name = clean_text(payload.get("unit"))
    state = clean_text(payload.get("state_id"))
    category_type = clean_text(payload.get("_source_type_normalized"))
    fiscal_year = clean_text(payload.get("fiscal_year"))

    latitude = to_float(payload.get("latitude"))
    longitude = to_float(payload.get("longitude"))

    coord_present = latitude is not None and longitude is not None
    coord_valid = (
        coord_present
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
    )

    identity_missing = []

    if not plant_name:
        identity_missing.append("plant_name")

    if not unit_name:
        identity_missing.append("unit")

    if not state:
        identity_missing.append("state_id")

    if not fiscal_year:
        identity_missing.append("fiscal_year")

    if not category_type:
        identity_missing.append("type")

    if category_type:
        normalized_type = category_type.strip().upper()
        type_valid = normalized_type in ALLOWED_TYPES
    else:
        type_valid = False

    source_status = clean_text(payload.get("unit_status"))
    normalized_status = normalize_power_status(source_status)

    if identity_missing:
        validation_status = "INVALID"
        rejection_reason = (
            "Missing required source fields: "
            + ", ".join(identity_missing)
        )

    elif not type_valid:
        validation_status = "INVALID"
        rejection_reason = (
            "Source type is not an allowed thermal-power type."
        )

    elif not coord_valid:
        validation_status = "INVALID"
        rejection_reason = "Invalid or missing latitude/longitude."

    elif normalized_status in {
        "UNKNOWN",
        "REQUIRES_VERIFICATION",
    }:
        validation_status = "REVIEW"

        if not source_status:
            rejection_reason = (
                "Unit status is missing in the CHETNA source record."
            )
        else:
            rejection_reason = (
                "Unit status requires semantic verification before "
                "canonical facility promotion."
            )

    else:
        validation_status = "VALID"
        rejection_reason = None

    return {
        "source_name": SOURCE_NAME,
        "source_record_id": clean_text(source_record_id),

        # CHETNA does not provide a dedicated company/owner field
        # in this 40-column source. Do not invent one.
        "company_raw": None,

        "site_name_raw": plant_name,
        "unit_name_raw": unit_name,

        "corporate_address_raw": None,
        "factory_address_raw": None,

        "state_raw": state,
        "district_raw": None,
        "city_raw": None,
        "locality_raw": None,
        "pincode_raw": None,

        "category_raw": "THERMAL_POWER",

        "latitude_raw": latitude,
        "longitude_raw": longitude,

        # Geometry is intentionally left NULL here. CORE will keep
        # point coordinates and geometry as separate concepts.
        "geometry_raw": None,

        "company_normalized": None,
        "site_normalized": normalize_name(plant_name),
        "unit_normalized": normalize_name(unit_name),
        "state_normalized": normalize_name(state),
        "district_normalized": None,

        "operational_status_raw": normalized_status,

        "validation_status": validation_status,
        "rejection_reason": rejection_reason,

        # Annual rows for the same facility/unit are intentional.
        # We must NOT mark them as duplicates merely because their
        # plant/unit identity repeats across fiscal years.
        "duplicate_candidate": False,

        "pipeline_stage_id": stage_pk,

        "_coordinate_valid": coord_valid,
        "_fiscal_year": fiscal_year,
        "_source_type": category_type,
        "_source_unit_status": source_status,
    }


# ------------------------------------------------------------
# WRITE STAGING
# ------------------------------------------------------------

def write_staging(conn, rows):
    print("\n[4/6] Writing rows into staging.industrial_records...")

    sql = """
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
            rejection_reason,
            duplicate_candidate,
            pipeline_stage_id
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            NULL,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s
        )
        ON CONFLICT (source_name, source_record_id)
        DO UPDATE SET
            company_raw = EXCLUDED.company_raw,
            site_name_raw = EXCLUDED.site_name_raw,
            unit_name_raw = EXCLUDED.unit_name_raw,
            corporate_address_raw = EXCLUDED.corporate_address_raw,
            factory_address_raw = EXCLUDED.factory_address_raw,
            state_raw = EXCLUDED.state_raw,
            district_raw = EXCLUDED.district_raw,
            city_raw = EXCLUDED.city_raw,
            locality_raw = EXCLUDED.locality_raw,
            pincode_raw = EXCLUDED.pincode_raw,
            category_raw = EXCLUDED.category_raw,
            latitude_raw = EXCLUDED.latitude_raw,
            longitude_raw = EXCLUDED.longitude_raw,
            geometry_raw = EXCLUDED.geometry_raw,
            company_normalized = EXCLUDED.company_normalized,
            site_normalized = EXCLUDED.site_normalized,
            unit_normalized = EXCLUDED.unit_normalized,
            state_normalized = EXCLUDED.state_normalized,
            district_normalized = EXCLUDED.district_normalized,
            operational_status_raw = EXCLUDED.operational_status_raw,
            validation_status = EXCLUDED.validation_status,
            rejection_reason = EXCLUDED.rejection_reason,
            duplicate_candidate = EXCLUDED.duplicate_candidate,
            pipeline_stage_id = EXCLUDED.pipeline_stage_id,
            updated_at = CURRENT_TIMESTAMP;
    """

    values = [
        (
            row["source_name"],
            row["source_record_id"],
            row["company_raw"],
            row["site_name_raw"],
            row["unit_name_raw"],
            row["corporate_address_raw"],
            row["factory_address_raw"],
            row["state_raw"],
            row["district_raw"],
            row["city_raw"],
            row["locality_raw"],
            row["pincode_raw"],
            row["category_raw"],
            row["latitude_raw"],
            row["longitude_raw"],
            row["company_normalized"],
            row["site_normalized"],
            row["unit_normalized"],
            row["state_normalized"],
            row["district_normalized"],
            row["operational_status_raw"],
            row["validation_status"],
            row["rejection_reason"],
            row["duplicate_candidate"],
            row["pipeline_stage_id"],
        )
        for row in rows
    ]

    with conn.cursor() as cur:
        execute_batch(
            cur,
            sql,
            values,
            page_size=500,
        )

    conn.commit()
    return len(values)


# ------------------------------------------------------------
# DATA QUALITY
# ------------------------------------------------------------

def write_quality_result(conn, stage_pk, rows):
    total = len(rows)

    valid = sum(
        row["validation_status"] == "VALID"
        for row in rows
    )

    review = sum(
        row["validation_status"] == "REVIEW"
        for row in rows
    )

    invalid = sum(
        row["validation_status"] == "INVALID"
        for row in rows
    )

    duplicate_candidates = sum(
        row["duplicate_candidate"]
        for row in rows
    )

    coordinate_valid = sum(
        row["_coordinate_valid"]
        for row in rows
    )

    missing_source_status = sum(
        row["_source_unit_status"] is None
        for row in rows
    )

    status = "PASS" if invalid == 0 else "WARN"

    details = {
        "total": total,
        "valid": valid,
        "review": review,
        "invalid": invalid,
        "duplicate_candidates": duplicate_candidates,
        "records_with_valid_coordinates": coordinate_valid,
        "records_with_missing_unit_status": missing_source_status,
        "granularity": "unit_year",
    }

    with conn.cursor() as cur:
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
                %s,
                %s,
                'THERMAL_POWER_STAGING_VALIDATION',
                %s,
                %s,
                %s,
                %s
            );
            """,
            (
                stage_pk,
                DATASET_NAME,
                status,
                total,
                invalid,
                Json(details),
            ),
        )


# ------------------------------------------------------------
# AUDIT COMPLETION
# ------------------------------------------------------------

def mark_success(
    conn,
    run_pk,
    stage_pk,
    records_in,
    records_out,
    rows,
):
    valid = sum(
        row["validation_status"] == "VALID"
        for row in rows
    )

    invalid = sum(
        row["validation_status"] == "INVALID"
        for row in rows
    )

    review = sum(
        row["validation_status"] == "REVIEW"
        for row in rows
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s,
                message = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_in,
                records_out,
                invalid,
                (
                    f"VALID={valid}; "
                    f"REVIEW={review}; "
                    f"INVALID={invalid}"
                ),
                stage_pk,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_in,
                records_out,
                invalid,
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


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------

def main():
    print("=" * 72)
    print("SIH 2026 — THERMAL POWER RAW → STAGING")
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

        raw_records = load_raw_records(conn)

        print("\n[3/6] Transforming + validating RAW records...")

        rows = []

        for raw_official_id, source_record_id, payload in raw_records:
            rows.append(
                transform_record(
                    source_record_id,
                    payload,
                    stage_pk,
                )
            )

        valid = sum(
            row["validation_status"] == "VALID"
            for row in rows
        )

        review = sum(
            row["validation_status"] == "REVIEW"
            for row in rows
        )

        invalid = sum(
            row["validation_status"] == "INVALID"
            for row in rows
        )

        coordinates = sum(
            row["_coordinate_valid"]
            for row in rows
        )

        missing_status = sum(
            row["_source_unit_status"] is None
            for row in rows
        )

        print(f"Records transformed          : {len(rows)}")
        print(f"VALID                         : {valid}")
        print(f"REVIEW                        : {review}")
        print(f"INVALID                       : {invalid}")
        print(f"Valid coordinates             : {coordinates}")
        print(f"Missing unit status           : {missing_status}")
        print("Duplicate candidates          : 0")

        write_staging(conn, rows)

        print("\n[5/6] Writing data-quality result...")
        write_quality_result(conn, stage_pk, rows)
        conn.commit()

        mark_success(
            conn,
            run_pk,
            stage_pk,
            len(raw_records),
            len(rows),
            rows,
        )

        print("\n[6/6] RAW → STAGING completed successfully.")

        print("\nSTAGING SUMMARY")
        print("-" * 50)
        print(f"RAW rows read        : {len(raw_records)}")
        print(f"Staging rows written : {len(rows)}")
        print(f"VALID                : {valid}")
        print(f"REVIEW               : {review}")
        print(f"INVALID              : {invalid}")
        print(f"Valid coordinates    : {coordinates}")
        print(f"Missing unit status  : {missing_status}")
        print(f"Pipeline run         : {run_pk}")
        print(f"Pipeline stage       : {stage_pk}")

        print("\n" + "=" * 72)
        print("THERMAL POWER RAW → STAGING SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nTHERMAL POWER RAW → STAGING FAILED")
        print(exc)

        try:
            mark_failure(conn, run_pk, stage_pk, exc)
        except Exception:
            conn.rollback()

        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
