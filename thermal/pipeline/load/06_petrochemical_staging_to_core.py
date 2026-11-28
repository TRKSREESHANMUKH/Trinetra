from __future__ import annotations

import os
import re
import sys
import unicodedata
import uuid
from datetime import datetime

import psycopg2
from psycopg2 import extras


# ============================================================
# 06_petrochemical_staging_to_core.py
# SIH 2026 — Industrial Fire & Persistent Thermal Source
# Intelligence Platform
#
# PURPOSE
#   Promote VALID petrochemical staging records into the
#   canonical CORE industrial master.
#
# ETL PATH
#   staging.industrial_records
#          -> core.companies
#          -> core.facilities
#          -> core.facility_category_map
#          -> core.facility_identifiers
#          -> core.facility_sources
#          -> core.facility_coordinates
#          -> core.petrochemical_details
#
# IMPORTANT
#   - REVIEW and INVALID staging records are NOT promoted.
#   - No polygon is created from polygon metadata alone.
#   - No facility unit is created because this source is a
#     physical-site/complex master, not a unit-level dataset.
#   - Only the validated 16 records should enter CORE from
#     the current 21-row staging dataset.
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
PIPELINE_NAME = "PETROCHEMICAL_STAGING_TO_CORE"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "PETROCHEMICAL_STAGING_TO_CORE"
CATEGORY_CODE = "PETROCHEMICAL"
FACILITY_LEVEL = "COMPLEX"


# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------


def clean_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def normalize_name(value):
    text = clean_text(value)
    if not text:
        return None

    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def normalize_code(value):
    text = clean_text(value)
    if not text:
        return None
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text)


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


def map_coordinate_verification(value):
    text = clean_text(value)
    if not text:
        return "UNVERIFIED"

    upper = text.upper()
    if upper in {"VERIFIED", "CONFIRMED", "HIGH"} or "VERIFIED" in upper:
        return "VERIFIED"
    if any(token in upper for token in ("REVIEW", "PENDING", "MEDIUM")):
        return "REVIEW"
    return "UNVERIFIED"


def parse_product_categories(value):
    text = clean_text(value)
    if not text:
        return []

    parts = [part.strip() for part in text.split(";")]
    return [part for part in parts if part]


def connect_db():
    print("\n[1/7] Connecting to PostgreSQL...")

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
            VALUES (%s, %s, %s, CURRENT_TIMESTAMP, 'RUNNING', %s)
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                extras.Json({
                    "source_name": SOURCE_NAME,
                    "dataset_name": DATASET_NAME,
                    "category_code": CATEGORY_CODE,
                    "target_schemas": [
                        "core.companies",
                        "core.facilities",
                        "core.facility_category_map",
                        "core.facility_identifiers",
                        "core.facility_sources",
                        "core.facility_coordinates",
                        "core.petrochemical_details",
                    ],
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
            VALUES (%s, %s, 1, 'RUNNING')
            RETURNING pipeline_stage_id;
            """,
            (run_pk, STAGE_NAME),
        )
        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


def finish_run(conn, run_pk, stage_pk, records_in, promoted, rejected, message):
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
            (records_in, promoted, rejected, message, stage_pk),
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
            (records_in, promoted, rejected, run_pk),
        )

    conn.commit()


def fail_run(conn, run_pk, stage_pk, message):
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
# LOAD STAGING
# ------------------------------------------------------------


def load_staging_records(conn):
    print("\n[2/7] Loading petrochemical STAGING records...")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                s.staging_industrial_id,
                s.source_record_id,
                s.company_raw,
                s.site_name_raw,
                s.state_raw,
                s.district_raw,
                s.latitude_raw,
                s.longitude_raw,
                s.operational_status_raw,
                s.validation_status,
                s.duplicate_candidate,
                s.rejection_reason,
                r.raw_official_id,
                r.payload
            FROM staging.industrial_records AS s
            JOIN raw.official_records AS r
              ON r.source_name = s.source_name
             AND r.dataset_name = %s
             AND r.source_record_id = s.source_record_id
            WHERE s.source_name = %s
            ORDER BY s.staging_industrial_id;
            """,
            (DATASET_NAME, SOURCE_NAME),
        )
        rows = cur.fetchall()

    if not rows:
        raise RuntimeError(
            "No petrochemical staging records found for the expected "
            f"source/dataset: {SOURCE_NAME} / {DATASET_NAME}."
        )

    print(f"Staging records found: {len(rows)}")
    return rows


# ------------------------------------------------------------
# CORE LOOKUPS / UPSERTS
# ------------------------------------------------------------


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
            f"Required core facility category does not exist: {CATEGORY_CODE}"
        )
    return row[0]


