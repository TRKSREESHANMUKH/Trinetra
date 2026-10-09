from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime

import psycopg2


# ============================================================
# 22_mining_staging_to_core.py
#
# PURPOSE
#   Promote the validated NGDR Mining master and its lease
#   geometries into CORE.
#
# CANONICAL FACILITIES
#   NGDR_MINING_FACILITIES = 2460
#
# LEASE GEOMETRIES
#   NGDR_MINING_LEASE_BOUNDARIES = 2495
#
# SUPPLEMENTARY GEM SOURCES
#   GEM_COAL_MINE_TRACKER       = 366
#   GEM_IRON_ORE_MINE_TRACKER   = 225
#
# IMPORTANT ARCHITECTURE
#   - NGDR is the canonical Mining facility universe.
#   - GEM records DO NOT create facilities because Step 21
#     produced 0 AUTO_ACCEPT matches.
#   - Lease relationship is deterministic:
#
#         staging source_record_id = MINE_<facility_id>
#         lease properties.mine_code = facility_id
#
#   - Multiple lease polygons for the same mine_code are kept
#     as multiple core.mining_leases rows.
#   - No geometry is fabricated.
#   - The load is transactional.
#   - Script refuses to run if this Mining source is already
#     present in CORE, preventing accidental duplicates.
#
# DEPLOYED CONSTRAINT
#   core.facilities.facility_level allows:
#       COMPLEX, SITE, PLANT, TERMINAL, MINE, UNIT, OTHER
#
#   Therefore Mining facilities use:
#       facility_level = 'MINE'
#
# TARGET TABLES
#   core.companies
#   core.facilities
#   core.facility_category_map
#   core.facility_sources
#   core.facility_identifiers
#   core.facility_coordinates
#   core.mining_facility_details
#   core.mining_leases
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "MINING_STAGING_TO_CORE"
PIPELINE_VERSION = "1.0.1"
STAGE_ORDER = 22

NGDR_SOURCE = "NGDR_MINING_FACILITIES"
LEASE_SOURCE = "NGDR_MINING_LEASE_BOUNDARIES"

NGDR_DATASET = "INDIA_MINING_FACILITIES"
LEASE_DATASET = "INDIA_MINING_LEASE_BOUNDARIES"

EXPECTED_FACILITIES = 2460
EXPECTED_LEASE_FEATURES = 2495
EXPECTED_UNIQUE_MINE_CODES = 2460

MINING_CATEGORY_CODE = "MINING"

INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ============================================================
# Helpers
# ============================================================

def clean_text(value):
    if value is None:
        return None

    value = str(value).strip()

    return value if value else None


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

    result = []
    previous_space = False

    for character in value:

        if character.isalnum():
            result.append(character)
            previous_space = False

        else:

            if not previous_space:
                result.append(" ")
                previous_space = True

    return "".join(result).strip() or None


def coordinate_in_india_screen(latitude, longitude):
    if latitude is None or longitude is None:
        return False

    return (
        INDIA_MIN_LAT <= latitude <= INDIA_MAX_LAT
        and INDIA_MIN_LON <= longitude <= INDIA_MAX_LON
    )


# ============================================================
# Database connection
# ============================================================

def connect_database():
    print("\n[1/9] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":

        actual = conn.info.dbname

        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            "Expected database: industrial_thermal_intelligence"
        )

    print(
        f"Connected database: {conn.info.dbname}"
    )

    return conn


# ============================================================
# Audit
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
                "MINING_STAGING_TO_CORE",
                STAGE_ORDER,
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
# Verify upstream state
# ============================================================

