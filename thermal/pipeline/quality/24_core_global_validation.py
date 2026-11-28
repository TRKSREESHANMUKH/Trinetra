from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime

import psycopg2


# ============================================================
# 24_core_global_validation.py
#
# PURPOSE
#   Establish a production baseline for the complete CORE plane
#   before downstream FIRMS / Thermal / ML processing begins.
#
# CORE PRINCIPLE
#   CORE is the canonical facility plane.
#   Downstream sources must reference CORE rather than create
#   independent facility universes.
#
# VALIDATES
#   1. CORE facility population
#   2. Facility-category mappings
#   3. Primary-category consistency
#   4. Facility names / normalized names
#   5. Facility-code integrity
#   6. Company relationships
#   7. Current coordinate coverage
#   8. Coordinate value validity
#   9. PostGIS coordinate geometry validity
#  10. Coordinate SRID
#  11. Duplicate coordinate groups
#  12. Facility geometry validity where present
#  13. Geometry SRID where present
#  14. Source-lineage coverage
#  15. Identifier integrity
#  16. India coordinate screening
#  17. Known CORE child-table coverage
#  18. Known child-table orphan detection
#  19. Spatial index availability
#
# IMPORTANT
#   - READ-ONLY validation.
#   - Does not modify CORE.
#   - Does not fabricate geometry.
#   - Does not require every facility to have a polygon.
#   - Mining lease polygons are stored in core.mining_leases.
#   - Thermal hierarchy is preserved through facility_units.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "CORE_GLOBAL_VALIDATION"
PIPELINE_VERSION = "1.0.0"
STAGE_ORDER = 24


# ------------------------------------------------------------
# Known canonical categories
# ------------------------------------------------------------

EXPECTED_CATEGORY_CODES = {
    "OIL_REFINERY",
    "PETROCHEMICAL",
    "THERMAL_POWER",
    "STEEL",
    "MINING",
    "LNG_TERMINAL",
}


# ------------------------------------------------------------
# India screening bounds
#
# This is a screening rectangle only.
# The authoritative India polygon comes later in the unified
# spatial enrichment stage.
# ------------------------------------------------------------

INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ------------------------------------------------------------
# Expected current CORE populations from completed ETLs
# ------------------------------------------------------------
#
# These are baseline expectations, not hardcoded assumptions
# about future growth.
#
# Existing canonical facility counts:
#   Refinery      24
#   Petrochemical 16
#   Thermal Power 301
#   Steel         77
#   Mining        2460
#
# LNG may currently be absent.
# ------------------------------------------------------------

EXPECTED_MINIMUM_TOTAL_FACILITIES = (
    24
    + 16
    + 301
    + 77
    + 2460
)


# ============================================================
# Database connection
# ============================================================

def connect_database():
    print("\n[1/12] Connecting to PostgreSQL...")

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
                "CORE_GLOBAL_VALIDATION",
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
# Helper
# ============================================================

def table_exists(conn, schema_name, table_name):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = %s
                  AND table_name = %s
            );
            """,
            (
                schema_name,
                table_name,
            ),
        )

        return bool(
            cur.fetchone()[0]
        )


def column_exists(
    conn,
    schema_name,
    table_name,
    column_name,
):

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = %s
                  AND table_name = %s
                  AND column_name = %s
            );
            """,
            (
                schema_name,
                table_name,
                column_name,
            ),
        )

        return bool(
            cur.fetchone()[0]
        )


# ============================================================
# 2. Core facility population
# ============================================================