def get_or_create_company(conn, canonical_name, normalized_name):
    if not normalized_name:
        raise RuntimeError("VALID record has no normalized company name.")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT company_id
            FROM core.companies
            WHERE normalized_name = %s
            LIMIT 1;
            """,
            (normalized_name,),
        )
        row = cur.fetchone()
        if row:
            return row[0], False

        cur.execute(
            """
            INSERT INTO core.companies (
                canonical_name,
                normalized_name,
                country
            )
            VALUES (%s, %s, 'India')
            RETURNING company_id;
            """,
            (canonical_name or normalized_name, normalized_name),
        )
        return cur.fetchone()[0], True


def get_or_create_facility(
    conn,
    company_id,
    facility_code,
    facility_name,
    normalized_name,
    state,
    district,
    operational_status,
    source_confidence,
):
    if not normalized_name:
        raise RuntimeError("VALID record has no normalized site name.")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT facility_id
            FROM core.facilities
            WHERE normalized_name = %s
              AND COALESCE(state, '') = COALESCE(%s, '')
              AND COALESCE(company_id, 0) = COALESCE(%s, 0)
            LIMIT 1;
            """,
            (normalized_name, state, company_id),
        )
        row = cur.fetchone()

        if row:
            facility_id = row[0]

            # Refresh the source-backed fields without changing the canonical
            # identity of an already-existing facility.
            cur.execute(
                """
                UPDATE core.facilities
                SET
                    facility_code = COALESCE(facility_code, %s),
                    facility_name = COALESCE(facility_name, %s),
                    district = COALESCE(district, %s),
                    operational_status = %s,
                    source_confidence = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE facility_id = %s;
                """,
                (
                    facility_code,
                    facility_name or normalized_name,
                    district,
                    operational_status,
                    source_confidence,
                    facility_id,
                ),
            )
            return facility_id, False

        cur.execute(
            """
            INSERT INTO core.facilities (
                facility_code,
                company_id,
                facility_name,
                normalized_name,
                facility_level,
                state,
                district,
                operational_status,
                source_confidence
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s
            )
            RETURNING facility_id;
            """,
            (
                facility_code,
                company_id,
                facility_name or normalized_name,
                normalized_name,
                FACILITY_LEVEL,
                state,
                district,
                operational_status,
                source_confidence,
            ),
        )
        return cur.fetchone()[0], True


def attach_category(conn, facility_id, category_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.facility_category_map (
                facility_id,
                category_id,
                is_primary,
                source_name
            )
            VALUES (%s, %s, TRUE, %s)
            ON CONFLICT (facility_id, category_id)
            DO UPDATE SET
                is_primary = TRUE,
                source_name = EXCLUDED.source_name;
            """,
            (facility_id, category_id, SOURCE_NAME),
        )


def attach_identifier(conn, facility_id, identifier_type, identifier_value, source_name, is_primary):
    identifier_value = clean_text(identifier_value)
    if not identifier_value:
        return

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.facility_identifiers (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                is_primary
            )
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (
                identifier_type,
                identifier_value,
                source_name
            )
            DO UPDATE SET
                facility_id = EXCLUDED.facility_id,
                is_primary = EXCLUDED.is_primary;
            """,
            (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                is_primary,
            ),
        )