def verify_upstream_state(conn):

    print(
        "\n[2/9] Verifying Mining staging and "
        "entity-resolution state..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name = %s
              AND validation_status = 'VALID';
            """,
            (NGDR_SOURCE,),
        )

        valid_ngdr = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.industrial_records
            WHERE source_name IN (
                'GEM_COAL_MINE_TRACKER',
                'GEM_IRON_ORE_MINE_TRACKER'
            );
            """
        )

        gem_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.entity_matches
            WHERE source_a IN (
                'GEM_COAL_MINE_TRACKER',
                'GEM_IRON_ORE_MINE_TRACKER'
            )
              AND source_b = %s;
            """,
            (NGDR_SOURCE,),
        )

        match_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.entity_matches
            WHERE source_a IN (
                'GEM_COAL_MINE_TRACKER',
                'GEM_IRON_ORE_MINE_TRACKER'
            )
              AND source_b = %s
              AND decision = 'AUTO_ACCEPT';
            """,
            (NGDR_SOURCE,),
        )

        auto_accept_count = int(
            cur.fetchone()[0]
        )

    print(
        f"  Valid NGDR staging records : {valid_ngdr}"
    )

    print(
        f"  GEM supplementary records  : {gem_count}"
    )

    print(
        f"  GEM match records           : {match_count}"
    )

    print(
        f"  GEM AUTO_ACCEPT matches     : {auto_accept_count}"
    )

    if valid_ngdr != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} VALID NGDR "
            f"staging records, found {valid_ngdr}."
        )

    if match_count != 591:

        raise RuntimeError(
            f"Expected 591 GEM entity-match records, "
            f"found {match_count}."
        )

    if auto_accept_count != 0:

        raise RuntimeError(
            "Expected 0 GEM AUTO_ACCEPT matches. "
            f"Found {auto_accept_count}."
        )


# ============================================================
# Prevent accidental duplicate Mining CORE load
# ============================================================

def verify_core_is_clean(conn):

    print(
        "\n[3/9] Checking existing Mining CORE records..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_sources
            WHERE source_name = %s
              AND dataset_name = %s;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        existing_source_links = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_identifiers
            WHERE identifier_type = 'NGDR_FACILITY_ID'
              AND source_name = %s;
            """,
            (NGDR_SOURCE,),
        )

        existing_identifiers = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_facility_details
            WHERE source_dataset = %s;
            """,
            (NGDR_DATASET,),
        )

        existing_details = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        existing_leases = int(
            cur.fetchone()[0]
        )

    print(
        f"  Existing NGDR source links : {existing_source_links}"
    )

    print(
        f"  Existing NGDR identifiers  : {existing_identifiers}"
    )

    print(
        f"  Existing Mining details    : {existing_details}"
    )

    print(
        f"  Existing Mining leases     : {existing_leases}"
    )

    if any(
        value > 0
        for value in (
            existing_source_links,
            existing_identifiers,
            existing_details,
            existing_leases,
        )
    ):

        raise RuntimeError(
            "Mining CORE already contains records from this "
            "Mining load. Stopping to prevent duplicates."
        )


# ============================================================
# Fetch canonical NGDR records
# ============================================================