def validate_facility_population(conn):

    print(
        "\n[2/12] Validating CORE facility population..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities;
            """
        )

        total_facilities = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT
                facility_level,
                COUNT(*)
            FROM core.facilities
            GROUP BY facility_level
            ORDER BY facility_level;
            """
        )

        level_counts = dict(
            cur.fetchall()
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities
            WHERE facility_name IS NULL
               OR BTRIM(facility_name) = '';
            """
        )

        missing_names = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities
            WHERE normalized_name IS NULL
               OR BTRIM(normalized_name) = '';
            """
        )

        missing_normalized_names = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities
            WHERE operational_status IS NULL
               OR BTRIM(operational_status) = '';
            """
        )

        missing_operational_status = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT facility_code
                FROM core.facilities
                WHERE facility_code IS NOT NULL
                GROUP BY facility_code
                HAVING COUNT(*) > 1
            ) duplicate_codes;
            """
        )

        duplicate_facility_codes = int(
            cur.fetchone()[0]
        )

    print(
        f"  Total CORE facilities       : "
        f"{total_facilities}"
    )

    print(
        f"  Minimum expected baseline   : "
        f"{EXPECTED_MINIMUM_TOTAL_FACILITIES}"
    )

    print(
        f"  Missing facility names     : "
        f"{missing_names}"
    )

    print(
        f"  Missing normalized names   : "
        f"{missing_normalized_names}"
    )

    print(
        f"  Missing operational status : "
        f"{missing_operational_status}"
    )

    print(
        f"  Duplicate facility codes   : "
        f"{duplicate_facility_codes}"
    )

    print(
        "\n  Facility levels:"
    )

    for level, count in level_counts.items():

        print(
            f"    {level:15}: {count}"
        )

    failures = []
    warnings = []

    if total_facilities < EXPECTED_MINIMUM_TOTAL_FACILITIES:

        failures.append(
            f"CORE facility count {total_facilities} is below "
            f"baseline {EXPECTED_MINIMUM_TOTAL_FACILITIES}"
        )

    if missing_names != 0:

        failures.append(
            f"missing facility names={missing_names}"
        )

    if missing_normalized_names != 0:

        failures.append(
            f"missing normalized names={missing_normalized_names}"
        )

    if missing_operational_status != 0:

        warnings.append(
            f"{missing_operational_status} facilities have no "
            "operational_status."
        )

    if duplicate_facility_codes != 0:

        failures.append(
            f"duplicate facility codes={duplicate_facility_codes}"
        )

    return failures, warnings, total_facilities


# ============================================================
# 3. Category integrity
# ============================================================

