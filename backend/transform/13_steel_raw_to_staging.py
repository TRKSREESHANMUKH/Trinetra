from __future__ import annotations

import os
import re
import sys
import unicodedata
from datetime import datetime

import psycopg2


# ============================================================
# STEP 13 — STEEL RAW -> STAGING
#
# INPUT:
#   raw.official_records
#
# SOURCES:
#   GEM_GLOBAL_IRON_STEEL_TRACKER
#   STEEL_PLANTS_SUPPLEMENTARY
#
# OUTPUT:
#   staging.industrial_records
#
# PROJECT SCOPE:
#   INDIA ONLY
#
# IMPORTANT:
#   - RAW is read-only in this step
#   - STAGING is written
#   - CORE is NOT touched
#   - No entity resolution
#   - No OSM enrichment
#   - No fabricated geometry
#   - REVIEW rows are retained in STAGING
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


PIPELINE_NAME = "STEEL_RAW_TO_STAGING"
PIPELINE_VERSION = "1.0.2"


STEEL_SOURCES = {
    "GEM_GLOBAL_IRON_STEEL_TRACKER",
    "STEEL_PLANTS_SUPPLEMENTARY",
}


# ============================================================
# TEXT NORMALIZATION
# ============================================================

def clean_text(value):
    """
    Strip whitespace.

    Empty strings become None.
    """
    if value is None:
        return None

    value = str(value).strip()

    return value if value else None


def normalize_text(value):
    """
    Conservative normalization used for matching.

    Original source values are NOT modified.
    """

    value = clean_text(value)

    if value is None:
        return None

    value = unicodedata.normalize(
        "NFKD",
        value,
    )

    value = "".join(
        character
        for character in value
        if not unicodedata.combining(character)
    )

    value = value.casefold()

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        value,
    )

    value = re.sub(
        r"\s+",
        " ",
        value,
    ).strip()

    return value or None


def normalize_status(value):
    """
    Normalize common operating-status spellings while
    preserving the source concept.
    """

    value = clean_text(value)

    if value is None:
        return None

    status_map = {
        "operating": "operating",
        "operational": "operating",
        "active": "active",
        "retired": "retired",
        "construction": "construction",
        "under construction": "construction",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "mothballed": "mothballed",
        "shelved": "shelved",
    }

    return status_map.get(
        value.casefold(),
        value,
    )


def safe_float(value):
    """
    Convert a source coordinate value to float.
    Invalid/empty values become None.
    """

    value = clean_text(value)

    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ============================================================
# DATABASE CONNECTION
# ============================================================

def connect_database():
    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    connection = psycopg2.connect(
        **DB_CONFIG
    )

    # Safety check.
    if (
        connection.info.dbname
        != "industrial_thermal_intelligence"
    ):
        actual_database = connection.info.dbname

        connection.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual_database}\n"
            "Expected database: "
            "industrial_thermal_intelligence"
        )

    return connection


# ============================================================
# AUDIT RUN
# ============================================================