def attach_source(
    conn,
    facility_id,
    source_name,
    dataset_name,
    source_record_id,
    source_document,
    source_url,
    raw_name,
    raw_address,
    is_primary_source,
):
    source_name = clean_text(source_name)
    if not source_name:
        return

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT facility_source_id
            FROM core.facility_sources
            WHERE facility_id = %s
              AND source_name = %s
              AND COALESCE(source_record_id, '') = COALESCE(%s, '')
            LIMIT 1;
            """,
            (facility_id, source_name, clean_text(source_record_id)),
        )
        existing = cur.fetchone()

        if existing:
            cur.execute(
                """
                UPDATE core.facility_sources
                SET
                    dataset_name = %s,
                    source_document = %s,
                    source_url = %s,
                    raw_name = %s,
                    raw_address = %s,
                    is_primary_source = %s
                WHERE facility_source_id = %s;
                """,
                (
                    dataset_name,
                    clean_text(source_document),
                    clean_text(source_url),
                    clean_text(raw_name),
                    clean_text(raw_address),
                    is_primary_source,
                    existing[0],
                ),
            )
            return

        cur.execute(
            """
            INSERT INTO core.facility_sources (
                facility_id,
                source_name,
                dataset_name,
                source_record_id,
                source_document,
                source_url,
                raw_name,
                raw_address,
                is_primary_source
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """,
            (
                facility_id,
                source_name,
                dataset_name,
                clean_text(source_record_id),
                clean_text(source_document),
                clean_text(source_url),
                clean_text(raw_name),
                clean_text(raw_address),
                is_primary_source,
            ),
        )


def attach_coordinate(conn, facility_id, payload):
    lat = to_float(payload.get("latitude"))
    lon = to_float(payload.get("longitude"))

    if lat is None or lon is None:
        return False

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RuntimeError(
            f"Invalid coordinate bounds for facility_id={facility_id}: {lat}, {lon}"
        )

    coordinate_source = (
        clean_text(payload.get("coordinate_source"))
        or "PROJECT_VERIFIED_SOURCE"
    )
    coordinate_method = (
        clean_text(payload.get("coordinate_method"))
        or "SOURCE_COORDINATE"
    )
    confidence = map_confidence(payload.get("coordinate_confidence"))
    verification_status = map_coordinate_verification(
        payload.get("coordinate_verification_status")
    )
    note = clean_text(payload.get("notes")) or clean_text(
        payload.get("coordinate_note")
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT coordinate_id
            FROM core.facility_coordinates
            WHERE facility_id = %s
              AND is_current = TRUE
            LIMIT 1;
            """,
            (facility_id,),
        )
        existing = cur.fetchone()

        if existing:
            cur.execute(
                """
                UPDATE core.facility_coordinates
                SET
                    latitude = %s,
                    longitude = %s,
                    coordinate_source = %s,
                    coordinate_method = %s,
                    confidence = %s,
                    verification_status = %s,
                    verified_at = CASE
                        WHEN %s = 'VERIFIED' THEN CURRENT_TIMESTAMP
                        ELSE NULL
                    END,
                    notes = %s
                WHERE coordinate_id = %s;
                """,
                (
                    lat,
                    lon,
                    coordinate_source,
                    coordinate_method,
                    confidence,
                    verification_status,
                    verification_status,
                    note,
                    existing[0],
                ),
            )
            return False

        cur.execute(
            """
            INSERT INTO core.facility_coordinates (
                facility_id,
                latitude,
                longitude,
                coordinate_source,
                coordinate_method,
                confidence,
                verification_status,
                is_current,
                verified_at,
                notes
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, TRUE,
                CASE WHEN %s = 'VERIFIED'
                     THEN CURRENT_TIMESTAMP
                     ELSE NULL END,
                %s
            );
            """,
            (
                facility_id,
                lat,
                lon,
                coordinate_source,
                coordinate_method,
                confidence,
                verification_status,
                verification_status,
                note,
            ),
        )
        return True


