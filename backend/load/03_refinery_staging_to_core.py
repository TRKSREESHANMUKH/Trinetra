from __future__ import annotations

import os
import re
import sys
import uuid
import unicodedata
from datetime import datetime

import psycopg2
from psycopg2 import extras


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "REFINERY_STAGING_TO_CORE"
PIPELINE_VERSION = "1.0.0"

SOURCE_NAME = "PROJECT_VERIFIED_REFINERY"
DATASET_NAME = "verified_refinery_coordinates_polygons"
CATEGORY_CODE = "OIL_REFINERY"


def clean_text(value):
    if value is None:
        return None
    value = str(value).strip()
    return value if value else None


def normalize_name(value):
    value = clean_text(value)
    if value is None:
        return None
    value = unicodedata.normalize("NFKC", value).upper()
    value = re.sub(r"[^A-Z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def to_float(value):
    value = clean_text(value)
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def connect_db():
    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual = conn.info.dbname
        conn.close()
        raise RuntimeError(
            f"SAFETY CHECK FAILED: connected to '{actual}', "
            "expected 'industrial_thermal_intelligence'."
        )

    print(f"Connected to database: {conn.info.dbname}")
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
            INSERT INTO audit.pipeline_runs
                (run_id, pipeline_name, pipeline_version, status)
            VALUES (%s, %s, %s, 'RUNNING')
            RETURNING pipeline_run_id;
            """,
            (run_id, PIPELINE_NAME, PIPELINE_VERSION),
        )
        run_pk = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO audit.pipeline_stages
                (pipeline_run_id, stage_name, stage_order, status)
            VALUES (%s, 'REFINERY_STAGING_TO_CORE', 3, 'RUNNING')
            RETURNING pipeline_stage_id;
            """,
            (run_pk,),
        )
        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


def finish_run(conn, run_pk, stage_pk, records_in, records_out, rejected):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (records_in, records_out, rejected, stage_pk),
        )
        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = %s
            WHERE pipeline_run_id = %s;
            """,
            (records_in, records_out, rejected, run_pk),
        )
    conn.commit()


def fail_run(conn, run_pk, stage_pk, message):
    conn.rollback()
    with conn.cursor() as cur:
        if stage_pk is not None:
            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET completed_at = CURRENT_TIMESTAMP,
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
                SET completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (str(message)[:4000], run_pk),
            )
    conn.commit()


def load_staging_records(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                s.staging_industrial_id,
                s.source_record_id,
                s.company_raw,
                s.site_name_raw,
                s.state_raw,
                s.validation_status,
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
            "No refinery staging records were found for the "
            "expected source/dataset."
        )

    return rows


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
            f"Category {CATEGORY_CODE} does not exist."
        )

    return row[0]


def get_or_create_company(conn, canonical_name, normalized_name):
    if not normalized_name:
        raise RuntimeError(
            "A valid normalized company name is required."
        )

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
            INSERT INTO core.companies
                (canonical_name, normalized_name, country)
            VALUES (%s, %s, 'India')
            RETURNING company_id;
            """,
            (canonical_name or normalized_name, normalized_name),
        )
        return cur.fetchone()[0], True


def get_or_create_facility(
    conn,
    company_id,
    facility_name,
    normalized_name,
    state,
):
    if not normalized_name:
        raise RuntimeError(
            "A valid normalized refinery name is required."
        )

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
            return row[0], False

        cur.execute(
            """
            INSERT INTO core.facilities (
                company_id,
                facility_name,
                normalized_name,
                facility_level,
                state,
                operational_status,
                source_confidence
            )
            VALUES (
                %s, %s, %s, 'PLANT', %s, 'UNKNOWN', 'HIGH'
            )
            RETURNING facility_id;
            """,
            (
                company_id,
                facility_name or normalized_name,
                normalized_name,
                state,
            ),
        )
        return cur.fetchone()[0], True


def attach_category(conn, facility_id, category_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.facility_category_map
                (facility_id, category_id, is_primary, source_name)
            VALUES (%s, %s, TRUE, %s)
            ON CONFLICT (facility_id, category_id)
            DO UPDATE SET
                is_primary = EXCLUDED.is_primary,
                source_name = EXCLUDED.source_name;
            """,
            (facility_id, category_id, SOURCE_NAME),
        )


def attach_identifier(conn, facility_id, identifier_type,
                      identifier_value, source_name):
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
            DO NOTHING;
            """,
            (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                identifier_type == "REFINERY_ID",
            ),
        )


def attach_source(conn, facility_id, source_name, source_record_id,
                  source_document, source_url, raw_name,
                  is_primary, verification_status):
    source_record_id = clean_text(source_record_id)

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM core.facility_sources
            WHERE facility_id = %s
              AND source_name = %s
              AND COALESCE(source_record_id, '') = COALESCE(%s, '')
            LIMIT 1;
            """,
            (facility_id, source_name, source_record_id),
        )
        if cur.fetchone():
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
                is_primary_source,
                verification_status
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s
            );
            """,
            (
                facility_id,
                source_name,
                DATASET_NAME,
                source_record_id,
                source_document,
                source_url,
                raw_name,
                is_primary,
                verification_status,
            ),
        )