def create_pipeline_run(connection):

    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )

    with connection.cursor() as cursor:

        cursor.execute(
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

        pipeline_run_id = cursor.fetchone()[0]

        cursor.execute(
            """
            INSERT INTO audit.pipeline_stages (
                pipeline_run_id,
                stage_name,
                stage_order,
                status
            )
            VALUES (
                %s,
                'STEEL_RAW_TO_STAGING',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cursor.fetchone()[0]

    connection.commit()

    return (
        pipeline_run_id,
        pipeline_stage_id,
        run_id,
    )


# ============================================================
# READ RAW
# ============================================================

def fetch_raw_records(connection):

    with connection.cursor() as cursor:

        cursor.execute(
            """
            SELECT
                raw_official_id,
                source_name,
                dataset_name,
                source_record_id,
                payload
            FROM raw.official_records
            WHERE source_name IN (
                'GEM_GLOBAL_IRON_STEEL_TRACKER',
                'STEEL_PLANTS_SUPPLEMENTARY'
            )
            ORDER BY
                source_name,
                raw_official_id;
            """
        )

        return cursor.fetchall()


# ============================================================
# CHECK EXISTING STEEL STAGING
# ============================================================

def existing_steel_staging_count(connection):

    with connection.cursor() as cursor:

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN (
                'GEM_GLOBAL_IRON_STEEL_TRACKER',
                'STEEL_PLANTS_SUPPLEMENTARY'
            );
            """
        )

        return int(cursor.fetchone()[0])


# ============================================================
# INDIA-ONLY CHECK
# ============================================================

def is_india_record(source_name, payload):

    # GEM file is already the India operating source.
    if source_name == "GEM_GLOBAL_IRON_STEEL_TRACKER":
        return True

    # Supplementary source must explicitly identify India.
    if source_name == "STEEL_PLANTS_SUPPLEMENTARY":

        country = clean_text(
            payload.get("country")
        )

        return (
            country is not None
            and country.casefold() == "india"
        )

    return False


# ============================================================
# DUPLICATE CANDIDATE DETECTION
# ============================================================

def calculate_duplicate_keys(raw_records):

    name_counts = {}

    for (
        raw_official_id,
        source_name,
        dataset_name,
        source_record_id,
        payload,
    ) in raw_records:

        if not is_india_record(
            source_name,
            payload,
        ):
            continue

        normalized_name = normalize_text(
            payload.get("name")
        )

        if normalized_name is None:
            continue

        key = (
            source_name,
            normalized_name,
        )

        name_counts[key] = (
            name_counts.get(key, 0) + 1
        )

    return {
        key
        for key, count in name_counts.items()
        if count > 1
    }


# ============================================================
# TRANSFORM ONE RAW RECORD
# ============================================================

def transform_record(
    source_name,
    dataset_name,
    source_record_id,
    payload,
    pipeline_stage_id,
    duplicate_keys,
):

    # --------------------------------------------------------
    # GEM PRIMARY SOURCE
    # --------------------------------------------------------

    if source_name == "GEM_GLOBAL_IRON_STEEL_TRACKER":

        company_raw = clean_text(
            payload.get("owner")
        )

        site_name_raw = clean_text(
            payload.get("name")
        )

        category_raw = clean_text(
            payload.get("category")
        )

        latitude_raw = safe_float(
            payload.get("latitude")
        )

        longitude_raw = safe_float(
            payload.get("longitude")
        )

        operational_status_raw = normalize_status(
            payload.get("status")
        )

        # GEM source does not provide dedicated address fields.
        corporate_address_raw = None
        factory_address_raw = None

        state_raw = None
        district_raw = None
        city_raw = None
        locality_raw = None
        pincode_raw = None

    # --------------------------------------------------------
    # SUPPLEMENTARY SOURCE
    # --------------------------------------------------------

    elif source_name == "STEEL_PLANTS_SUPPLEMENTARY":

        company_raw = None

        site_name_raw = clean_text(
            payload.get("name")
        )

        # Project-level normalized category.
        category_raw = "steel"

        latitude_raw = safe_float(
            payload.get("lat")
        )

        longitude_raw = safe_float(
            payload.get("lon")
        )

        operational_status_raw = normalize_status(
            payload.get("status")
        )

        corporate_address_raw = None

        # The source only provides "region".
        # Do not pretend it is definitely a state/city/address.
        factory_address_raw = clean_text(
            payload.get("region")
        )

        state_raw = None
        district_raw = None
        city_raw = None
        locality_raw = None
        pincode_raw = None

    else:

        raise ValueError(
            f"Unsupported Steel source: {source_name}"
        )

    # --------------------------------------------------------
    # NORMALIZED VALUES
    # --------------------------------------------------------

    company_normalized = normalize_text(
        company_raw
    )

    site_normalized = normalize_text(
        site_name_raw
    )

    unit_normalized = None

    state_normalized = normalize_text(
        state_raw
    )

    district_normalized = normalize_text(
        district_raw
    )

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    validation_status = "VALID"
    rejection_reason = None

    coordinates_valid = (
        latitude_raw is not None
        and longitude_raw is not None
        and -90 <= latitude_raw <= 90
        and -180 <= longitude_raw <= 180
    )

    if not coordinates_valid:

        validation_status = "INVALID"

        rejection_reason = (
            "INVALID_OR_MISSING_COORDINATES"
        )

    elif site_normalized is None:

        validation_status = "REVIEW"

        rejection_reason = (
            "MISSING_FACILITY_NAME"
        )

    else:

        duplicate_key = (
            source_name,
            site_normalized,
        )

        if duplicate_key in duplicate_keys:

            validation_status = "REVIEW"

            rejection_reason = (
                "DUPLICATE_NAME_CANDIDATE_WITHIN_SOURCE"
            )

    duplicate_candidate = (
        site_normalized is not None
        and (
            source_name,
            site_normalized,
        ) in duplicate_keys
    )

    # --------------------------------------------------------
    # RETURN COMMON STAGING CONTRACT
    # --------------------------------------------------------

    return {
        "source_name": source_name,
        "source_record_id": source_record_id,

        "company_raw": company_raw,
        "site_name_raw": site_name_raw,
        "unit_name_raw": None,

        "corporate_address_raw": (
            corporate_address_raw
        ),

        "factory_address_raw": (
            factory_address_raw
        ),

        "state_raw": state_raw,
        "district_raw": district_raw,
        "city_raw": city_raw,
        "locality_raw": locality_raw,
        "pincode_raw": pincode_raw,

        "category_raw": category_raw,

        "latitude_raw": latitude_raw,
        "longitude_raw": longitude_raw,

        # DO NOT invent geometry.
        "geometry_raw": None,

        "company_normalized": (
            company_normalized
        ),

        "site_normalized": (
            site_normalized
        ),

        "unit_normalized": (
            unit_normalized
        ),

        "state_normalized": (
            state_normalized
        ),

        "district_normalized": (
            district_normalized
        ),

        "operational_status_raw": (
            operational_status_raw
        ),

        "validation_status": (
            validation_status
        ),

        "duplicate_candidate": (
            duplicate_candidate
        ),

        "rejection_reason": (
            rejection_reason
        ),

        "pipeline_stage_id": (
            pipeline_stage_id
        ),
    }


# ============================================================
# INSERT INTO STAGING
# ============================================================

def insert_staging_records(
    connection,
    transformed_records,
):

    if not transformed_records:
        return 0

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
            pipeline_stage_id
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
            %s
        );
    """

    rows = []

    for record in transformed_records:

        rows.append(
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
                record["pipeline_stage_id"],
            )
        )

    with connection.cursor() as cursor:

        cursor.executemany(
            insert_sql,
            rows,
        )

    connection.commit()

    return len(rows)


# ============================================================
# AUDIT SUCCESS
# ============================================================

def finish_success(
    connection,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
    records_rejected,
):

    with connection.cursor() as cursor:

        cursor.execute(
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

        cursor.execute(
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

    connection.commit()


# ============================================================
# AUDIT FAILURE
# ============================================================

def finish_failure(
    connection,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):

    try:

        # Clear any failed transaction first.
        connection.rollback()

        with connection.cursor() as cursor:

            cursor.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP
                WHERE pipeline_stage_id = %s;
                """,
                (pipeline_stage_id,),
            )

            cursor.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP,
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    error_message[:4000],
                    pipeline_run_id,
                ),
            )

        connection.commit()

    except Exception:

        connection.rollback()