def attach_petrochemical_details(conn, facility_id, payload):
    primary_category = clean_text(payload.get("facility_category"))
    product_categories = parse_product_categories(
        payload.get("facility_categories")
    )
    source_classification = clean_text(payload.get("source"))
    complex_type = clean_text(payload.get("site_scope"))

    notes_parts = [
        clean_text(payload.get("notes")),
        clean_text(payload.get("qc_reason")),
        clean_text(payload.get("coordinate_note")),
    ]
    notes = " | ".join(part for part in notes_parts if part)

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.petrochemical_details (
                facility_id,
                primary_category,
                product_categories,
                source_classification,
                complex_type,
                notes
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (facility_id)
            DO UPDATE SET
                primary_category = EXCLUDED.primary_category,
                product_categories = EXCLUDED.product_categories,
                source_classification = EXCLUDED.source_classification,
                complex_type = EXCLUDED.complex_type,
                notes = EXCLUDED.notes;
            """,
            (
                facility_id,
                primary_category,
                product_categories,
                source_classification,
                complex_type,
                notes or None,
            ),
        )


# ------------------------------------------------------------
# DATA-QUALITY RECORD
# ------------------------------------------------------------


def write_quality_result(conn, stage_pk, total, valid, review, invalid, promoted):
    status = "PASS" if invalid == 0 and promoted == valid else "WARN"
    details = {
        "total_staging_records": total,
        "valid_records": valid,
        "review_records": review,
        "invalid_records": invalid,
        "promoted_records": promoted,
        "not_promoted_review_or_invalid": total - promoted,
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
            VALUES (%s, %s, 'PETROCHEMICAL_CORE_PROMOTION', %s, %s, %s, %s);
            """,
            (
                stage_pk,
                DATASET_NAME,
                status,
                total,
                total - promoted,
                extras.Json(details),
            ),
        )


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------


