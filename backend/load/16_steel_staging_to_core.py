from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime

import psycopg2


# ============================================================
# STEP 16 — STEEL STAGING -> CORE
#
# PRIMARY CANONICAL SOURCE:
#   GEM_GLOBAL_IRON_STEEL_TRACKER
#   77 India Steel records
#
# SUPPLEMENTARY SOURCE:
#   STEEL_PLANTS_SUPPLEMENTARY
#   Only AUTO_ACCEPT matches are used for enrichment.
#
# IMPORTANT:
#   - CORE receives canonical facilities from GEM.
#   - REVIEW/REJECT supplementary records are NOT promoted.
#   - The unresolved SPI-15 record is NOT promoted.
#   - No polygon is fabricated.
#   - Coordinates are inserted into core.facility_coordinates;
#     its generated geography column is NOT inserted directly.
#   - Existing non-Steel CORE data is not modified except when an
#     exact Steel facility match is safely reused.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "STEEL_STAGING_TO_CORE"
PIPELINE_VERSION = "1.0.0"

GEM_SOURCE = "GEM_GLOBAL_IRON_STEEL_TRACKER"
SUPP_SOURCE = "STEEL_PLANTS_SUPPLEMENTARY"

EXPECTED_GEM_VALID = 77
STEEL_CATEGORY_CODE = "STEEL"

# Same-source exact-name match plus close coordinate proximity can
# safely indicate that a facility already exists in CORE.
EXISTING_FACILITY_MATCH_MAX_DISTANCE_M = 2000.0


# ============================================================
# DATABASE CONNECTION
# ============================================================

def connect_database():
    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual_db = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual_db}\n"
            "Expected database: industrial_thermal_intelligence"
        )

    return conn


# ============================================================
# AUDIT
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
                'STEEL_STAGING_TO_CORE',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


# ============================================================
# HELPERS
# ============================================================

def normalize_text(value):
    if value is None:
        return None

    value = str(value).strip().casefold()

    if not value:
        return None

    result = []

    previous_space = False

    for char in value:
        if char.isalnum():
            result.append(char)
            previous_space = False
        else:
            if not previous_space:
                result.append(" ")
                previous_space = True

    normalized = "".join(result).strip()

    return normalized or None


def safe_float(value):
    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_decimal(value):
    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def facility_code(source_record_id):
    digest = hashlib.sha1(
        source_record_id.encode("utf-8")
    ).hexdigest()[:12]

    return f"STL-{digest.upper()}"


def haversine_meters(
    latitude_1,
    longitude_1,
    latitude_2,
    longitude_2,
):
    import math

    if None in (
        latitude_1,
        longitude_1,
        latitude_2,
        longitude_2,
    ):
        return None

    radius_m = 6371008.8

    phi1 = math.radians(latitude_1)
    phi2 = math.radians(latitude_2)

    delta_phi = math.radians(
        latitude_2 - latitude_1
    )

    delta_lambda = math.radians(
        longitude_2 - longitude_1
    )

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1)
        * math.cos(phi2)
        * math.sin(delta_lambda / 2) ** 2
    )

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a),
    )

    return radius_m * c


# ============================================================
# READ STAGING
# ============================================================

def fetch_gem_records(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                staging_industrial_id,
                source_record_id,
                company_raw,
                site_name_raw,
                state_raw,
                district_raw,
                city_raw,
                locality_raw,
                pincode_raw,
                latitude_raw,
                longitude_raw,
                operational_status_raw,
                category_raw,
                validation_status
            FROM staging.industrial_records
            WHERE source_name = %s
            ORDER BY staging_industrial_id;
            """,
            (GEM_SOURCE,),
        )

        return cur.fetchall()


def fetch_supplementary_auto_accepts(conn, entity_pipeline_stage_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                em.source_a_record_id,
                em.source_b_record_id
            FROM staging.entity_matches em
            WHERE em.source_a = %s
              AND em.source_b = %s
              AND em.decision = 'AUTO_ACCEPT'
              AND em.review_status = 'CONFIRMED'
              AND em.pipeline_stage_id = %s
            ORDER BY em.entity_match_id;
            """,
            (
                SUPP_SOURCE,
                GEM_SOURCE,
                entity_pipeline_stage_id,
            ),
        )

        return cur.fetchall()


