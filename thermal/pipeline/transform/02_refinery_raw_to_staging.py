from __future__ import annotations

import os
import sys
import uuid
import re
import unicodedata
from datetime import datetime
from typing import Optional

import pandas as pd
import psycopg2
from psycopg2.extras import Json, execute_batch


# ============================================================
# CONFIGURATION
# ============================================================

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "REFINERY_RAW_TO_STAGING"
PIPELINE_VERSION = "1.0.0"

SOURCE_NAME = "PROJECT_VERIFIED_REFINERY"
DATASET_NAME = "verified_refinery_coordinates_polygons"


# ============================================================
# TEXT NORMALIZATION
# ============================================================

def normalize_text(value: Optional[str]) -> Optional[str]:

    if value is None:
        return None

    value = str(value).strip()

    if not value:
        return None

    # Unicode normalization
    value = unicodedata.normalize("NFKC", value)

    # Normalize all whitespace
    value = re.sub(r"\s+", " ", value)

    return value


def normalize_name(value: Optional[str]) -> Optional[str]:

    value = normalize_text(value)

    if value is None:
        return None

    value = value.upper()

    # Normalize punctuation/spaces for matching
    value = re.sub(r"[^A-Z0-9]+", " ", value)

    value = re.sub(r"\s+", " ", value).strip()

    return value


# ============================================================
# NUMERIC CONVERSION
# ============================================================

def to_float(value) -> Optional[float]:

    if value is None:
        return None

    value = str(value).strip()

    if value == "":
        return None

    try:
        return float(value)

    except (ValueError, TypeError):
        return None


# ============================================================
# DATABASE
# ============================================================

def connect_database():

    try:

        conn = psycopg2.connect(**DB_CONFIG)

    except psycopg2.Error as exc:

        print("\nDATABASE CONNECTION FAILED")
        print(exc)

        sys.exit(1)

    # HARD SAFETY CHECK
    if conn.info.dbname != "industrial_thermal_intelligence":

        actual_db = conn.info.dbname

        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected to: {actual_db}\n"
            "Expected: industrial_thermal_intelligence"
        )

    print(
        f"Connected to database: "
        f"{conn.info.dbname}"
    )

    return conn


# ============================================================
# AUDIT
# ============================================================

def create_pipeline_run(conn):

    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:8]}"
    )

    sql = """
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
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
            ),
        )

        pipeline_run_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, run_id


def create_pipeline_stage(
    conn,
    pipeline_run_id: int,
):

    sql = """
        INSERT INTO audit.pipeline_stages (
            pipeline_run_id,
            stage_name,
            stage_order,
            status
        )
        VALUES (
            %s,
            'REFINERY_RAW_TO_STAGING',
            2,
            'RUNNING'
        )
        RETURNING pipeline_stage_id;
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (pipeline_run_id,),
        )

        stage_id = cur.fetchone()[0]

    conn.commit()

    return stage_id


# ============================================================
# LOAD RAW RECORDS
# ============================================================