def validate_categories(conn):

    print(
        "\n[3/12] Validating CORE category mappings..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                fc.category_code,
                fc.category_name,
                COUNT(DISTINCT fcm.facility_id)
            FROM core.facility_categories fc
            LEFT JOIN core.facility_category_map fcm
              ON fcm.category_id = fc.category_id
            GROUP BY
                fc.category_code,
                fc.category_name
            ORDER BY fc.category_code;
            """
        )

        category_rows = cur.fetchall()

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facility_category_map fcm
                WHERE fcm.facility_id = f.facility_id
            );
            """
        )

        facilities_without_category = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT facility_id
                FROM core.facility_category_map
                WHERE is_primary = TRUE
                GROUP BY facility_id
                HAVING COUNT(*) > 1
            ) multiple_primary;
            """
        )

        multiple_primary_categories = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fcm.is_primary = TRUE
              AND fc.category_code NOT IN (
                  'OIL_REFINERY',
                  'PETROCHEMICAL',
                  'THERMAL_POWER',
                  'STEEL',
                  'MINING',
                  'LNG_TERMINAL'
              );
            """
        )

        unexpected_category_mappings = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT facility_id
                FROM core.facility_category_map
                GROUP BY facility_id
                HAVING COUNT(*) > 1
            ) multi_category;
            """
        )

        multi_category_facilities = int(
            cur.fetchone()[0]
        )

    print(
        "\n  Category coverage:"
    )

    for (
        category_code,
        category_name,
        count,
    ) in category_rows:

        print(
            f"    {category_code:20} "
            f"{count:6} "
            f"{category_name}"
        )

    actual_category_codes = {
        row[0]
        for row in category_rows
    }

    missing_expected_categories = (
        EXPECTED_CATEGORY_CODES
        - actual_category_codes
    )

    unexpected_category_codes = (
        actual_category_codes
        - EXPECTED_CATEGORY_CODES
    )

    print(
        f"\n  Facilities without category : "
        f"{facilities_without_category}"
    )

    print(
        f"  Multiple primary categories: "
        f"{multiple_primary_categories}"
    )

    print(
        f"  Multi-category facilities  : "
        f"{multi_category_facilities}"
    )

    print(
        f"  Unexpected category maps   : "
        f"{unexpected_category_mappings}"
    )

    failures = []
    warnings = []

    if facilities_without_category != 0:

        failures.append(
            f"facilities without category={facilities_without_category}"
        )

    if multiple_primary_categories != 0:

        failures.append(
            f"multiple primary categories="
            f"{multiple_primary_categories}"
        )

    if unexpected_category_mappings != 0:

        failures.append(
            f"unexpected category mappings="
            f"{unexpected_category_mappings}"
        )

    if missing_expected_categories:

        warnings.append(
            "Expected categories absent from current facility data: "
            + ", ".join(sorted(missing_expected_categories))
        )

    if unexpected_category_codes:

        warnings.append(
            "Unexpected category codes present in category table: "
            + ", ".join(sorted(unexpected_category_codes))
        )

    if multi_category_facilities != 0:

        warnings.append(
            f"{multi_category_facilities} facilities have multiple "
            "category mappings."
        )

    return failures, warnings


# ============================================================
# 4. Company integrity
# ============================================================

def validate_companies(conn):

    print(
        "\n[4/12] Validating CORE company relationships..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE f.company_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM core.companies c
                  WHERE c.company_id = f.company_id
              );
            """
        )

        broken_company_links = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE f.company_id IS NULL;
            """
        )

        facilities_without_company = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT normalized_name, country
                FROM core.companies
                GROUP BY normalized_name, country
                HAVING COUNT(*) > 1
            ) duplicates;
            """
        )

        duplicate_company_groups = int(
            cur.fetchone()[0]
        )

    print(
        f"  Broken company links       : "
        f"{broken_company_links}"
    )

    print(
        f"  Facilities without company : "
        f"{facilities_without_company}"
    )

    print(
        f"  Duplicate company groups   : "
        f"{duplicate_company_groups}"
    )

    failures = []
    warnings = []

    if broken_company_links != 0:

        failures.append(
            f"broken company links={broken_company_links}"
        )

    if facilities_without_company != 0:

        warnings.append(
            f"{facilities_without_company} facilities have no "
            "company_id."
        )

    if duplicate_company_groups != 0:

        warnings.append(
            f"{duplicate_company_groups} duplicate normalized "
            "company groups detected."
        )

    return failures, warnings


# ============================================================
# 5. Coordinates
# ============================================================