def fetch_supplementary_by_ids(conn, source_record_ids):
    if not source_record_ids:
        return {}

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                source_record_id,
                site_name_raw,
                latitude_raw,
                longitude_raw,
                factory_address_raw,
                category_raw,
                operational_status_raw
            FROM staging.industrial_records
            WHERE source_name = %s
              AND source_record_id = ANY(%s);
            """,
            (
                SUPP_SOURCE,
                list(source_record_ids),
            ),
        )

        rows = cur.fetchall()

    return {
        row[0]: row
        for row in rows
    }


def get_latest_entity_resolution_stage(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT pipeline_stage_id
            FROM audit.pipeline_stages
            WHERE stage_name = 'STEEL_ENTITY_RESOLUTION'
              AND status = 'SUCCESS'
            ORDER BY pipeline_stage_id DESC
            LIMIT 1;
            """
        )

        row = cur.fetchone()

        if row is None:
            raise RuntimeError(
                "No successful Steel entity-resolution stage found."
            )

        return row[0]


# ============================================================
# CORE LOOKUPS
# ============================================================

def get_steel_category_id(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT category_id
            FROM core.facility_categories
            WHERE category_code = %s
            LIMIT 1;
            """,
            (STEEL_CATEGORY_CODE,),
        )

        row = cur.fetchone()

    if row is None:
        raise RuntimeError(
            "STEEL category not found in core.facility_categories."
        )

    return row[0]


def get_company_id(conn, company_name):
    if not company_name:
        return None

    normalized = normalize_text(company_name)

    if not normalized:
        return None

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT company_id
            FROM core.companies
            WHERE normalized_name = %s
            LIMIT 1;
            """,
            (normalized,),
        )

        existing = cur.fetchone()

        if existing:
            return existing[0]

        cur.execute(
            """
            INSERT INTO core.companies (
                canonical_name,
                normalized_name
            )
            VALUES (
                %s,
                %s
            )
            RETURNING company_id;
            """,
            (
                company_name.strip(),
                normalized,
            ),
        )

        return cur.fetchone()[0]


def find_existing_facility(
    conn,
    normalized_name,
    latitude,
    longitude,
):
    """
    Reuse an existing CORE facility only when both:
      - normalized name matches exactly
      - current coordinate is within 2 km

    This prevents accidental merging with a similarly named facility
    in another location/category.
    """

    if not normalized_name:
        return None

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                f.facility_id,
                c.latitude,
                c.longitude
            FROM core.facilities f
            LEFT JOIN core.facility_coordinates c
                ON c.facility_id = f.facility_id
               AND c.is_current = TRUE
            WHERE f.normalized_name = %s
            ORDER BY f.facility_id;
            """,
            (normalized_name,),
        )

        candidates = cur.fetchall()

    best_facility = None
    best_distance = None

    for facility_id, existing_lat, existing_lon in candidates:

        distance = haversine_meters(
            latitude,
            longitude,
            existing_lat,
            existing_lon,
        )

        if distance is None:
            continue

        if distance <= EXISTING_FACILITY_MATCH_MAX_DISTANCE_M:

            if (
                best_distance is None
                or distance < best_distance
            ):
                best_facility = facility_id
                best_distance = distance

    return best_facility


# ============================================================
# CORE INSERT HELPERS
# ============================================================

def ensure_category_map(
    conn,
    facility_id,
    category_id,
    source_name,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT 1
            FROM core.facility_category_map
            WHERE facility_id = %s
              AND category_id = %s;
            """,
            (
                facility_id,
                category_id,
            ),
        )

        if cur.fetchone():
            return

        cur.execute(
            """
            INSERT INTO core.facility_category_map (
                facility_id,
                category_id,
                is_primary,
                source_name
            )
            VALUES (
                %s,
                %s,
                TRUE,
                %s
            );
            """,
            (
                facility_id,
                category_id,
                source_name,
            ),
        )