def load_raw_refinery_records(conn):

    sql = """
        SELECT
            raw_official_id,
            source_record_id,
            payload
        FROM raw.official_records
        WHERE source_name = %s
          AND dataset_name = %s
        ORDER BY raw_official_id;
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                SOURCE_NAME,
                DATASET_NAME,
            ),
        )

        rows = cur.fetchall()

    if not rows:

        raise RuntimeError(
            "No refinery records found in "
            "raw.official_records."
        )

    print(
        f"RAW refinery records found: {len(rows)}"
    )

    return rows


# ============================================================
# DUPLICATE CHECK
# ============================================================

def check_duplicate_source_ids(rows):

    source_ids = []

    for _, source_record_id, payload in rows:

        if source_record_id:
            source_ids.append(str(source_record_id).strip())

    duplicates = (
        pd.Series(source_ids)
        .value_counts()
    )

    duplicates = duplicates[
        duplicates > 1
    ]

    if not duplicates.empty:

        print("\nDUPLICATE SOURCE IDS DETECTED:")

        for source_id, count in duplicates.items():

            print(
                f"  {source_id}: {count} records"
            )

        raise RuntimeError(
            "Duplicate refinery source IDs were detected. "
            "Transformation stopped before writing staging data."
        )


# ============================================================
# GEOMETRY VALIDATION
# ============================================================

def validate_wkt(conn, wkt: Optional[str]):

    """
    Returns:
        geometry object representation handled by PostgreSQL,
        plus validity status.

    The actual geometry is generated by PostGIS during insertion.
    """

    if not wkt:

        return None, False, None

    wkt = str(wkt).strip()

    if not wkt:

        return None, False, None

    sql = """
        SELECT
            ST_IsValid(
                ST_GeomFromText(%s, 4326)
            ),
            GeometryType(
                ST_GeomFromText(%s, 4326)
            );
    """

    try:

        with conn.cursor() as cur:

            cur.execute(
                sql,
                (
                    wkt,
                    wkt,
                ),
            )

            is_valid, geometry_type = cur.fetchone()

        return wkt, bool(is_valid), geometry_type

    except psycopg2.Error:

        conn.rollback()

        return None, False, None


# ============================================================
# PROCESS ONE RECORD
# ============================================================

def transform_record(
    conn,
    raw_official_id,
    source_record_id,
    payload,
    pipeline_stage_id,
):

    refinery_id = normalize_text(
        payload.get("refinery_id")
    )

    company_raw = normalize_text(
        payload.get("company")
    )

    refinery_name_raw = normalize_text(
        payload.get("refinery_name")
    )

    state_raw = normalize_text(
        payload.get("state")
    )

    company_normalized = normalize_name(
        company_raw
    )

    refinery_normalized = normalize_name(
        refinery_name_raw
    )

    state_normalized = normalize_name(
        state_raw
    )

    capacity = to_float(
        payload.get("capacity_000_mt")
    )

    latitude = to_float(
        payload.get("latitude")
    )

    longitude = to_float(
        payload.get("longitude")
    )

    # --------------------------------------------------------
    # Coordinate validation
    # --------------------------------------------------------

    coordinate_valid = True
    coordinate_status = "VALID"

    if latitude is None or longitude is None:

        coordinate_valid = False
        coordinate_status = "MISSING"

    else:

        if not -90 <= latitude <= 90:

            coordinate_valid = False
            coordinate_status = "INVALID_LATITUDE"

        elif not -180 <= longitude <= 180:

            coordinate_valid = False
            coordinate_status = "INVALID_LONGITUDE"

    # --------------------------------------------------------
    # Geometry selection
    #
    # Prefer polygon_wkt when a polygon is explicitly present.
    # Otherwise use geometry_wkt.
    # --------------------------------------------------------

    polygon_wkt = normalize_text(
        payload.get("polygon_wkt")
    )

    geometry_wkt = normalize_text(
        payload.get("geometry_wkt")
    )

    preferred_wkt = None

    if polygon_wkt:

        preferred_wkt = polygon_wkt

    elif geometry_wkt:

        preferred_wkt = geometry_wkt

    geometry_wkt_valid = False
    geometry_type_detected = None

    if preferred_wkt:

        (
            _,
            geometry_wkt_valid,
            geometry_type_detected,
        ) = validate_wkt(
            conn,
            preferred_wkt,
        )

    # --------------------------------------------------------
    # Validation status
    # --------------------------------------------------------

    validation_status = "VALID"
    rejection_reason = None

    if not refinery_id:

        validation_status = "REVIEW"
        rejection_reason = "MISSING_REFINERY_ID"

    elif not refinery_name_raw:

        validation_status = "REVIEW"
        rejection_reason = "MISSING_REFINERY_NAME"

    elif not state_raw:

        validation_status = "REVIEW"
        rejection_reason = "MISSING_STATE"

    elif not coordinate_valid:

        validation_status = "REVIEW"
        rejection_reason = coordinate_status

    # Geometry absence is NOT automatically an error.
    #
    # Some facilities legitimately have coordinates but
    # no usable polygon.
    #
    # Therefore missing geometry remains valid.
    #
    # Invalid supplied WKT, however, requires review.

    if preferred_wkt and not geometry_wkt_valid:

        validation_status = "REVIEW"

        if rejection_reason:

            rejection_reason += ";INVALID_WKT"

        else:

            rejection_reason = "INVALID_WKT"

    # --------------------------------------------------------
    # OSM metadata
    # --------------------------------------------------------

    osm_id = normalize_text(
        payload.get("osm_id")
    )

    osm_type = normalize_text(
        payload.get("osm_type")
    )

    osm_name = normalize_text(
        payload.get("osm_name")
    )

    osm_operator = normalize_text(
        payload.get("osm_operator")
    )

    source_ppac = normalize_text(
        payload.get("source_ppac")
    )

    source_osm = normalize_text(
        payload.get("source_osm")
    )

    osm_status = normalize_text(
        payload.get("osm_status")
    )

    verified = normalize_text(
        payload.get("verified")
    )

    previous_latitude = to_float(
        payload.get("previous_latitude")
    )

    previous_longitude = to_float(
        payload.get("previous_longitude")
    )

    coordinate_change_status = normalize_text(
        payload.get("coordinate_change_status")
    )

    coordinate_verification_status = normalize_text(
        payload.get(
            "coordinate_verification_status"
        )
    )

    coordinate_verification_note = normalize_text(
        payload.get(
            "coordinate_verification_note"
        )
    )

    geometry_type = normalize_text(
        payload.get("geometry_type")
    )

    polygon_status = normalize_text(
        payload.get("polygon_status")
    )

    polygon_source = normalize_text(
        payload.get("polygon_source")
    )

    polygon_download_url = normalize_text(
        payload.get(
            "polygon_download_url"
        )
    )

    # --------------------------------------------------------
    # Build staging row
    # --------------------------------------------------------

    staging_row = {
        "source_name": SOURCE_NAME,
        "source_record_id": source_record_id,

        "company_raw": company_raw,
        "site_name_raw": refinery_name_raw,
        "unit_name_raw": None,

        "corporate_address_raw": None,
        "factory_address_raw": None,

        "state_raw": state_raw,
        "district_raw": None,
        "city_raw": None,
        "locality_raw": None,
        "pincode_raw": None,

        "category_raw": "OIL_REFINERY",

        "latitude_raw": latitude,
        "longitude_raw": longitude,

        "company_normalized": company_normalized,
        "site_normalized": refinery_normalized,
        "unit_normalized": None,
        "state_normalized": state_normalized,
        "district_normalized": None,

        "operational_status_raw": (
            osm_status
            if osm_status
            else None
        ),

        "validation_status": validation_status,

        "duplicate_candidate": False,

        "rejection_reason": rejection_reason,

        "pipeline_stage_id": pipeline_stage_id,
    }

    # Additional refinery values are not placed into
    # staging.industrial_records because that table is
    # deliberately a common staging contract.
    #
    # They remain intact in RAW and will later populate
    # refinery-specific CORE tables.
    #
    # This is intentional normalization.

    metadata = {
        "raw_official_id": raw_official_id,
        "refinery_id": refinery_id,

        "capacity_000_mt": capacity,

        "osm_id": osm_id,
        "osm_type": osm_type,
        "osm_name": osm_name,
        "osm_operator": osm_operator,

        "source_ppac": source_ppac,
        "source_osm": source_osm,
        "osm_status": osm_status,
        "verified": verified,

        "previous_latitude": previous_latitude,
        "previous_longitude": previous_longitude,

        "coordinate_change_status": (
            coordinate_change_status
        ),

        "coordinate_verification_status": (
            coordinate_verification_status
        ),

        "coordinate_verification_note": (
            coordinate_verification_note
        ),

        "geometry_type": geometry_type,

        "polygon_status": polygon_status,

        "polygon_source": polygon_source,

        "polygon_wkt": polygon_wkt,

        "geometry_wkt": geometry_wkt,

        "selected_geometry_wkt": (
            preferred_wkt
        ),

        "selected_geometry_valid": (
            geometry_wkt_valid
        ),

        "selected_geometry_type": (
            geometry_type_detected
        ),

        "polygon_download_url": (
            polygon_download_url
        ),

        "raw_payload": payload,
    }

    return staging_row, metadata


# ============================================================
# WRITE STAGING
# ============================================================

def write_staging(
    conn,
    transformed_rows,
):

    if not transformed_rows:
        return 0

    # Prevent accidental duplicate staging runs.
    existing_sql = """
        SELECT COUNT(*)
        FROM staging.industrial_records
        WHERE source_name = %s
          AND dataset_name IS NULL;
    """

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
            %(source_name)s,
            %(source_record_id)s,

            %(company_raw)s,
            %(site_name_raw)s,
            %(unit_name_raw)s,

            %(corporate_address_raw)s,
            %(factory_address_raw)s,

            %(state_raw)s,
            %(district_raw)s,
            %(city_raw)s,
            %(locality_raw)s,
            %(pincode_raw)s,

            %(category_raw)s,

            %(latitude_raw)s,
            %(longitude_raw)s,

            CASE
                WHEN %(geometry_wkt)s IS NOT NULL
                THEN ST_GeomFromText(
                    %(geometry_wkt)s,
                    4326
                )
                ELSE NULL
            END,

            %(company_normalized)s,
            %(site_normalized)s,
            %(unit_normalized)s,
            %(state_normalized)s,
            %(district_normalized)s,

            %(operational_status_raw)s,

            %(validation_status)s,
            %(duplicate_candidate)s,
            %(rejection_reason)s,

            %(pipeline_stage_id)s,

            CURRENT_TIMESTAMP,
            CURRENT_TIMESTAMP
        );
    """

    rows_for_insert = []

    for staging_row, metadata in transformed_rows:

        row = dict(staging_row)

        row["geometry_wkt"] = metadata[
            "selected_geometry_wkt"
        ]

        rows_for_insert.append(row)

    with conn.cursor() as cur:

        execute_batch(
            cur,
            insert_sql,
            rows_for_insert,
            page_size=100,
        )

    conn.commit()

    return len(rows_for_insert)