def main():
    print("=" * 72)
    print("SIH 2026 — PETROCHEMICAL STAGING → CORE")
    print("=" * 72)

    conn = connect_db()
    run_pk = None
    stage_pk = None

    try:
        print("\n[2/7] Creating ETL audit records...")
        run_pk, stage_pk, run_id = create_pipeline_run(conn)
        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID             : {run_id}")

        records = load_staging_records(conn)

        print("\n[3/7] Loading PETROCHEMICAL category...")
        category_id = get_category_id(conn)
        print(f"PETROCHEMICAL category_id: {category_id}")

        valid = sum(r[9] == "VALID" for r in records)
        review = sum(r[9] == "REVIEW" for r in records)
        invalid = sum(r[9] == "INVALID" for r in records)

        print("\n[4/7] Promoting VALID records only...")
        print(f"VALID records : {valid}")
        print(f"REVIEW records: {review}")
        print(f"INVALID records: {invalid}")

        promoted = 0
        companies_created = 0
        facilities_created = 0
        coordinates_created = 0
        coordinate_updates = 0
        identifiers_attached = 0
        sources_attached = 0
        details_attached = 0

        # CORE changes are one transaction. If anything fails, none of the
        # partial CORE changes from this run remain.
        with conn:
            with conn.cursor():
                pass

            for (
                staging_id,
                source_record_id,
                company_raw,
                site_name_raw,
                state_raw,
                district_raw,
                latitude_raw,
                longitude_raw,
                operational_status_raw,
                validation_status,
                duplicate_candidate,
                rejection_reason,
                raw_official_id,
                payload,
            ) in records:

                if validation_status != "VALID":
                    continue

                if duplicate_candidate:
                    raise RuntimeError(
                        f"Unexpected duplicate_candidate=TRUE on VALID staging "
                        f"record {staging_id}. Refusing CORE promotion."
                    )

                company_normalized = normalize_name(company_raw)
                site_normalized = normalize_name(site_name_raw)

                if not company_normalized or not site_normalized:
                    raise RuntimeError(
                        f"VALID staging record {staging_id} is missing required "
                        "normalized company/site identity."
                    )

                petrochemical_id = clean_text(payload.get("petrochemical_id"))
                site_id = clean_text(payload.get("site_id"))
                osm_id = clean_text(payload.get("osm_id"))

                facility_code = None
                if site_id:
                    facility_code = f"PETCHEM-{normalize_code(site_id)}"
                elif petrochemical_id:
                    facility_code = f"PETCHEM-{normalize_code(petrochemical_id)}"

                source_confidence = map_confidence(
                    payload.get("coordinate_confidence")
                )

                company_id, company_created = get_or_create_company(
                    conn,
                    clean_text(company_raw),
                    company_normalized,
                )
                if company_created:
                    companies_created += 1

                facility_id, facility_created = get_or_create_facility(
                    conn,
                    company_id,
                    facility_code,
                    clean_text(site_name_raw),
                    site_normalized,
                    clean_text(state_raw),
                    clean_text(district_raw),
                    clean_text(operational_status_raw) or "UNKNOWN",
                    source_confidence,
                )
                if facility_created:
                    facilities_created += 1

                attach_category(conn, facility_id, category_id)

                before_identifier_count = identifiers_attached
                attach_identifier(
                    conn,
                    facility_id,
                    "PETROCHEMICAL_ID",
                    petrochemical_id,
                    SOURCE_NAME,
                    True,
                )
                attach_identifier(
                    conn,
                    facility_id,
                    "SITE_ID",
                    site_id,
                    SOURCE_NAME,
                    False,
                )
                attach_identifier(
                    conn,
                    facility_id,
                    "OSM_ID",
                    osm_id,
                    "OSM",
                    False,
                )
                # Each helper call is counted conceptually below from payload.
                for value in (petrochemical_id, site_id, osm_id):
                    if clean_text(value):
                        identifiers_attached += 1
                _ = before_identifier_count

                attach_source(
                    conn,
                    facility_id,
                    clean_text(payload.get("source_primary")),
                    DATASET_NAME,
                    source_record_id,
                    clean_text(payload.get("source")),
                    clean_text(payload.get("source_primary_url")),
                    clean_text(site_name_raw),
                    None,
                    True,
                )
                if clean_text(payload.get("source_primary")):
                    sources_attached += 1

                attach_source(
                    conn,
                    facility_id,
                    clean_text(payload.get("source_secondary")),
                    DATASET_NAME,
                    source_record_id,
                    clean_text(payload.get("source")),
                    clean_text(payload.get("source_secondary_url")),
                    clean_text(site_name_raw),
                    None,
                    False,
                )
                if clean_text(payload.get("source_secondary")):
                    sources_attached += 1

                attach_source(
                    conn,
                    facility_id,
                    SOURCE_NAME,
                    DATASET_NAME,
                    source_record_id,
                    clean_text(payload.get("source")),
                    None,
                    clean_text(site_name_raw),
                    None,
                    False,
                )
                sources_attached += 1

                if attach_coordinate(conn, facility_id, payload):
                    coordinates_created += 1
                else:
                    coordinate_updates += 1

                attach_petrochemical_details(conn, facility_id, payload)
                details_attached += 1

                promoted += 1

        print("\n[5/7] CORE promotion summary")
        print("-" * 50)
        print(f"Staging records read    : {len(records)}")
        print(f"VALID records           : {valid}")
        print(f"REVIEW records          : {review}")
        print(f"INVALID records         : {invalid}")
        print(f"Facilities promoted     : {promoted}")
        print(f"Companies created       : {companies_created}")
        print(f"Facilities created      : {facilities_created}")
        print(f"Coordinates created     : {coordinates_created}")
        print(f"Coordinates updated     : {coordinate_updates}")
        print(f"Identifiers attached    : {identifiers_attached}")
        print(f"Source links attached   : {sources_attached}")
        print(f"Petrochemical details   : {details_attached}")
        print("Polygon records created : 0 (no source WKT/polygon geometry loaded)")

        print("\n[6/7] Writing data-quality result...")
        write_quality_result(
            conn,
            stage_pk,
            len(records),
            valid,
            review,
            invalid,
            promoted,
        )
        conn.commit()

        rejected = len(records) - promoted
        finish_run(
            conn,
            run_pk,
            stage_pk,
            len(records),
            promoted,
            rejected,
            f"VALID={valid}; REVIEW={review}; INVALID={invalid}; "
            f"PROMOTED={promoted}; NOT_PROMOTED={rejected}",
        )

        print("\n[7/7] STAGING → CORE completed successfully.")
        print("\nCORE LOAD SUMMARY")
        print("-" * 50)
        print(f"Staging rows read      : {len(records)}")
        print(f"VALID                  : {valid}")
        print(f"REVIEW (not promoted)  : {review}")
        print(f"INVALID                : {invalid}")
        print(f"Facilities promoted    : {promoted}")
        print(f"Pipeline run           : {run_pk}")
        print(f"Pipeline stage         : {stage_pk}")

        print("\n" + "=" * 72)
        print("PETROCHEMICAL STAGING → CORE SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nPETROCHEMICAL STAGING → CORE FAILED")
        print(exc)
        try:
            fail_run(conn, run_pk, stage_pk, exc)
        except Exception:
            conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