def validate_coordinates(conn):

    print(
        "\n[5/12] Validating CORE current coordinates..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities;
            """
        )

        total_facilities = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE;
            """
        )

        current_coordinate_rows = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facility_coordinates fc
                WHERE fc.facility_id = f.facility_id
                  AND fc.is_current = TRUE
            );
            """
        )

        facilities_without_coordinate = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.latitude < -90
               OR fc.latitude > 90
               OR fc.longitude < -180
               OR fc.longitude > 180;
            """
        )

        invalid_values = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.latitude < %s
               OR fc.latitude > %s
               OR fc.longitude < %s
               OR fc.longitude > %s;
            """,
            (
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        india_screen_anomalies = int(
            cur.fetchone()[0]
        )

        # The deployed geometry column is geography(Point,4326).
        # Explicitly cast it to geometry for geometry functions.
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.geometry IS NULL
               OR ST_IsValid(
                      fc.geometry::geometry
                  ) = FALSE;
            """
        )

        invalid_geometry = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.geometry IS NOT NULL
              AND ST_SRID(
                      fc.geometry::geometry
                  ) <> 4326;
            """
        )

        wrong_srid = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    ROUND(latitude::numeric, 7),
                    ROUND(longitude::numeric, 7)
                FROM core.facility_coordinates
                WHERE is_current = TRUE
                GROUP BY
                    ROUND(latitude::numeric, 7),
                    ROUND(longitude::numeric, 7)
                HAVING COUNT(*) > 1
            ) duplicate_groups;
            """
        )

        duplicate_coordinate_groups = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT facility_id
                FROM core.facility_coordinates
                WHERE is_current = TRUE
                GROUP BY facility_id
                HAVING COUNT(*) > 1
            ) multiple_current;
            """
        )

        multiple_current_coordinates = int(
            cur.fetchone()[0]
        )

    print(
        f"  Total facilities             : "
        f"{total_facilities}"
    )

    print(
        f"  Current coordinate rows      : "
        f"{current_coordinate_rows}"
    )

    print(
        f"  Facilities without coordinate: "
        f"{facilities_without_coordinate}"
    )

    print(
        f"  Invalid coordinate values    : "
        f"{invalid_values}"
    )

    print(
        f"  India-screen anomalies       : "
        f"{india_screen_anomalies}"
    )

    print(
        f"  Invalid point geometry       : "
        f"{invalid_geometry}"
    )

    print(
        f"  Wrong point SRID             : "
        f"{wrong_srid}"
    )

    print(
        f"  Duplicate coordinate groups  : "
        f"{duplicate_coordinate_groups}"
    )

    print(
        f"  Multiple current coords/fac.: "
        f"{multiple_current_coordinates}"
    )

    failures = []
    warnings = []

    if current_coordinate_rows < total_facilities:

        warnings.append(
            f"{facilities_without_coordinate} facilities lack "
            "a current coordinate."
        )

    if invalid_values != 0:

        failures.append(
            f"invalid coordinate values={invalid_values}"
        )

    if india_screen_anomalies != 0:

        failures.append(
            f"India-screen anomalies={india_screen_anomalies}"
        )

    if invalid_geometry != 0:

        failures.append(
            f"invalid point geometry={invalid_geometry}"
        )

    if wrong_srid != 0:

        failures.append(
            f"wrong point SRID={wrong_srid}"
        )

    if duplicate_coordinate_groups != 0:

        warnings.append(
            f"{duplicate_coordinate_groups} duplicate "
            "coordinate groups exist."
        )

    if multiple_current_coordinates != 0:

        failures.append(
            f"{multiple_current_coordinates} facilities have "
            "multiple current coordinate rows."
        )

    return failures, warnings


# ============================================================
# 6. Facility geometry layer
# ============================================================

def validate_facility_geometries(conn):

    print(
        "\n[6/12] Validating explicit CORE facility geometries..."
    )

    if not table_exists(
        conn,
        "core",
        "facility_geometries",
    ):

        return (
            [
                "core.facility_geometries table is missing."
            ],
            [],
        )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries
            WHERE is_current = TRUE;
            """
        )

        current_rows = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries
            WHERE is_current = TRUE
              AND geom IS NULL;
            """
        )

        missing_geom = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries
            WHERE is_current = TRUE
              AND geom IS NOT NULL
              AND ST_IsValid(geom) = FALSE;
            """
        )

        invalid_geom = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries
            WHERE is_current = TRUE
              AND geom IS NOT NULL
              AND ST_SRID(geom) <> 4326;
            """
        )

        wrong_srid = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries fg
            WHERE fg.is_current = TRUE
              AND NOT EXISTS (
                  SELECT 1
                  FROM core.facilities f
                  WHERE f.facility_id = fg.facility_id
              );
            """
        )

        orphan_geometries = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT
                geometry_type,
                COUNT(*)
            FROM core.facility_geometries
            WHERE is_current = TRUE
            GROUP BY geometry_type
            ORDER BY geometry_type;
            """
        )

        geometry_types = dict(
            cur.fetchall()
        )

    print(
        f"  Current facility geometries : "
        f"{current_rows}"
    )

    print(
        f"  Missing geometry values      : "
        f"{missing_geom}"
    )

    print(
        f"  Invalid geometries           : "
        f"{invalid_geom}"
    )

    print(
        f"  Wrong geometry SRID          : "
        f"{wrong_srid}"
    )

    print(
        f"  Orphan geometry rows         : "
        f"{orphan_geometries}"
    )

    print(
        f"  Geometry types               : "
        f"{geometry_types}"
    )

    failures = []
    warnings = []

    if missing_geom != 0:

        failures.append(
            f"facility geometries with NULL geom={missing_geom}"
        )

    if invalid_geom != 0:

        failures.append(
            f"invalid facility geometries={invalid_geom}"
        )

    if wrong_srid != 0:

        failures.append(
            f"wrong facility geometry SRID={wrong_srid}"
        )

    if orphan_geometries != 0:

        failures.append(
            f"orphan facility geometries={orphan_geometries}"
        )

    if current_rows == 0:

        warnings.append(
            "No rows currently exist in core.facility_geometries. "
            "This is allowed because some industries use explicit "
            "spatial tables such as core.mining_leases."
        )

    return failures, warnings


# ============================================================
# 7. Source lineage
# ============================================================

def validate_source_lineage(conn):

    print(
        "\n[7/12] Validating CORE source lineage..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facility_sources fs
                WHERE fs.facility_id = f.facility_id
            );
            """
        )

        facilities_without_source = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_sources fs
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facilities f
                WHERE f.facility_id = fs.facility_id
            );
            """
        )

        orphan_source_rows = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT
                source_name,
                COUNT(*)
            FROM core.facility_sources
            GROUP BY source_name
            ORDER BY source_name;
            """
        )

        source_counts = cur.fetchall()

    print(
        f"  Facilities without source : "
        f"{facilities_without_source}"
    )

    print(
        f"  Orphan source rows         : "
        f"{orphan_source_rows}"
    )

    print(
        "\n  Source coverage:"
    )

    for source_name, count in source_counts:

        print(
            f"    {source_name:35}: {count}"
        )

    failures = []

    if facilities_without_source != 0:

        failures.append(
            f"facilities without source lineage="
            f"{facilities_without_source}"
        )

    if orphan_source_rows != 0:

        failures.append(
            f"orphan source rows={orphan_source_rows}"
        )

    return failures