def attach_coordinate(conn, facility_id, payload):
    lat = to_float(payload.get("latitude"))
    lon = to_float(payload.get("longitude"))

    if lat is None or lon is None:
        return False

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False

    verification = normalize_name(
        payload.get("coordinate_verification_status")
    )

    if verification in {"VERIFIED", "CONFIRMED", "HIGH"}:
        confidence = "HIGH"
        verification_status = "VERIFIED"
    elif verification in {"REVIEW", "PENDING"}:
        confidence = "MEDIUM"
        verification_status = "REVIEW"
    else:
        confidence = "LOW"
        verification_status = "UNVERIFIED"

    change_status = normalize_name(
        payload.get("coordinate_change_status")
    )
    if change_status in {"CHANGED", "UPDATED", "MODIFIED"}:
        method = "VERIFIED_COORDINATE_UPDATE"
    elif clean_text(payload.get("source_osm")) and clean_text(payload.get("source_ppac")):
        method = "PPAC_OSM_VERIFIED"
    elif clean_text(payload.get("source_osm")):
        method = "OSM_VERIFIED"
    elif clean_text(payload.get("source_ppac")):
        method = "PPAC_SOURCE"
    else:
        method = "PROJECT_VERIFIED_SOURCE"

    note = clean_text(
        payload.get("coordinate_verification_note")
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
        if cur.fetchone():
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
                     THEN CURRENT_TIMESTAMP ELSE NULL END,
                %s
            );
            """,
            (
                facility_id,
                lat,
                lon,
                SOURCE_NAME,
                method,
                confidence,
                verification_status,
                verification_status,
                note,
            ),
        )

    return True


def select_valid_geometry(conn, payload):
    candidates = [
        ("polygon_wkt", clean_text(payload.get("polygon_wkt"))),
        ("geometry_wkt", clean_text(payload.get("geometry_wkt"))),
    ]

    for field_name, wkt in candidates:
        if not wkt:
            continue

        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        ST_IsValid(g),
                        ST_IsEmpty(g),
                        GeometryType(g)
                    FROM (
                        SELECT ST_GeomFromText(%s, 4326) AS g
                    ) q;
                    """,
                    (wkt,),
                )
                is_valid, is_empty, geom_type = cur.fetchone()

            if is_valid and not is_empty:
                return {
                    "field": field_name,
                    "wkt": wkt,
                    "geometry_type": geom_type,
                }

        except psycopg2.Error:
            conn.rollback()

    return None


def attach_geometry(conn, facility_id, geometry_info, payload):
    if not geometry_info:
        return False

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT geometry_id
            FROM core.facility_geometries
            WHERE facility_id = %s
              AND is_current = TRUE
            LIMIT 1;
            """,
            (facility_id,),
        )
        if cur.fetchone():
            return False

        geom_type = geometry_info["geometry_type"].replace(
            "ST_", ""
        ).upper()

        if geom_type not in {
            "POINT",
            "POLYGON",
            "MULTIPOLYGON",
            "LINESTRING",
        }:
            geom_type = "OTHER"

        if geometry_info["field"] == "polygon_wkt":
            geometry_source = (
                clean_text(payload.get("polygon_source"))
                or "PROJECT_VERIFIED_POLYGON"
            )
        else:
            geometry_source = "PROJECT_VERIFIED_GEOMETRY"

        polygon_status = normalize_name(
            payload.get("polygon_status")
        )
        verification_status = (
            "VERIFIED"
            if polygon_status in {"VERIFIED", "CONFIRMED", "VALID", "HIGH"}
            else "UNVERIFIED"
        )

        cur.execute(
            """
            INSERT INTO core.facility_geometries (
                facility_id,
                geom,
                geometry_type,
                geometry_source,
                geometry_method,
                confidence,
                verification_status,
                source_record_id,
                is_current
            )
            VALUES (
                %s,
                ST_GeomFromText(%s, 4326),
                %s,
                %s,
                'SOURCE_WKT',
                'HIGH',
                %s,
                %s,
                TRUE
            );
            """,
            (
                facility_id,
                geometry_info["wkt"],
                geom_type,
                geometry_source,
                verification_status,
                clean_text(payload.get("refinery_id")),
            ),
        )

    return True


def attach_refinery_details(conn, facility_id, payload):
    capacity = to_float(
        payload.get("capacity_000_mt")
    )

    status = clean_text(
        payload.get("osm_status")
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.refinery_details (
                facility_id,
                capacity_000_mt,
                refinery_status,
                ppac_source_date
            )
            VALUES (%s, %s, %s, NULL)
            ON CONFLICT (facility_id)
            DO UPDATE SET
                capacity_000_mt = EXCLUDED.capacity_000_mt,
                refinery_status = EXCLUDED.refinery_status,
                ppac_source_date = EXCLUDED.ppac_source_date;
            """,
            (
                facility_id,
                capacity,
                status,
            ),
        )