def ensure_identifier(
    conn,
    facility_id,
    identifier_type,
    identifier_value,
    source_name,
    is_primary,
):
    if not identifier_value:
        return

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT 1
            FROM core.facility_identifiers
            WHERE identifier_type = %s
              AND identifier_value = %s
              AND source_name = %s
            LIMIT 1;
            """,
            (
                identifier_type,
                identifier_value,
                source_name,
            ),
        )

        if cur.fetchone():
            return

        cur.execute(
            """
            INSERT INTO core.facility_identifiers (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                is_primary
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s
            );
            """,
            (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                is_primary,
            ),
        )


def ensure_facility_source(
    conn,
    facility_id,
    source_name,
    dataset_name,
    source_record_id,
    raw_name,
    raw_address,
    is_primary_source,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT 1
            FROM core.facility_sources
            WHERE facility_id = %s
              AND source_name = %s
              AND source_record_id = %s
            LIMIT 1;
            """,
            (
                facility_id,
                source_name,
                source_record_id,
            ),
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
                source_page,
                source_version,
                source_date,
                raw_name,
                raw_address,
                is_primary_source,
                verification_status
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                NULL,
                NULL,
                NULL,
                NULL,
                NULL,
                %s,
                %s,
                %s,
                'UNVERIFIED'
            );
            """,
            (
                facility_id,
                source_name,
                dataset_name,
                source_record_id,
                raw_name,
                raw_address,
                is_primary_source,
            ),
        )


def ensure_coordinate(
    conn,
    facility_id,
    latitude,
    longitude,
    coordinate_source,
    confidence,
    notes,
):
    if latitude is None or longitude is None:
        return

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
            return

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
                %s,
                %s,
                %s,
                %s,
                'SOURCE_PROVIDED',
                %s,
                'UNVERIFIED',
                TRUE,
                NULL,
                %s
            );
            """,
            (
                facility_id,
                latitude,
                longitude,
                coordinate_source,
                confidence,
                notes,
            ),
        )