def fetch_ngdr_records(conn):

    print(
        "\n[4/9] Reading validated NGDR Mining "
        "staging records..."
    )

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
                category_raw,
                latitude_raw,
                longitude_raw
            FROM staging.industrial_records
            WHERE source_name = %s
              AND validation_status = 'VALID'
            ORDER BY staging_industrial_id;
            """,
            (NGDR_SOURCE,),
        )

        rows = cur.fetchall()

    if len(rows) != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} NGDR records, "
            f"found {len(rows)}."
        )

    records = []

    seen_facility_codes = set()

    for row in rows:

        (
            staging_industrial_id,
            source_record_id,
            company_raw,
            site_name_raw,
            state_raw,
            district_raw,
            city_raw,
            locality_raw,
            pincode_raw,
            category_raw,
            latitude_raw,
            longitude_raw,
        ) = row

        source_record_id = clean_text(
            source_record_id
        )

        if not source_record_id:

            raise RuntimeError(
                f"Staging record {staging_industrial_id} "
                "has no source_record_id."
            )

        if not source_record_id.startswith("MINE_"):

            raise RuntimeError(
                f"Unexpected NGDR source_record_id: "
                f"{source_record_id}"
            )

        facility_code = source_record_id[
            len("MINE_"):
        ]

        if not facility_code:

            raise RuntimeError(
                f"Empty facility ID derived from "
                f"{source_record_id}"
            )

        if facility_code in seen_facility_codes:

            raise RuntimeError(
                f"Duplicate facility ID: {facility_code}"
            )

        seen_facility_codes.add(
            facility_code
        )

        latitude = to_float(
            latitude_raw
        )

        longitude = to_float(
            longitude_raw
        )

        if latitude is None or longitude is None:

            raise RuntimeError(
                f"Missing coordinates for "
                f"facility_id={facility_code}"
            )

        if not coordinate_in_india_screen(
            latitude,
            longitude,
        ):

            raise RuntimeError(
                f"Facility {facility_code} fails "
                "the India coordinate screen."
            )

        facility_name = clean_text(
            site_name_raw
        )

        if not facility_name:

            raise RuntimeError(
                f"Missing facility name for "
                f"facility_id={facility_code}"
            )

        category_raw = (
            clean_text(category_raw)
            or "mining"
        )

        if category_raw.lower() != "mining":

            raise RuntimeError(
                f"Unexpected category for "
                f"{facility_code}: {category_raw}"
            )

        records.append(
            {
                "staging_industrial_id":
                    staging_industrial_id,

                "facility_code":
                    facility_code,

                "source_record_id":
                    source_record_id,

                "company_raw":
                    clean_text(company_raw),

                "facility_name":
                    facility_name,

                "state":
                    clean_text(state_raw),

                "district":
                    clean_text(district_raw),

                "city":
                    clean_text(city_raw),

                "locality":
                    clean_text(locality_raw),

                "pincode":
                    clean_text(pincode_raw),

                "latitude":
                    latitude,

                "longitude":
                    longitude,
            }
        )

    if len(seen_facility_codes) != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} unique facility IDs, "
            f"found {len(seen_facility_codes)}."
        )

    print(
        f"  Canonical NGDR records: {len(records)}"
    )

    return records


# ============================================================
# Fetch lease RAW records
# ============================================================

def fetch_lease_records(conn):

    print(
        "\n[5/9] Reading Mining lease RAW records..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                raw_official_id,
                source_record_id,
                payload
            FROM raw.official_records
            WHERE source_name = %s
            ORDER BY raw_official_id;
            """,
            (LEASE_SOURCE,),
        )

        rows = cur.fetchall()

    if len(rows) != EXPECTED_LEASE_FEATURES:

        raise RuntimeError(
            f"Expected {EXPECTED_LEASE_FEATURES} lease RAW "
            f"records, found {len(rows)}."
        )

    leases = []

    mine_codes = set()

    polygons_per_mine = {}

    for (
        raw_official_id,
        source_record_id,
        payload,
    ) in rows:

        if isinstance(payload, str):
            payload = json.loads(payload)

        payload = payload or {}

        feature_type = payload.get(
            "feature_type"
        )

        if feature_type != "Feature":

            raise RuntimeError(
                f"RAW lease record {raw_official_id} "
                "is not a GeoJSON Feature."
            )

        properties = payload.get(
            "properties"
        ) or {}

        geometry = payload.get(
            "geometry"
        )

        if geometry is None:

            raise RuntimeError(
                f"RAW lease record {raw_official_id} "
                "has no geometry."
            )

        geometry_type = geometry.get(
            "type"
        )

        if geometry_type not in (
            "Polygon",
            "MultiPolygon",
        ):

            raise RuntimeError(
                f"Unsupported lease geometry type "
                f"{geometry_type} for RAW record "
                f"{raw_official_id}."
            )

        coordinates = geometry.get(
            "coordinates"
        )

        if not coordinates:

            raise RuntimeError(
                f"Empty geometry coordinates for "
                f"RAW record {raw_official_id}."
            )

        mine_code = clean_text(
            properties.get("mine_code")
        )

        if not mine_code:

            raise RuntimeError(
                f"Lease RAW record {raw_official_id} "
                "has no mine_code."
            )

        mine_codes.add(
            mine_code
        )

        polygons_per_mine[mine_code] = (
            polygons_per_mine.get(
                mine_code,
                0,
            )
            + 1
        )

        leases.append(
            {
                "raw_official_id":
                    raw_official_id,

                "source_record_id":
                    source_record_id,

                "mine_code":
                    mine_code,

                "properties":
                    properties,

                "geometry":
                    geometry,
            }
        )

    if len(mine_codes) != EXPECTED_UNIQUE_MINE_CODES:

        raise RuntimeError(
            f"Expected {EXPECTED_UNIQUE_MINE_CODES} unique "
            f"lease mine_codes, found {len(mine_codes)}."
        )

    multi_polygon_count = sum(
        1
        for count in polygons_per_mine.values()
        if count > 1
    )

    maximum_polygons = max(
        polygons_per_mine.values()
    )

    print(
        f"  Lease features       : {len(leases)}"
    )

    print(
        f"  Unique mine_codes    : {len(mine_codes)}"
    )

    print(
        f"  Multi-polygon codes  : {multi_polygon_count}"
    )

    print(
        f"  Maximum polygons/mine: {maximum_polygons}"
    )

    return leases, mine_codes