def main():
    print("=" * 72)
    print("SIH 2026 — REFINERY STAGING → CORE")
    print("=" * 72)

    conn = connect_db()

    run_pk = None
    stage_pk = None

    try:
        print("\n[1/7] Creating audit run...")
        run_pk, stage_pk, run_id = create_pipeline_run(conn)
        print(f"Pipeline Run ID  : {run_pk}")
        print(f"Pipeline Stage ID: {stage_pk}")
        print(f"Run ID            : {run_id}")

        print("\n[2/7] Loading staging + RAW records...")
        records = load_staging_records(conn)
        print(f"Staging records found: {len(records)}")

        print("\n[3/7] Loading category...")
        category_id = get_category_id(conn)
        print(f"OIL_REFINERY category_id: {category_id}")

        valid = 0
        review = 0
        invalid = 0
        promoted = 0
        companies_created = 0
        facilities_created = 0
        coordinates_created = 0
        geometries_created = 0

        print("\n[4/7] Promoting VALID records...")

        for (
            staging_id,
            source_record_id,
            company_raw,
            site_name_raw,
            state_raw,
            validation_status,
            raw_official_id,
            payload,
        ) in records:

            if validation_status != "VALID":
                if validation_status == "REVIEW":
                    review += 1
                else:
                    invalid += 1
                continue

            valid += 1

            company_normalized = normalize_name(company_raw)
            site_normalized = normalize_name(site_name_raw)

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
                clean_text(site_name_raw),
                site_normalized,
                clean_text(state_raw),
            )

            if facility_created:
                facilities_created += 1

            attach_category(
                conn,
                facility_id,
                category_id,
            )

            attach_identifier(
                conn,
                facility_id,
                "REFINERY_ID",
                payload.get("refinery_id"),
                SOURCE_NAME,
            )

            attach_identifier(
                conn,
                facility_id,
                "OSM_ID",
                payload.get("osm_id"),
                "OSM",
            )

            attach_source(
                conn,
                facility_id,
                SOURCE_NAME,
                source_record_id,
                payload.get("polygon_download_url"),
                payload.get("polygon_download_url"),
                payload.get("refinery_name"),
                True,
                "VERIFIED",
            )

            if clean_text(payload.get("source_ppac")):
                attach_source(
                    conn,
                    facility_id,
                    "PPAC",
                    source_record_id,
                    None,
                    payload.get("source_ppac"),
                    payload.get("refinery_name"),
                    True,
                    "VERIFIED",
                )

            if (
                clean_text(payload.get("source_osm"))
                or clean_text(payload.get("osm_id"))
            ):
                attach_source(
                    conn,
                    facility_id,
                    "OSM",
                    payload.get("osm_id"),
                    None,
                    payload.get("source_osm"),
                    payload.get("osm_name"),
                    False,
                    "VERIFIED",
                )

            if attach_coordinate(
                conn,
                facility_id,
                payload,
            ):
                coordinates_created += 1

            geometry_info = select_valid_geometry(
                conn,
                payload,
            )

            if attach_geometry(
                conn,
                facility_id,
                geometry_info,
                payload,
            ):
                geometries_created += 1

            attach_refinery_details(
                conn,
                facility_id,
                payload,
            )

            promoted += 1

        print("\n[5/7] CORE promotion summary")
        print("-" * 50)
        print(f"Valid staging records : {valid}")
        print(f"Review records        : {review}")
        print(f"Invalid records       : {invalid}")
        print(f"Companies created     : {companies_created}")
        print(f"Facilities created    : {facilities_created}")
        print(f"Coordinates created   : {coordinates_created}")
        print(f"Geometries created    : {geometries_created}")
        print(f"Records promoted      : {promoted}")

        print("\n[6/7] Writing data-quality result...")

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
                    'STAGING_VALID_FOR_CORE_PROMOTION',
                    CASE
                        WHEN %s = %s THEN 'PASS'
                        ELSE 'WARN'
                    END,
                    %s,
                    %s,
                    %s
                );
                """,
                (
                    stage_pk,
                    DATASET_NAME,
                    valid,
                    len(records),
                    len(records),
                    len(records) - valid,
                    extras.Json({
                        "valid": valid,
                        "review": review,
                        "invalid": invalid,
                        "promoted": promoted,
                    }),
                ),
            )

        finish_run(
            conn,
            run_pk,
            stage_pk,
            len(records),
            promoted,
            len(records) - promoted,
        )

        print("\n[7/7] CORE load completed successfully.")
        print("=" * 72)
        print("REFINERY STAGING → CORE SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nREFINERY CORE LOAD FAILED")
        print(exc)

        try:
            fail_run(
                conn,
                run_pk,
                stage_pk,
                str(exc),
            )
        except Exception:
            conn.rollback()

        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