# ============================================================
# 8. Identifier integrity
# ============================================================

def validate_identifiers(conn):

    print(
        "\n[8/12] Validating CORE identifiers..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facility_identifiers fi
                WHERE fi.facility_id = f.facility_id
            );
            """
        )

        facilities_without_identifier = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_identifiers fi
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facilities f
                WHERE f.facility_id = fi.facility_id
            );
            """
        )

        orphan_identifiers = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    source_name,
                    identifier_type,
                    identifier_value
                FROM core.facility_identifiers
                GROUP BY
                    source_name,
                    identifier_type,
                    identifier_value
                HAVING COUNT(*) > 1
            ) duplicate_identifiers;
            """
        )

        duplicate_identifier_groups = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT
                identifier_type,
                COUNT(*)
            FROM core.facility_identifiers
            GROUP BY identifier_type
            ORDER BY identifier_type;
            """
        )

        identifier_counts = cur.fetchall()

    print(
        f"  Facilities without ID       : "
        f"{facilities_without_identifier}"
    )

    print(
        f"  Orphan identifiers          : "
        f"{orphan_identifiers}"
    )

    print(
        f"  Duplicate identifier groups : "
        f"{duplicate_identifier_groups}"
    )

    print(
        "\n  Identifier types:"
    )

    for identifier_type, count in identifier_counts:

        print(
            f"    {identifier_type:30}: {count}"
        )

    failures = []
    warnings = []

    if facilities_without_identifier != 0:

        warnings.append(
            f"{facilities_without_identifier} facilities have "
            "no identifier row."
        )

    if orphan_identifiers != 0:

        failures.append(
            f"orphan identifiers={orphan_identifiers}"
        )

    if duplicate_identifier_groups != 0:

        failures.append(
            f"duplicate identifier groups="
            f"{duplicate_identifier_groups}"
        )

    return failures, warnings