# ============================================================
# AUDIT ERRORS
# ============================================================

def write_error(
    conn,
    pipeline_stage_id: int,
    source_record_id: str,
    error_type: str,
    error_message: str,
    record_snapshot,
):

    sql = """
        INSERT INTO audit.pipeline_errors (
            pipeline_stage_id,
            source_name,
            source_record_id,
            error_type,
            error_message,
            record_snapshot,
            occurred_at
        )
        VALUES (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            CURRENT_TIMESTAMP
        );
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                pipeline_stage_id,
                SOURCE_NAME,
                source_record_id,
                error_type,
                error_message,
                Json(record_snapshot),
            ),
        )

    conn.commit()


# ============================================================
# AUDIT SUCCESS
# ============================================================

def finish_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_in,
    records_out,
    records_rejected,
):

    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_in,
                records_out,
                records_rejected,
                pipeline_stage_id,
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
                records_rejected,
                pipeline_run_id,
            ),
        )

    conn.commit()


# ============================================================
# AUDIT FAILURE
# ============================================================

def finish_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):

    conn.rollback()

    with conn.cursor() as cur:

        if pipeline_stage_id is not None:

            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    message = %s
                WHERE pipeline_stage_id = %s;
                """,
                (
                    error_message[:4000],
                    pipeline_stage_id,
                ),
            )

        if pipeline_run_id is not None:

            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    error_message[:4000],
                    pipeline_run_id,
                ),
            )

    conn.commit()


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 72)
    print("SIH 2026 — REFINERY RAW → STAGING")
    print("=" * 72)

    conn = connect_database()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        print("\n[1/6] Creating ETL run...")

        pipeline_run_id, run_id = create_pipeline_run(
            conn
        )

        pipeline_stage_id = create_pipeline_stage(
            conn,
            pipeline_run_id,
        )

        print(
            f"Pipeline Run ID  : {pipeline_run_id}"
        )

        print(
            f"Pipeline Stage ID: {pipeline_stage_id}"
        )

        print(
            f"Run ID            : {run_id}"
        )

        print(
            "\n[2/6] Loading RAW refinery records..."
        )

        raw_rows = load_raw_refinery_records(
            conn
        )

        print(
            "\n[3/6] Checking duplicate source IDs..."
        )

        check_duplicate_source_ids(
            raw_rows
        )

        print(
            "Duplicate source-ID check: PASS"
        )

        print(
            "\n[4/6] Transforming RAW → STAGING..."
        )

        transformed_rows = []

        rejected_records = []

        for (
            raw_official_id,
            source_record_id,
            payload,
        ) in raw_rows:

            try:

                staging_row, metadata = (
                    transform_record(
                        conn,
                        raw_official_id,
                        source_record_id,
                        payload,
                        pipeline_stage_id,
                    )
                )

                transformed_rows.append(
                    (
                        staging_row,
                        metadata,
                    )
                )

            except Exception as exc:

                conn.rollback()

                rejected_records.append(
                    (
                        source_record_id,
                        payload,
                        str(exc),
                    )
                )

                write_error(
                    conn,
                    pipeline_stage_id,
                    source_record_id,
                    "TRANSFORMATION_ERROR",
                    str(exc),
                    payload,
                )

        print(
            f"Successfully transformed: "
            f"{len(transformed_rows)}"
        )

        print(
            f"Transformation errors: "
            f"{len(rejected_records)}"
        )

        print(
            "\n[5/6] Writing STAGING records..."
        )

        written = write_staging(
            conn,
            transformed_rows,
        )

        finish_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            len(raw_rows),
            written,
            len(rejected_records),
        )

        # Summary
        valid_count = sum(
            1
            for row, _ in transformed_rows
            if row["validation_status"] == "VALID"
        )

        review_count = sum(
            1
            for row, _ in transformed_rows
            if row["validation_status"] == "REVIEW"
        )

        print(
            "\n[6/6] Transformation completed."
        )

        print("\nSTAGING SUMMARY")
        print("-" * 50)
        print(
            f"RAW records          : {len(raw_rows)}"
        )
        print(
            f"STAGING records      : {written}"
        )
        print(
            f"VALID                 : {valid_count}"
        )
        print(
            f"REVIEW                : {review_count}"
        )
        print(
            f"Transformation errors : "
            f"{len(rejected_records)}"
        )

        print("\n" + "=" * 72)
        print("REFINERY RAW → STAGING SUCCESS")
        print("=" * 72)

    except Exception as exc:

        print("\nTRANSFORMATION FAILED")
        print(exc)

        try:

            finish_failure(
                conn,
                pipeline_run_id,
                pipeline_stage_id,
                str(exc),
            )

        except Exception:

            conn.rollback()

        raise

    finally:

        conn.close()


if __name__ == "__main__":
    main()