# ============================================================
# MAIN
# ============================================================

def main():

    connection = None

    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        print("=" * 72)
        print("STEP 13 — STEEL RAW -> STAGING")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. Connect
        # ----------------------------------------------------

        print(
            "\n[1/6] Connecting to PostgreSQL..."
        )

        connection = connect_database()

        print(
            "Connected database: "
            f"{connection.info.dbname}"
        )

        # ----------------------------------------------------
        # Prevent duplicate staging load
        # ----------------------------------------------------

        current_staging_count = (
            existing_steel_staging_count(
                connection
            )
        )

        if current_staging_count > 0:

            raise RuntimeError(
                "Steel STAGING already contains "
                f"{current_staging_count} records. "
                "Stopping to prevent duplicate staging."
            )

        (
            pipeline_run_id,
            pipeline_stage_id,
            run_id,
        ) = create_pipeline_run(
            connection
        )

        print(
            f"Pipeline Run ID: {pipeline_run_id}"
        )

        print(
            f"Run ID         : {run_id}"
        )

        # ----------------------------------------------------
        # 2. Read RAW
        # ----------------------------------------------------

        print(
            "\n[2/6] Reading Steel RAW records..."
        )

        raw_records = fetch_raw_records(
            connection
        )

        print(
            f"RAW records found: {len(raw_records)}"
        )

        if not raw_records:

            raise RuntimeError(
                "No Steel RAW records found."
            )

        # ----------------------------------------------------
        # 3. India scope
        # ----------------------------------------------------

        print(
            "\n[3/6] Checking India project scope..."
        )

        india_count = 0
        outside_count = 0

        for (
            raw_official_id,
            source_name,
            dataset_name,
            source_record_id,
            payload,
        ) in raw_records:

            if source_name not in STEEL_SOURCES:
                continue

            if is_india_record(
                source_name,
                payload,
            ):
                india_count += 1
            else:
                outside_count += 1

        print(
            "India-scope RAW records     : "
            f"{india_count}"
        )

        print(
            "Outside-scope RAW records   : "
            f"{outside_count}"
        )

        if outside_count > 0:

            raise RuntimeError(
                "India-only scope violation detected. "
                "No STAGING records were written."
            )

        # ----------------------------------------------------
        # 4. Duplicate detection
        # ----------------------------------------------------

        print(
            "\n[4/6] Detecting duplicate candidates..."
        )

        duplicate_keys = (
            calculate_duplicate_keys(
                raw_records
            )
        )

        print(
            "Duplicate-name source groups: "
            f"{len(duplicate_keys)}"
        )

        # ----------------------------------------------------
        # 5. Transform + write
        # ----------------------------------------------------

        print(
            "\n[5/6] Transforming RAW -> STAGING..."
        )

        transformed_records = []

        valid_count = 0
        review_count = 0
        invalid_count = 0

        for (
            raw_official_id,
            source_name,
            dataset_name,
            source_record_id,
            payload,
        ) in raw_records:

            if source_name not in STEEL_SOURCES:
                continue

            if not is_india_record(
                source_name,
                payload,
            ):
                continue

            record = transform_record(
                source_name=source_name,
                dataset_name=dataset_name,
                source_record_id=source_record_id,
                payload=payload,
                pipeline_stage_id=pipeline_stage_id,
                duplicate_keys=duplicate_keys,
            )

            transformed_records.append(
                record
            )

            if (
                record["validation_status"]
                == "VALID"
            ):
                valid_count += 1

            elif (
                record["validation_status"]
                == "REVIEW"
            ):
                review_count += 1

            elif (
                record["validation_status"]
                == "INVALID"
            ):
                invalid_count += 1

        print(
            f"VALID   : {valid_count}"
        )

        print(
            f"REVIEW  : {review_count}"
        )

        print(
            f"INVALID : {invalid_count}"
        )

        written = insert_staging_records(
            connection,
            transformed_records,
        )

        # ----------------------------------------------------
        # Audit
        # ----------------------------------------------------

        finish_success(
            connection=connection,
            pipeline_run_id=pipeline_run_id,
            pipeline_stage_id=pipeline_stage_id,
            records_read=len(raw_records),
            records_written=written,
            records_rejected=invalid_count,
        )

        print(
            "\n[6/6] STEEL RAW -> STAGING SUCCESS"
        )

        print("-" * 72)

        print(
            "RAW records read             : "
            f"{len(raw_records)}"
        )

        print(
            "STAGING records written     : "
            f"{written}"
        )

        print(
            f"VALID                       : {valid_count}"
        )

        print(
            f"REVIEW                      : {review_count}"
        )

        print(
            f"INVALID                     : {invalid_count}"
        )

        print(
            "Duplicate-name groups       : "
            f"{len(duplicate_keys)}"
        )

        print(
            "Pipeline Run ID             : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL RAW -> STAGING FAILED"
        )

        print("-" * 72)

        print(
            f"{type(exc).__name__}: {exc}"
        )

        if (
            connection is not None
            and pipeline_run_id is not None
        ):

            finish_failure(
                connection,
                pipeline_run_id,
                pipeline_stage_id,
                str(exc),
            )

        sys.exit(1)

    finally:

        if connection is not None:
            connection.close()


if __name__ == "__main__":
    main()