# ============================================================
# 9. Known child-table integrity
# ============================================================

def validate_known_child_tables(conn):

    print(
        "\n[9/12] Validating known CORE child tables..."
    )

    failures = []
    warnings = []

    known_facility_child_tables = [
        "facility_units",
        "facility_geometries",
        "refinery_details",
        "petrochemical_details",
        "power_plant_details",
        "steel_plant_details",
        "mining_facility_details",
    ]

    checked = 0

    for table_name in known_facility_child_tables:

        if not table_exists(
            conn,
            "core",
            table_name,
        ):
            continue

        if not column_exists(
            conn,
            "core",
            table_name,
            "facility_id",
        ):
            continue

        checked += 1

        with conn.cursor() as cur:

            cur.execute(
                f"""
                SELECT COUNT(*)
                FROM core.{table_name} child
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM core.facilities f
                    WHERE f.facility_id = child.facility_id
                );
                """
            )

            orphan_count = int(
                cur.fetchone()[0]
            )

            cur.execute(
                f"""
                SELECT COUNT(*)
                FROM core.{table_name};
                """
            )

            total_rows = int(
                cur.fetchone()[0]
            )

        print(
            f"  {table_name:30}: "
            f"{total_rows} rows | "
            f"orphans={orphan_count}"
        )

        if orphan_count != 0:

            failures.append(
                f"{table_name} orphan rows={orphan_count}"
            )

    if checked == 0:

        warnings.append(
            "No known facility child tables were found."
        )

    # --------------------------------------------------------
    # Mining leases have a different explicit geometry role.
    # --------------------------------------------------------

    if table_exists(
        conn,
        "core",
        "mining_leases",
    ):

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM core.mining_leases ml
                WHERE ml.facility_id IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1
                      FROM core.facilities f
                      WHERE f.facility_id = ml.facility_id
                  );
                """
            )

            mining_lease_orphans = int(
                cur.fetchone()[0]
            )

        print(
            f"  {'mining_leases':30}: "
            f"orphan facility links={mining_lease_orphans}"
        )

        if mining_lease_orphans != 0:

            failures.append(
                f"mining_leases orphan facility links="
                f"{mining_lease_orphans}"
            )

    return failures, warnings


# ============================================================
# 10. Thermal hierarchy
# ============================================================

def validate_thermal_hierarchy(conn):

    print(
        "\n[10/12] Validating Thermal Power hierarchy..."
    )

    warnings = []
    failures = []

    if not table_exists(
        conn,
        "core",
        "facility_units",
    ):

        warnings.append(
            "core.facility_units table is not present."
        )

        return failures, warnings

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_units fu
            WHERE NOT EXISTS (
                SELECT 1
                FROM core.facilities f
                WHERE f.facility_id = fu.facility_id
            );
            """
        )

        orphan_units = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_units;
            """
        )

        total_units = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
             AND fcm.is_primary = TRUE
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fc.category_code = 'THERMAL_POWER'
              AND NOT EXISTS (
                  SELECT 1
                  FROM core.facility_units fu
                  WHERE fu.facility_id = f.facility_id
              );
            """
        )

        thermal_without_units = int(
            cur.fetchone()[0]
        )

    print(
        f"  Total unit rows             : "
        f"{total_units}"
    )

    print(
        f"  Orphan unit rows             : "
        f"{orphan_units}"
    )

    print(
        f"  Thermal facilities w/o units : "
        f"{thermal_without_units}"
    )

    if orphan_units != 0:

        failures.append(
            f"orphan facility units={orphan_units}"
        )

    if thermal_without_units != 0:

        warnings.append(
            f"{thermal_without_units} Thermal Power facilities "
            "have no unit rows."
        )

    return failures, warnings


# ============================================================
# 11. Spatial indexes
# ============================================================

