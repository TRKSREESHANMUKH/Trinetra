from __future__ import annotations

import os
import re
import sys
import uuid
from datetime import datetime

import psycopg2
from psycopg2.extras import Json, execute_batch


# ============================================================
# 05_petrochemical_raw_to_staging.py
# SIH 2026 — Industrial Fire & Persistent Thermal Source
# Intelligence Platform
#
# PURPOSE
#   Transform PETROCHEMICAL RAW records into the common
#   staging.industrial_records table.
#
# ETL PATH
#   raw.official_records
#          -> staging.industrial_records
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
SOURCE_NAME = "PROJECT_VERIFIED_PETROCHEMICAL"
DATASET_NAME = "petrochemical_complexes_coordinate_enriched"
PIPELINE_NAME = "PETROCHEMICAL_RAW_TO_STAGING"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "PETROCHEMICAL_RAW_TO_STAGING"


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


def map_confidence(value):
    text = clean_text(value)
    if not text:
        return "LOW"

    upper = text.upper()

    if "HIGH" in upper:
        return "HIGH"
    if "MEDIUM" in upper or "MODERATE" in upper:
        return "MEDIUM"
    return "LOW"


def normalize_operational_status(value):
    text = clean_text(value)
    if not text:
        return "UNKNOWN"

    upper = text.upper()

    if "UNDER CONSTRUCTION" in upper:
        return "UNDER_CONSTRUCTION"
    if "ACTIVE" in upper or "OPERATIONAL" in upper:
        return "ACTIVE"
    if "INACTIVE" in upper or "CLOSED" in upper:
        return "INACTIVE"
    if "HISTORICAL" in upper:
        return "HISTORICAL"
    if "PLANNED" in upper:
        return "PLANNED"

    return "REQUIRES_VERIFICATION"


def has_invalid_text_status(*values):
    combined = " ".join(
        clean_text(value) or "" for value in values
    ).upper()

    return any(
        token in combined
        for token in (
            "REJECT",
            "INVALID",
        )
    )


def has_review_text_status(*values):
    combined = " ".join(
        clean_text(value) or "" for value in values
    ).upper()

    return any(
        token in combined
        for token in (
            "REVIEW",
            "PENDING",
            "UNVERIFIED",
        )
    )


# ------------------------------------------------------------
# DATABASE
# ------------------------------------------------------------


def connect_db():
    print("\n[1/6] Connecting to PostgreSQL...")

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
    print("\n[2/6] Loading petrochemical RAW records...")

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
            "No petrochemical RAW records found for "
            f"source_name={SOURCE_NAME!r} and "
            f"dataset_name={DATASET_NAME!r}."
        )

    print(f"RAW records found: {len(records)}")
    return records


# ------------------------------------------------------------
# TRANSFORMATION + VALIDATION
# ------------------------------------------------------------


def transform_record(source_record_id, payload, stage_pk):
    company = clean_text(payload.get("company"))
    site_name = clean_text(payload.get("site_name"))
    state = clean_text(payload.get("state"))
    district = clean_text(payload.get("district"))
    category = clean_text(payload.get("facility_category"))

    latitude = to_float(payload.get("latitude"))
    longitude = to_float(payload.get("longitude"))

    coord_present = latitude is not None and longitude is not None
    coord_valid = (
        coord_present
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )

    identity_missing = []
    if not company:
        identity_missing.append("company")
    if not site_name:
        identity_missing.append("site_name")
    if not state:
        identity_missing.append("state")
    if not category:
        identity_missing.append("facility_category")

    qc_status = clean_text(payload.get("qc_status"))
    verification_status = clean_text(payload.get("verification_status"))
    coordinate_status = clean_text(payload.get("coordinate_status"))
    coordinate_confidence = map_confidence(
        payload.get("coordinate_confidence")
    )

    if identity_missing:
        validation_status = "INVALID"
        rejection_reason = (
            "Missing required identity fields: "
            + ", ".join(identity_missing)
        )

    elif coord_present and not coord_valid:
        validation_status = "INVALID"
        rejection_reason = "Invalid latitude/longitude bounds."

    elif has_invalid_text_status(qc_status, verification_status):
        validation_status = "INVALID"
        rejection_reason = (
            "Source QC/verification status indicates rejection or invalid data."
        )

    elif has_review_text_status(
        qc_status,
        verification_status,
        coordinate_status,
    ) or not coord_present:
        validation_status = "REVIEW"
        if not coord_present:
            rejection_reason = "Coordinate not available in source record."
        else:
            rejection_reason = (
                "Source record requires review based on QC/verification status."
            )

    else:
        validation_status = "VALID"
        rejection_reason = None

    return {
        "source_name": SOURCE_NAME,
        "source_record_id": clean_text(source_record_id),
        "company_raw": company,
        "site_name_raw": site_name,
        "unit_name_raw": None,
        "corporate_address_raw": None,
        "factory_address_raw": None,
        "state_raw": state,
        "district_raw": district,
        "city_raw": None,
        "locality_raw": None,
        "pincode_raw": None,
        "category_raw": category,
        "latitude_raw": latitude,
        "longitude_raw": longitude,
        "geometry_raw": None,
        "company_normalized": normalize_name(company),
        "site_normalized": normalize_name(site_name),
        "unit_normalized": None,
        "state_normalized": normalize_name(state),
        "district_normalized": normalize_name(district),
        "operational_status_raw": normalize_operational_status(
            payload.get("operational_status")
        ),
        "validation_status": validation_status,
        "duplicate_candidate": False,
        "rejection_reason": rejection_reason,
        "pipeline_stage_id": stage_pk,
        "_coordinate_valid": coord_valid,
        "_coordinate_confidence": coordinate_confidence,
    }