def ensure_steel_details(
    conn,
    facility_id,
    process_type,
    capacity_tonnes,
    source_tracker,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                facility_id,
                process_type,
                capacity_tonnes,
                source_tracker
            FROM core.steel_plant_details
            WHERE facility_id = %s
            LIMIT 1;
            """,
            (facility_id,),
        )

        existing = cur.fetchone()

        if existing:

            existing_process = existing[1]
            existing_capacity = existing[2]
            existing_source = existing[3]

            new_process = (
                process_type
                if process_type
                else existing_process
            )

            new_capacity = (
                capacity_tonnes
                if capacity_tonnes is not None
                else existing_capacity
            )

            source_value = (
                source_tracker
                if source_tracker
                else existing_source
            )

            if (
                new_process != existing_process
                or new_capacity != existing_capacity
                or source_value != existing_source
            ):

                cur.execute(
                    """
                    UPDATE core.steel_plant_details
                    SET
                        process_type = %s,
                        capacity_tonnes = %s,
                        source_tracker = %s
                    WHERE facility_id = %s;
                    """,
                    (
                        new_process,
                        new_capacity,
                        source_value,
                        facility_id,
                    ),
                )

            return

        cur.execute(
            """
            INSERT INTO core.steel_plant_details (
                facility_id,
                process_type,
                capacity_tonnes,
                source_tracker
            )
            VALUES (
                %s,
                %s,
                %s,
                %s
            );
            """,
            (
                facility_id,
                process_type,
                capacity_tonnes,
                source_tracker,
            ),
        )


# ============================================================
# MAIN
# ============================================================

def main():

    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        print("=" * 72)
        print("STEP 16 — STEEL STAGING -> CORE")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. CONNECT / AUDIT
        # ----------------------------------------------------

        print(
            "\n[1/8] Connecting to PostgreSQL..."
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
        ) = create_pipeline_run(conn)

        print(
            f"Pipeline Run ID: {pipeline_run_id}"
        )

        print(
            f"Run ID         : {run_id}"
        )

        # ----------------------------------------------------
        # 2. READ GEM STAGING
        # ----------------------------------------------------

        print(
            "\n[2/8] Reading primary GEM Steel staging..."
        )

        gem_records = fetch_gem_records(conn)

        print(
            f"GEM staging records: {len(gem_records)}"
        )

        if len(gem_records) != EXPECTED_GEM_VALID:

            raise RuntimeError(
                "Expected 77 GEM Steel records, "
                f"found {len(gem_records)}."
            )

        invalid_gem = [
            row
            for row in gem_records
            if row[13] != "VALID"
        ]

        if invalid_gem:

            raise RuntimeError(
                "Non-VALID GEM Steel records found in "
                "the canonical load population."
            )

        # ----------------------------------------------------
        # 3. ENTITY RESOLUTION
        # ----------------------------------------------------

        print(
            "\n[3/8] Reading confirmed supplementary matches..."
        )

        entity_stage_id = (
            get_latest_entity_resolution_stage(
                conn
            )
        )

        accepted_pairs = (
            fetch_supplementary_auto_accepts(
                conn,
                entity_stage_id,
            )
        )

        print(
            "AUTO_ACCEPT supplementary matches: "
            f"{len(accepted_pairs)}"
        )

        accepted_supp_ids = {
            pair[0]
            for pair in accepted_pairs
        }

        accepted_gem_ids = {
            pair[1]
            for pair in accepted_pairs
        }

        supplementary_by_id = (
            fetch_supplementary_by_ids(
                conn,
                accepted_supp_ids,
            )
        )

        # ----------------------------------------------------
        # 4. CATEGORY
        # ----------------------------------------------------

        print(
            "\n[4/8] Resolving Steel category..."
        )

        steel_category_id = (
            get_steel_category_id(conn)
        )

        print(
            f"STEEL category_id: "
            f"{steel_category_id}"
        )

        # ----------------------------------------------------
        # 5. CREATE/REUSE CANONICAL FACILITIES
        # ----------------------------------------------------

        print(
            "\n[5/8] Creating/reusing canonical Steel facilities..."
        )

        created_facilities = 0
        reused_facilities = 0
        companies_created_or_reused = 0
        coordinates_created = 0

        facility_by_gem_source_id = {}

        for row in gem_records:

            (
                staging_id,
                gem_source_record_id,
                company_raw,
                site_name_raw,
                state_raw,
                district_raw,
                city_raw,
                locality_raw,
                pincode_raw,
                latitude_raw,
                longitude_raw,
                operational_status_raw,
                category_raw,
                validation_status,
            ) = row

            if not site_name_raw:
                raise RuntimeError(
                    f"GEM record {gem_source_record_id} "
                    "has no facility name."
                )

            latitude = safe_float(
                latitude_raw
            )

            longitude = safe_float(
                longitude_raw
            )

            if (
                latitude is None
                or longitude is None
            ):
                raise RuntimeError(
                    f"GEM record {gem_source_record_id} "
                    "has invalid coordinates."
                )

            normalized_name = normalize_text(
                site_name_raw
            )

            company_id = get_company_id(
                conn,
                company_raw,
            )

            companies_created_or_reused += 1

            facility_id = find_existing_facility(
                conn,
                normalized_name,
                latitude,
                longitude,
            )

            if facility_id is None:

                code = facility_code(
                    gem_source_record_id
                )

                with conn.cursor() as cur:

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
                            city,
                            locality,
                            pincode,
                            operational_status,
                            source_confidence
                        )
                        VALUES (
                            %s,
                            %s,
                            %s,
                            %s,
                            'PLANT',
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            'ACTIVE',
                            'MEDIUM'
                        )
                        RETURNING facility_id;
                        """,
                        (
                            code,
                            company_id,
                            site_name_raw.strip(),
                            normalized_name,
                            state_raw,
                            district_raw,
                            city_raw,
                            locality_raw,
                            pincode_raw,
                        ),
                    )

                    facility_id = cur.fetchone()[0]

                created_facilities += 1

            else:

                reused_facilities += 1

            facility_by_gem_source_id[
                gem_source_record_id
            ] = facility_id

            ensure_category_map(
                conn,
                facility_id,
                steel_category_id,
                GEM_SOURCE,
            )

            ensure_identifier(
                conn,
                facility_id,
                "SOURCE_RECORD_ID",
                gem_source_record_id,
                GEM_SOURCE,
                True,
            )

            ensure_facility_source(
                conn,
                facility_id,
                GEM_SOURCE,
                "INDIA_OPERATING_STEEL_PLANTS",
                gem_source_record_id,
                site_name_raw,
                None,
                True,
            )

            before_coordinate_count = 0

            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM core.facility_coordinates
                    WHERE facility_id = %s
                      AND is_current = TRUE;
                    """,
                    (facility_id,),
                )
                before_coordinate_count = cur.fetchone()[0]

            ensure_coordinate(
                conn,
                facility_id,
                latitude,
                longitude,
                "GEM_GLOBAL_IRON_STEEL_TRACKER",
                "MEDIUM",
                "Coordinate supplied by primary Steel source.",
            )

            if before_coordinate_count == 0:
                coordinates_created += 1

            # ------------------------------------------------
            # Steel details from GEM:
            # capacity unit/definition is not assumed here.
            # The verified supplementary source can contribute
            # capacity_tonnes for confirmed matches below.
            # ------------------------------------------------

            ensure_steel_details(
                conn,
                facility_id,
                process_type=None,
                capacity_tonnes=None,
                source_tracker=(
                    "GEM_GLOBAL_IRON_STEEL_TRACKER"
                ),
            )

        # ----------------------------------------------------
        # 6. APPLY CONFIRMED SUPPLEMENTARY ENRICHMENT
        # ----------------------------------------------------

        print(
            "\n[6/8] Applying AUTO_ACCEPT supplementary enrichment..."
        )

        supplementary_enriched = 0

        for (
            supplementary_id,
            gem_source_record_id,
        ) in accepted_pairs:

            facility_id = facility_by_gem_source_id.get(
                gem_source_record_id
            )

            supplementary = supplementary_by_id.get(
                supplementary_id
            )

            if facility_id is None:
                raise RuntimeError(
                    "AUTO_ACCEPT match refers to GEM source "
                    f"record not loaded into CORE: "
                    f"{gem_source_record_id}"
                )

            if supplementary is None:
                raise RuntimeError(
                    "AUTO_ACCEPT supplementary source record "
                    f"not found: {supplementary_id}"
                )

            (
                source_record_id,
                supplementary_name,
                supplementary_latitude,
                supplementary_longitude,
                supplementary_region,
                supplementary_category,
                supplementary_status,
            ) = supplementary

            # The supplementary table's process_type/capacity_tonnes
            # were not retained in staging.industrial_records in this
            # project schema, so do not invent them here.
            #
            # We still attach the confirmed supplementary source
            # lineage to the canonical facility.
            ensure_facility_source(
                conn,
                facility_id,
                SUPP_SOURCE,
                "STEEL_PLANTS_INDIA_SUPPLEMENTARY",
                supplementary_id,
                supplementary_name,
                supplementary_region,
                False,
            )

            ensure_identifier(
                conn,
                facility_id,
                "SOURCE_RECORD_ID",
                supplementary_id,
                SUPP_SOURCE,
                False,
            )

            supplementary_enriched += 1

        print(
            f"Supplementary lineage enriched: "
            f"{supplementary_enriched}"
        )

        # ----------------------------------------------------
        # 7. COMMIT + AUDIT
        # ----------------------------------------------------

        print(
            "\n[7/8] Finalizing Steel CORE load..."
        )

        conn.commit()

        records_read = (
            len(gem_records)
            + len(accepted_pairs)
        )

        records_written = created_facilities + reused_facilities

        message = (
            f"canonical_gem={len(gem_records)}; "
            f"created={created_facilities}; "
            f"reused={reused_facilities}; "
            f"confirmed_supplementary="
            f"{supplementary_enriched}; "
            f"reviewed_supplementary="
            f"7_or_more_possible_from_entity_resolution"
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    status = 'SUCCESS',
                    completed_at = CURRENT_TIMESTAMP,
                    records_in = %s,
                    records_out = %s,
                    records_rejected = 0
                WHERE pipeline_stage_id = %s;
                """,
                (
                    records_read,
                    records_written,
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
                    records_rejected = 0,
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    records_read,
                    records_written,
                    message,
                    pipeline_run_id,
                ),
            )

        conn.commit()

        # ----------------------------------------------------
        # 8. RESULT
        # ----------------------------------------------------

        print(
            "\n[8/8] STEEL STAGING -> CORE SUCCESS"
        )

        print("-" * 72)

        print(
            f"GEM canonical records           : "
            f"{len(gem_records)}"
        )

        print(
            f"Facilities created              : "
            f"{created_facilities}"
        )

        print(
            f"Facilities reused               : "
            f"{reused_facilities}"
        )

        print(
            f"Current coordinates created     : "
            f"{coordinates_created}"
        )

        print(
            f"Confirmed supplementary lineage : "
            f"{supplementary_enriched}"
        )

        print(
            "Supplementary REVIEW/REJECT     : "
            "not promoted"
        )

        print(
            "Polygons fabricated             : 0"
        )

        print(
            f"Pipeline Run ID                 : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL STAGING -> CORE FAILED"
        )

        print("-" * 72)

        print(
            f"{type(exc).__name__}: {exc}"
        )

        if (
            conn is not None
            and pipeline_run_id is not None
        ):

            try:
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
                            str(exc)[:4000],
                            pipeline_run_id,
                        ),
                    )

                conn.commit()

            except Exception:
                conn.rollback()

        sys.exit(1)

    finally:

        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