def validate_spatial_indexes(conn):

    print(
        "\n[11/12] Validating CORE spatial indexes..."
    )

    checks = [
        (
            "facility_coordinates",
            "geometry",
        ),
        (
            "facility_geometries",
            "geom",
        ),
        (
            "mining_leases",
            "geom",
        ),
    ]

    warnings = []

    with conn.cursor() as cur:

        for table_name, column_name in checks:

            if not table_exists(
                conn,
                "core",
                table_name,
            ):

                print(
                    f"  {table_name:25}: table not present"
                )

                continue

            cur.execute(
                """
                SELECT COUNT(*)
                FROM pg_indexes
                WHERE schemaname = 'core'
                  AND tablename = %s
                  AND indexdef ILIKE '%%USING gist%%';
                """,
                (table_name,),
            )

            gist_count = int(
                cur.fetchone()[0]
            )

            cur.execute(
                """
                SELECT indexdef
                FROM pg_indexes
                WHERE schemaname = 'core'
                  AND tablename = %s
                  AND indexdef ILIKE '%%USING gist%%';
                """,
                (table_name,),
            )

            index_defs = [
                row[0]
                for row in cur.fetchall()
            ]

            print(
                f"  {table_name:25}: "
                f"GIST={gist_count}"
            )

            for index_def in index_defs:

                print(
                    f"      {index_def}"
                )

            if gist_count == 0:

                warnings.append(
                    f"No GIST index detected on "
                    f"core.{table_name}."
                )

    return warnings


# ============================================================
# 12. Final aggregate checks
# ============================================================

def validate_final_core_consistency(conn):

    print(
        "\n[12/12] Running final CORE consistency checks..."
    )

    failures = []
    warnings = []

    with conn.cursor() as cur:

        # ----------------------------------------------------
        # Count primary category mapping per facility
        # ----------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    f.facility_id
                FROM core.facilities f
                LEFT JOIN core.facility_category_map fcm
                  ON fcm.facility_id = f.facility_id
                 AND fcm.is_primary = TRUE
                GROUP BY f.facility_id
                HAVING COUNT(fcm.category_id) <> 1
            ) invalid_primary_assignment;
            """
        )

        invalid_primary_assignments = int(
            cur.fetchone()[0]
        )

        # ----------------------------------------------------
        # Current coordinates should not have duplicate
        # facility rows.
        # ----------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT facility_id
                FROM core.facility_coordinates
                WHERE is_current = TRUE
                GROUP BY facility_id
                HAVING COUNT(*) > 1
            ) d;
            """
        )

        multiple_current_coordinate_facilities = int(
            cur.fetchone()[0]
        )

        # ----------------------------------------------------
        # Current geometries should not have duplicate
        # facility rows.
        # ----------------------------------------------------

        facility_geometry_duplicate_groups = 0

        if table_exists(
            conn,
            "core",
            "facility_geometries",
        ):

            cur.execute(
                """
                SELECT COUNT(*)
                FROM (
                    SELECT facility_id
                    FROM core.facility_geometries
                    WHERE is_current = TRUE
                    GROUP BY facility_id
                    HAVING COUNT(*) > 1
                ) d;
                """
            )

            facility_geometry_duplicate_groups = int(
                cur.fetchone()[0]
            )

        # ----------------------------------------------------
        # India coordinate screening by facility
        # ----------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            JOIN core.facilities f
              ON f.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND (
                  fc.latitude < %s
                  OR fc.latitude > %s
                  OR fc.longitude < %s
                  OR fc.longitude > %s
              );
            """,
            (
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        india_coordinate_anomalies = int(
            cur.fetchone()[0]
        )

        # ----------------------------------------------------
        # Country field should be India for all companies
        # created by the India-only CORE project.
        # ----------------------------------------------------

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.companies
            WHERE country <> 'India'
               OR country IS NULL
               OR BTRIM(country) = '';
            """
        )

        company_country_anomalies = int(
            cur.fetchone()[0]
        )

    print(
        f"  Invalid primary-category assignments : "
        f"{invalid_primary_assignments}"
    )

    print(
        f"  Facilities with multiple current coords: "
        f"{multiple_current_coordinate_facilities}"
    )

    print(
        f"  Current geometry duplicate groups      : "
        f"{facility_geometry_duplicate_groups}"
    )

    print(
        f"  India coordinate anomalies              : "
        f"{india_coordinate_anomalies}"
    )

    print(
        f"  Company-country anomalies               : "
        f"{company_country_anomalies}"
    )

    if invalid_primary_assignments != 0:

        failures.append(
            "invalid primary category assignments="
            f"{invalid_primary_assignments}"
        )

    if multiple_current_coordinate_facilities != 0:

        failures.append(
            "facilities with multiple current coordinates="
            f"{multiple_current_coordinate_facilities}"
        )

    if facility_geometry_duplicate_groups != 0:

        failures.append(
            "facilities with multiple current geometries="
            f"{facility_geometry_duplicate_groups}"
        )

    if india_coordinate_anomalies != 0:

        failures.append(
            f"India coordinate anomalies="
            f"{india_coordinate_anomalies}"
        )

    if company_country_anomalies != 0:

        failures.append(
            f"company country anomalies="
            f"{company_country_anomalies}"
        )

    return failures, warnings