def detect_duplicate_candidates(rows):
    seen = {}
    duplicate_keys = set()

    for row_index, row in enumerate(rows):
        key = (
            row["company_normalized"],
            row["site_normalized"],
            row["state_normalized"],
        )

        if all(key):
            if key in seen:
                duplicate_keys.add(key)
            else:
                seen[key] = row_index

    for row in rows:
        key = (
            row["company_normalized"],
            row["site_normalized"],
            row["state_normalized"],
        )
        if key in duplicate_keys:
            row["duplicate_candidate"] = True
            if row["validation_status"] == "VALID":
                row["validation_status"] = "REVIEW"
                row["rejection_reason"] = (
                    "Potential duplicate within petrochemical source dataset."
                )


# ------------------------------------------------------------
# WRITE STAGING
# ------------------------------------------------------------


def write_staging(conn, rows):
    print("\n[5/6] Writing rows into staging.industrial_records...")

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
        execute_batch(cur, sql, values, page_size=100)

    conn.commit()
    return len(values)


# ------------------------------------------------------------
# AUDIT FINISH
# ------------------------------------------------------------


def write_quality_result(conn, stage_pk, rows):
    total = len(rows)
    valid = sum(r["validation_status"] == "VALID" for r in rows)
    review = sum(r["validation_status"] == "REVIEW" for r in rows)
    invalid = sum(r["validation_status"] == "INVALID" for r in rows)
    duplicate_candidates = sum(
        r["duplicate_candidate"] for r in rows
    )
    coordinates = sum(r["_coordinate_valid"] for r in rows)

    status = "PASS" if invalid == 0 else "WARN"

    details = {
        "total": total,
        "valid": valid,
        "review": review,
        "invalid": invalid,
        "duplicate_candidates": duplicate_candidates,
        "records_with_valid_coordinates": coordinates,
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
                'PETROCHEMICAL_STAGING_VALIDATION',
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


def mark_success(conn, run_pk, stage_pk, records_in, records_out, rows):
    valid = sum(r["validation_status"] == "VALID" for r in rows)
    invalid = sum(r["validation_status"] == "INVALID" for r in rows)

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
                f"VALID={valid}; INVALID={invalid}; REVIEW="
                f"{records_out - valid - invalid}",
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
    print("SIH 2026 — PETROCHEMICAL RAW → STAGING")
    print("=" * 72)

    conn = connect_db()
    run_pk = None
    stage_pk = None

    try:
        print("\n[2/6] Creating ETL audit records...")
        run_pk, stage_pk, run_id = create_pipeline_run(conn)
        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID             : {run_id}")

        raw_records = load_raw_records(conn)

        print("\n[3/6] Transforming + validating RAW records...")
        rows = []
        for raw_official_id, source_record_id, payload in raw_records:
            if not isinstance(payload, dict):
                raise RuntimeError(
                    f"RAW record {raw_official_id} payload is not a JSON object."
                )

            rows.append(
                transform_record(
                    source_record_id,
                    payload,
                    stage_pk,
                )
            )

        detect_duplicate_candidates(rows)

        valid = sum(r["validation_status"] == "VALID" for r in rows)
        review = sum(r["validation_status"] == "REVIEW" for r in rows)
        invalid = sum(r["validation_status"] == "INVALID" for r in rows)
        duplicate_candidates = sum(
            r["duplicate_candidate"] for r in rows
        )
        coordinates = sum(r["_coordinate_valid"] for r in rows)

        print(f"Records transformed          : {len(rows)}")
        print(f"VALID                         : {valid}")
        print(f"REVIEW                        : {review}")
        print(f"INVALID                       : {invalid}")
        print(f"Valid coordinates             : {coordinates}")
        print(f"Duplicate candidates          : {duplicate_candidates}")

        print("\n[4/6] Writing staging records...")
        written = write_staging(conn, rows)
        print(f"Staging records written: {written}")

        print("\n[5/6] Writing data-quality result...")
        write_quality_result(conn, stage_pk, rows)
        conn.commit()

        mark_success(
            conn,
            run_pk,
            stage_pk,
            len(raw_records),
            written,
            rows,
        )

        print("\n[6/6] RAW → STAGING completed successfully.")
        print("\nSTAGING SUMMARY")
        print("-" * 50)
        print(f"RAW rows read        : {len(raw_records)}")
        print(f"Staging rows written  : {written}")
        print(f"VALID                 : {valid}")
        print(f"REVIEW                : {review}")
        print(f"INVALID               : {invalid}")
        print(f"Duplicate candidates  : {duplicate_candidates}")
        print(f"Pipeline run          : {run_pk}")
        print(f"Pipeline stage        : {stage_pk}")

        print("\n" + "=" * 72)
        print("PETROCHEMICAL RAW → STAGING SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nPETROCHEMICAL RAW → STAGING FAILED")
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