# ============================================================
# Get Mining category
# ============================================================

def get_mining_category_id(conn):

    print(
        "\n[6/9] Resolving Mining category..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT category_id
            FROM core.facility_categories
            WHERE category_code = %s;
            """,
            (MINING_CATEGORY_CODE,),
        )

        row = cur.fetchone()

    if row is None:

        raise RuntimeError(
            "core.facility_categories does not contain "
            "category_code='MINING'."
        )

    category_id = row[0]

    print(
        f"  Mining category_id: {category_id}"
    )

    return category_id


# ============================================================
# Load CORE
# ============================================================

def load_core(
    conn,
    facilities,
    lease_records,
    category_id,
):

    print(
        "\n[7/9] Loading Mining records into CORE..."
    )

    facility_id_by_code = {}

    companies_created = 0
    facilities_created = 0
    coordinates_created = 0
    category_maps_created = 0
    source_links_created = 0
    identifiers_created = 0
    details_created = 0
    leases_created = 0

    with conn.cursor() as cur:

        # ----------------------------------------------------
        # Canonical Mining facilities
        # ----------------------------------------------------

        for index, record in enumerate(
            facilities,
            start=1,
        ):

            company_id = None

            company_name = record[
                "company_raw"
            ]

            if company_name:

                normalized_company = normalize_text(
                    company_name
                )

                cur.execute(
                    """
                    SELECT company_id
                    FROM core.companies
                    WHERE normalized_name = %s
                      AND country = 'India'
                    ORDER BY company_id
                    LIMIT 1;
                    """,
                    (normalized_company,),
                )

                company_row = cur.fetchone()

                if company_row:

                    company_id = company_row[0]

                else:

                    cur.execute(
                        """
                        INSERT INTO core.companies (
                            canonical_name,
                            normalized_name,
                            company_type,
                            ownership_type,
                            country,
                            created_at,
                            updated_at
                        )
                        VALUES (
                            %s,
                            %s,
                            'MINING_OWNER',
                            NULL,
                            'India',
                            CURRENT_TIMESTAMP,
                            CURRENT_TIMESTAMP
                        )
                        RETURNING company_id;
                        """,
                        (
                            company_name,
                            normalized_company,
                        ),
                    )

                    company_id = cur.fetchone()[0]

                    companies_created += 1

            normalized_facility_name = (
                normalize_text(
                    record["facility_name"]
                )
            )

            # The NGDR source does not provide an explicit
            # operational status field.
            #
            # Do not invent "OPERATING".
            operational_status = "UNKNOWN"

            # ------------------------------------------------
            # CORE FACILITY
            #
            # IMPORTANT:
            # facility_level='MINE'
            # is required by the deployed CHECK constraint.
            # ------------------------------------------------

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
                    source_confidence,
                    created_at,
                    updated_at
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    'MINE',
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    'HIGH',
                    CURRENT_TIMESTAMP,
                    CURRENT_TIMESTAMP
                )
                RETURNING facility_id;
                """,
                (
                    record["facility_code"],
                    company_id,
                    record["facility_name"],
                    normalized_facility_name,
                    record["state"],
                    record["district"],
                    record["city"],
                    record["locality"],
                    record["pincode"],
                    operational_status,
                ),
            )

            facility_id = cur.fetchone()[0]

            facility_id_by_code[
                record["facility_code"]
            ] = facility_id

            facilities_created += 1

            # ------------------------------------------------
            # Category mapping
            # ------------------------------------------------

            cur.execute(
                """
                INSERT INTO core.facility_category_map (
                    facility_id,
                    category_id,
                    is_primary,
                    source_name,
                    created_at
                )
                VALUES (
                    %s,
                    %s,
                    TRUE,
                    %s,
                    CURRENT_TIMESTAMP
                );
                """,
                (
                    facility_id,
                    category_id,
                    NGDR_SOURCE,
                ),
            )

            category_maps_created += 1

            # ------------------------------------------------
            # Facility source lineage
            # ------------------------------------------------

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
                    verification_status,
                    created_at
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
                    NULL,
                    TRUE,
                    'VERIFIED',
                    CURRENT_TIMESTAMP
                );
                """,
                (
                    facility_id,
                    NGDR_SOURCE,
                    NGDR_DATASET,
                    record["source_record_id"],
                    record["facility_name"],
                ),
            )

            source_links_created += 1

            # ------------------------------------------------
            # Facility identifier
            # ------------------------------------------------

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
                    'NGDR_FACILITY_ID',
                    %s,
                    %s,
                    TRUE
                );
                """,
                (
                    facility_id,
                    record["facility_code"],
                    NGDR_SOURCE,
                ),
            )

            identifiers_created += 1

            # ------------------------------------------------
            # Current coordinate
            #
            # geometry is GENERATED by PostgreSQL in the
            # deployed schema. Do NOT insert geometry.
            # ------------------------------------------------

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
                    notes,
                    created_at
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    TRUE,
                    CURRENT_TIMESTAMP,
                    %s,
                    CURRENT_TIMESTAMP
                );
                """,
                (
                    facility_id,
                    record["latitude"],
                    record["longitude"],
                    NGDR_SOURCE,
                    "SOURCE_PROVIDED",
                    "HIGH",
                    "VERIFIED",
                    "NGDR-derived mining lease centroid",
                ),
            )

            coordinates_created += 1

            # ------------------------------------------------
            # Mining-specific details
            # ------------------------------------------------

            cur.execute(
                """
                SELECT payload
                FROM raw.official_records
                WHERE source_name = %s
                  AND source_record_id = %s;
                """,
                (
                    NGDR_SOURCE,
                    record["source_record_id"],
                ),
            )

            raw_row = cur.fetchone()

            if raw_row is None:

                raise RuntimeError(
                    "RAW NGDR payload not found for "
                    f"{record['source_record_id']}"
                )

            payload = raw_row[0] or {}

            mineral_type = clean_text(
                payload.get("mineral_type")
            )

            mineral_class = clean_text(
                payload.get("mineral_class")
            )

            mining_method = clean_text(
                payload.get("mining_method")
            )

            lease_area_ha = payload.get(
                "lease_area_ha"
            )

            if lease_area_ha == "":
                lease_area_ha = None

            owner_name = clean_text(
                payload.get("owner")
            )

            ownership_type = clean_text(
                payload.get("ownership_type")
            )

            location_precision = clean_text(
                payload.get("location_precision")
            )

            cur.execute(
                """
                INSERT INTO core.mining_facility_details (
                    facility_id,
                    mineral_type,
                    mineral_class,
                    mining_method,
                    lease_area_ha,
                    owner_name,
                    ownership_type,
                    location_precision,
                    source_dataset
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
                    %s
                );
                """,
                (
                    facility_id,
                    mineral_type,
                    mineral_class,
                    mining_method,
                    lease_area_ha,
                    owner_name,
                    ownership_type,
                    location_precision,
                    NGDR_DATASET,
                ),
            )

            details_created += 1

            if index % 500 == 0:

                print(
                    f"  Facilities inserted: "
                    f"{index}/{len(facilities)}"
                )

        # ----------------------------------------------------
        # Lease geometries
        # ----------------------------------------------------

        print(
            f"  Loading {len(lease_records)} lease features..."
        )

        for index, lease in enumerate(
            lease_records,
            start=1,
        ):

            mine_code = lease[
                "mine_code"
            ]

            facility_id = facility_id_by_code.get(
                mine_code
            )

            if facility_id is None:

                raise RuntimeError(
                    f"Lease mine_code={mine_code} has no "
                    "corresponding canonical facility."
                )

            properties = lease[
                "properties"
            ]

            geometry_json = json.dumps(
                lease["geometry"]
            )

            mine_name = clean_text(
                properties.get("mine_name")
            )

            mineral_name = clean_text(
                properties.get("mineral_na")
            )

            mineral_category = clean_text(
                properties.get("mineral_ca")
            )

            lease_holder = clean_text(
                properties.get("name_of_le")
            )

            lease_area_ha = properties.get(
                "lease_area"
            )

            if lease_area_ha == "":
                lease_area_ha = None

            state = clean_text(
                properties.get("state")
            )

            district = clean_text(
                properties.get("district")
            )

            taluka = clean_text(
                properties.get("taluka")
            )

            village = clean_text(
                properties.get("village")
            )

            survey_number = clean_text(
                properties.get("survey_num")
            )

            ibm_registration = clean_text(
                properties.get("IBM registration")
            )

            if ibm_registration is None:
                ibm_registration = clean_text(
                    properties.get("ibm_registration")
                )

            mining_method = clean_text(
                properties.get("method_of_")
            )

            ownership_type = clean_text(
                properties.get("psu_privat")
            )

            latitude = to_float(
                properties.get("calculated_latitude")
            )

            longitude = to_float(
                properties.get("calculated_longitude")
            )

            qc_status = "PASS"

            if (
                latitude is not None
                and longitude is not None
                and not coordinate_in_india_screen(
                    latitude,
                    longitude,
                )
            ):
                qc_status = "WARN"

            cur.execute(
                """
                INSERT INTO core.mining_leases (
                    facility_id,
                    mine_code,
                    mine_name,
                    mineral_name,
                    mineral_category,
                    lease_holder,
                    lease_area_ha,
                    state,
                    district,
                    taluka,
                    village,
                    survey_number,
                    ibm_registration,
                    mining_method,
                    ownership_type,
                    latitude,
                    longitude,
                    geom,
                    source_name,
                    source_dataset,
                    source_record_id,
                    source_year,
                    qc_status,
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
                    ST_SetSRID(
                        ST_GeomFromGeoJSON(%s),
                        4326
                    ),
                    %s,
                    %s,
                    %s,
                    NULL,
                    %s,
                    CURRENT_TIMESTAMP,
                    CURRENT_TIMESTAMP
                );
                """,
                (
                    facility_id,
                    mine_code,
                    mine_name,
                    mineral_name,
                    mineral_category,
                    lease_holder,
                    lease_area_ha,
                    state,
                    district,
                    taluka,
                    village,
                    survey_number,
                    ibm_registration,
                    mining_method,
                    ownership_type,
                    latitude,
                    longitude,
                    geometry_json,
                    LEASE_SOURCE,
                    LEASE_DATASET,
                    lease["source_record_id"],
                    qc_status,
                ),
            )

            leases_created += 1

            if index % 500 == 0:

                print(
                    f"  Lease features inserted: "
                    f"{index}/{len(lease_records)}"
                )

    print(
        f"  Companies created         : {companies_created}"
    )

    print(
        f"  Facilities created        : {facilities_created}"
    )

    print(
        f"  Coordinates created       : {coordinates_created}"
    )

    print(
        f"  Category mappings         : {category_maps_created}"
    )

    print(
        f"  Source links created      : {source_links_created}"
    )

    print(
        f"  Identifiers created       : {identifiers_created}"
    )

    print(
        f"  Mining detail rows        : {details_created}"
    )

    print(
        f"  Lease rows created        : {leases_created}"
    )

    if facilities_created != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} facilities, "
            f"created {facilities_created}."
        )

    if coordinates_created != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} coordinate rows, "
            f"created {coordinates_created}."
        )

    if source_links_created != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} source links, "
            f"created {source_links_created}."
        )

    if identifiers_created != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} identifiers, "
            f"created {identifiers_created}."
        )

    if details_created != EXPECTED_FACILITIES:

        raise RuntimeError(
            f"Expected {EXPECTED_FACILITIES} detail rows, "
            f"created {details_created}."
        )

    if leases_created != EXPECTED_LEASE_FEATURES:

        raise RuntimeError(
            f"Expected {EXPECTED_LEASE_FEATURES} lease rows, "
            f"created {leases_created}."
        )

    return {
        "companies_created":
            companies_created,

        "facilities_created":
            facilities_created,

        "coordinates_created":
            coordinates_created,

        "category_maps_created":
            category_maps_created,

        "source_links_created":
            source_links_created,

        "identifiers_created":
            identifiers_created,

        "details_created":
            details_created,

        "leases_created":
            leases_created,
    }


# ============================================================
# Verify CORE after load
# ============================================================

def verify_core_load(conn):

    print(
        "\n[8/9] Verifying Mining CORE load..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_sources
            WHERE source_name = %s
              AND dataset_name = %s;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        facility_source_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_facility_details
            WHERE source_dataset = %s;
            """,
            (NGDR_DATASET,),
        )

        detail_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            JOIN core.facilities f
              ON f.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND f.facility_level = 'MINE'
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = f.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        coordinate_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        lease_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(DISTINCT mine_code)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        unique_lease_mine_codes = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND geom IS NOT NULL
              AND ST_IsValid(geom);
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        valid_geometry_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND ST_IsValid(geom) = FALSE;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        invalid_geometry_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND facility_id IS NULL;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        orphan_lease_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(DISTINCT facility_id)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        lease_facility_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE f.facility_level = 'MINE'
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = f.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        mine_facility_count = int(
            cur.fetchone()[0]
        )

    print(
        f"  NGDR facility source links : "
        f"{facility_source_count}"
    )

    print(
        f"  Mining detail rows         : "
        f"{detail_count}"
    )

    print(
        f"  Current coordinates        : "
        f"{coordinate_count}"
    )

    print(
        f"  Mining facilities          : "
        f"{mine_facility_count}"
    )

    print(
        f"  Lease rows                 : "
        f"{lease_count}"
    )

    print(
        f"  Unique lease mine_codes    : "
        f"{unique_lease_mine_codes}"
    )

    print(
        f"  Valid lease geometries     : "
        f"{valid_geometry_count}"
    )

    print(
        f"  Invalid lease geometries   : "
        f"{invalid_geometry_count}"
    )

    print(
        f"  Orphan lease rows          : "
        f"{orphan_lease_count}"
    )

    print(
        f"  Facilities with leases     : "
        f"{lease_facility_count}"
    )

    failures = []

    if facility_source_count != EXPECTED_FACILITIES:
        failures.append(
            f"source links={facility_source_count}"
        )

    if detail_count != EXPECTED_FACILITIES:
        failures.append(
            f"mining details={detail_count}"
        )

    if coordinate_count != EXPECTED_FACILITIES:
        failures.append(
            f"current coordinates={coordinate_count}"
        )

    if mine_facility_count != EXPECTED_FACILITIES:
        failures.append(
            f"MINE facilities={mine_facility_count}"
        )

    if lease_count != EXPECTED_LEASE_FEATURES:
        failures.append(
            f"lease rows={lease_count}"
        )

    if unique_lease_mine_codes != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"unique lease mine_codes="
            f"{unique_lease_mine_codes}"
        )

    if valid_geometry_count != EXPECTED_LEASE_FEATURES:
        failures.append(
            f"valid lease geometries="
            f"{valid_geometry_count}"
        )

    if invalid_geometry_count != 0:
        failures.append(
            f"invalid lease geometries="
            f"{invalid_geometry_count}"
        )

    if orphan_lease_count != 0:
        failures.append(
            f"orphan lease rows={orphan_lease_count}"
        )

    if lease_facility_count != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"lease-linked facilities="
            f"{lease_facility_count}"
        )

    if failures:

        raise RuntimeError(
            "Mining CORE verification failed: "
            + ", ".join(failures)
        )