# ============================================================
# Audit success
# ============================================================

def finish_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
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
                EXPECTED_MINIMUM_TOTAL_FACILITIES,
                EXPECTED_MINIMUM_TOTAL_FACILITIES,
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
                EXPECTED_MINIMUM_TOTAL_FACILITIES,
                EXPECTED_MINIMUM_TOTAL_FACILITIES,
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

        all_failures = []
        warnings = []

        # ----------------------------------------------------
        # Facility population
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
            total_facilities,
        ) = validate_facility_population(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Category
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_categories(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Companies
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_companies(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Coordinates
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_coordinates(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Explicit facility geometries
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_facility_geometries(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Source lineage
        # ----------------------------------------------------

        all_failures.extend(
            validate_source_lineage(
                conn
            )
        )

        # ----------------------------------------------------
        # Identifiers
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_identifiers(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Child tables
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_known_child_tables(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Thermal hierarchy
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_thermal_hierarchy(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Spatial indexes
        # ----------------------------------------------------

        warnings.extend(
            validate_spatial_indexes(
                conn
            )
        )

        # ----------------------------------------------------
        # Final consistency
        # ----------------------------------------------------

        (
            failures,
            stage_warnings,
        ) = validate_final_core_consistency(
            conn
        )

        all_failures.extend(
            failures
        )

        warnings.extend(
            stage_warnings
        )

        # ----------------------------------------------------
        # Final result
        # ----------------------------------------------------

        if all_failures:

            print(
                "\nCORE GLOBAL VALIDATION FAILED"
            )

            print(
                "--------------------------------"
            )

            print(
                f"Failure count: {len(all_failures)}"
            )

            for failure in all_failures:

                print(
                    f"  - {failure}"
                )

            raise RuntimeError(
                "CORE global validation failed."
            )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
        )

        print(
            "\n[COMPLETE] CORE GLOBAL VALIDATION SUCCESS"
        )

        print(
            "=========================================="
        )

        print(
            f"Total CORE facilities : "
            f"{total_facilities}"
        )

        print(
            f"Baseline minimum      : "
            f"{EXPECTED_MINIMUM_TOTAL_FACILITIES}"
        )

        print(
            f"Pipeline Run ID       : "
            f"{pipeline_run_id}"
        )

        if warnings:

            print(
                "\nWARNINGS"
            )

            print(
                "--------"
            )

            for warning in warnings:

                print(
                    f"  - {warning}"
                )

        else:

            print(
                "\nWarnings: none"
            )

        print(
            "\nCORE is validated as the canonical "
            "downstream reference plane."
        )

    except Exception as exc:

        print(
            "\nCORE GLOBAL VALIDATION FAILED"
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