# ============================================================
# Audit success
# ============================================================

def finish_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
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
                records_rejected = 0
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_written,
                pipeline_run_id,
            ),
        )

    conn.commit()


# ============================================================
# Audit failure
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

        conn = connect_database()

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

        verify_upstream_state(
            conn
        )

        verify_core_is_clean(
            conn
        )

        facilities = fetch_ngdr_records(
            conn
        )

        lease_records, lease_mine_codes = (
            fetch_lease_records(
                conn
            )
        )

        # ----------------------------------------------------
        # Deterministic facility/lease relationship.
        # ----------------------------------------------------

        facility_codes = {
            record["facility_code"]
            for record in facilities
        }

        if facility_codes != lease_mine_codes:

            only_facilities = (
                facility_codes
                - lease_mine_codes
            )

            only_leases = (
                lease_mine_codes
                - facility_codes
            )

            raise RuntimeError(
                "Facility/lease code mismatch.\n"
                f"Facility-only codes: {len(only_facilities)}\n"
                f"Lease-only codes: {len(only_leases)}"
            )

        category_id = get_mining_category_id(
            conn
        )

        # ----------------------------------------------------
        # Everything after this point is one transaction.
        # Any failure rolls back the entire Mining CORE load.
        # ----------------------------------------------------

        result = load_core(
            conn,
            facilities,
            lease_records,
            category_id,
        )

        verify_core_load(
            conn
        )

        records_read = (
            EXPECTED_FACILITIES
            + EXPECTED_LEASE_FEATURES
        )

        records_written = (
            result["facilities_created"]
            + result["leases_created"]
        )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read=records_read,
            records_written=records_written,
        )

        print(
            "\n[9/9] MINING CORE LOAD SUCCESS"
        )

        print(
            "--------------------------------"
        )

        print(
            f"Canonical Mining facilities : "
            f"{result['facilities_created']}"
        )

        print(
            f"Current coordinates         : "
            f"{result['coordinates_created']}"
        )

        print(
            f"Mining detail rows          : "
            f"{result['details_created']}"
        )

        print(
            f"Lease geometry rows         : "
            f"{result['leases_created']}"
        )

        print(
            f"Companies created           : "
            f"{result['companies_created']}"
        )

        print(
            f"Source lineage rows         : "
            f"{result['source_links_created']}"
        )

        print(
            f"Identifiers                 : "
            f"{result['identifiers_created']}"
        )

        print(
            f"Pipeline Run ID             : "
            f"{pipeline_run_id}"
        )

        print(
            "\nGEM coal/iron records were NOT promoted "
            "to new CORE facilities because Step 21 "
            "produced 0 AUTO_ACCEPT matches."
        )

        print(
            "All 2495 lease features were preserved, "
            "including multiple polygons for a single mine_code."
        )

    except Exception as exc:

        print(
            "\nMINING STAGING -> CORE FAILED"
        )

        print(
            "--------------------------------"
        )

        print(
            type(exc).__name__
        )

        print(
            exc
        )

        if conn is not None:

            try:
                conn.rollback()
            except Exception:
                pass

            if pipeline_run_id is not None:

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