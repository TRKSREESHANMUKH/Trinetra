from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime

import psycopg2


# ============================================================
# 23_mining_core_gis_validation.py
#
# PURPOSE
#   Validate the Mining CORE data and GIS layer after Step 22.
#
# IMPORTANT
#   core.facility_coordinates.geometry is
#   geography(Point,4326), so PostGIS geometry functions such as
#   ST_IsValid() and ST_SRID() are called using:
#
#       geometry::geometry
#
# VALIDATES
#   1. Canonical Mining facility count
#   2. Mining facility level
#   3. Current coordinates
#   4. Coordinate validity
#   5. PostGIS point validity / SRID
#   6. Mining detail coverage
#   7. Source lineage coverage
#   8. Category coverage
#   9. Lease row count
#  10. Unique mine_code count
#  11. Lease -> facility linkage
#  12. Orphan leases
#  13. Lease geometry validity
#  14. Lease geometry SRID
#  15. Polygon / MultiPolygon counts
#  16. Multiple polygons per mine_code
#  17. Duplicate current facility coordinates
#  18. GIST spatial index availability
#  19. India coordinate screening
#
# IMPORTANT
#   - Reads CORE only.
#   - Does not change any data.
#   - Shared CORE tables are filtered to Mining source/category.
#   - Multiple lease polygons for one mine are expected.
#   - No polygon fabrication is expected in
#     core.facility_geometries.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "MINING_CORE_GIS_VALIDATION"
PIPELINE_VERSION = "1.0.1"
STAGE_ORDER = 23


NGDR_SOURCE = "NGDR_MINING_FACILITIES"
NGDR_DATASET = "INDIA_MINING_FACILITIES"

LEASE_SOURCE = "NGDR_MINING_LEASE_BOUNDARIES"
LEASE_DATASET = "INDIA_MINING_LEASE_BOUNDARIES"

MINING_CATEGORY_CODE = "MINING"

EXPECTED_FACILITIES = 2460
EXPECTED_COORDINATES = 2460
EXPECTED_DETAILS = 2460
EXPECTED_SOURCE_LINKS = 2460
EXPECTED_LEASE_ROWS = 2495
EXPECTED_UNIQUE_MINE_CODES = 2460


INDIA_MIN_LAT = 6.0
INDIA_MAX_LAT = 38.0
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 98.0


# ============================================================
# Database connection
# ============================================================

def connect_database():
    print("\n[1/10] Connecting to PostgreSQL...")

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
                "MINING_CORE_GIS_VALIDATION",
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
# Core facility validation
# ============================================================

def validate_mining_facilities(conn):

    print(
        "\n[2/10] Validating Mining CORE facilities..."
    )

    with conn.cursor() as cur:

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

        facility_count = int(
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
              )
              AND (
                  f.facility_name IS NULL
                  OR BTRIM(f.facility_name) = ''
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        missing_names = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_sources fs
            JOIN core.facilities f
              ON f.facility_id = fs.facility_id
            WHERE fs.source_name = %s
              AND fs.dataset_name = %s
              AND f.facility_level <> 'MINE';
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        wrong_level_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT f.facility_code
                FROM core.facilities f
                JOIN core.facility_sources fs
                  ON fs.facility_id = f.facility_id
                WHERE fs.source_name = %s
                  AND fs.dataset_name = %s
                GROUP BY f.facility_code
                HAVING COUNT(*) > 1
            ) d;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        duplicate_facility_codes = int(
            cur.fetchone()[0]
        )

    print(
        f"  Mining facilities            : {facility_count}"
    )

    print(
        f"  Missing facility names       : {missing_names}"
    )

    print(
        f"  Wrong facility levels        : {wrong_level_count}"
    )

    print(
        f"  Duplicate facility codes     : {duplicate_facility_codes}"
    )

    failures = []

    if facility_count != EXPECTED_FACILITIES:
        failures.append(
            f"Mining facilities={facility_count}"
        )

    if missing_names != 0:
        failures.append(
            f"missing names={missing_names}"
        )

    if wrong_level_count != 0:
        failures.append(
            f"wrong facility level={wrong_level_count}"
        )

    if duplicate_facility_codes != 0:
        failures.append(
            f"duplicate facility codes={duplicate_facility_codes}"
        )

    return failures


# ============================================================
# Coordinate validation
# ============================================================

def validate_coordinates(conn):

    print(
        "\n[3/10] Validating Mining coordinates..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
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
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              )
              AND (
                  fc.latitude < -90
                  OR fc.latitude > 90
                  OR fc.longitude < -180
                  OR fc.longitude > 180
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        invalid_values = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              )
              AND (
                  fc.latitude < %s
                  OR fc.latitude > %s
                  OR fc.longitude < %s
                  OR fc.longitude > %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        india_anomalies = int(
            cur.fetchone()[0]
        )

        # geometry is geography(Point,4326) in the deployed schema.
        # Explicitly cast to geometry for PostGIS geometry checks.
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              )
              AND fc.geometry IS NULL;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        missing_geometry = int(
            cur.fetchone()[0]
        )

        # IMPORTANT:
        # facility_coordinates.geometry is geography.
        # Cast geography -> geometry before ST_IsValid().
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              )
              AND (
                  fc.geometry IS NULL
                  OR ST_IsValid(fc.geometry::geometry) = FALSE
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        invalid_postgis_geometry = int(
            cur.fetchone()[0]
        )

        # IMPORTANT:
        # ST_SRID() is evaluated on the explicit geometry cast.
        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_coordinates fc
            WHERE fc.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fc.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              )
              AND ST_SRID(fc.geometry::geometry) <> 4326;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        wrong_srid = int(
            cur.fetchone()[0]
        )

        # Duplicate exact point coordinates.
        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT
                    ROUND(latitude::numeric, 7),
                    ROUND(longitude::numeric, 7)
                FROM core.facility_coordinates fc
                WHERE fc.is_current = TRUE
                  AND EXISTS (
                      SELECT 1
                      FROM core.facility_sources fs
                      WHERE fs.facility_id = fc.facility_id
                        AND fs.source_name = %s
                        AND fs.dataset_name = %s
                  )
                GROUP BY
                    ROUND(latitude::numeric, 7),
                    ROUND(longitude::numeric, 7)
                HAVING COUNT(*) > 1
            ) duplicate_groups;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        duplicate_coordinate_groups = int(
            cur.fetchone()[0]
        )

    print(
        f"  Current coordinate rows     : {coordinate_count}"
    )

    print(
        f"  Invalid coordinate values   : {invalid_values}"
    )

    print(
        f"  India-screen anomalies      : {india_anomalies}"
    )

    print(
        f"  Missing PostGIS geometry     : {missing_geometry}"
    )

    print(
        f"  Invalid PostGIS geometry     : "
        f"{invalid_postgis_geometry}"
    )

    print(
        f"  Wrong geometry SRID          : {wrong_srid}"
    )

    print(
        f"  Duplicate coordinate groups : "
        f"{duplicate_coordinate_groups}"
    )

    failures = []

    if coordinate_count != EXPECTED_COORDINATES:
        failures.append(
            f"coordinates={coordinate_count}"
        )

    if invalid_values != 0:
        failures.append(
            f"invalid coordinate values={invalid_values}"
        )

    if india_anomalies != 0:
        failures.append(
            f"India-screen anomalies={india_anomalies}"
        )

    if missing_geometry != 0:
        failures.append(
            f"missing point geometry={missing_geometry}"
        )

    if invalid_postgis_geometry != 0:
        failures.append(
            f"invalid point geometry={invalid_postgis_geometry}"
        )

    if wrong_srid != 0:
        failures.append(
            f"wrong point SRID={wrong_srid}"
        )

    return (
        failures,
        duplicate_coordinate_groups,
    )


# ============================================================
# Supporting CORE tables
# ============================================================

def validate_supporting_tables(conn):

    print(
        "\n[4/10] Validating Mining supporting CORE tables..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_facility_details mfd
            WHERE mfd.source_dataset = %s;
            """,
            (NGDR_DATASET,),
        )

        detail_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_sources fs
            WHERE fs.source_name = %s
              AND fs.dataset_name = %s;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        source_link_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_category_map fcm
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE fc.category_code = %s
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fcm.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              );
            """,
            (
                MINING_CATEGORY_CODE,
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        category_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_identifiers fi
            WHERE fi.source_name = %s
              AND fi.identifier_type = 'NGDR_FACILITY_ID'
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fi.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        identifier_count = int(
            cur.fetchone()[0]
        )

    print(
        f"  Mining detail rows          : {detail_count}"
    )

    print(
        f"  Source lineage rows         : {source_link_count}"
    )

    print(
        f"  Mining category mappings    : {category_count}"
    )

    print(
        f"  NGDR identifiers            : {identifier_count}"
    )

    failures = []

    if detail_count != EXPECTED_DETAILS:
        failures.append(
            f"mining details={detail_count}"
        )

    if source_link_count != EXPECTED_SOURCE_LINKS:
        failures.append(
            f"source lineage={source_link_count}"
        )

    if category_count != EXPECTED_FACILITIES:
        failures.append(
            f"category mappings={category_count}"
        )

    if identifier_count != EXPECTED_FACILITIES:
        failures.append(
            f"identifiers={identifier_count}"
        )

    return failures


# ============================================================
# Lease validation
# ============================================================

def validate_leases(conn):

    print(
        "\n[5/10] Validating Mining lease geometries..."
    )

    with conn.cursor() as cur:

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

        unique_mine_codes = int(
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

        orphan_leases = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND geom IS NULL;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        missing_geometry = int(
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

        valid_geometry = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND geom IS NOT NULL
              AND ST_IsValid(geom) = FALSE;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        invalid_geometry = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND geom IS NOT NULL
              AND ST_SRID(geom) <> 4326;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        wrong_srid = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT
                GeometryType(geom),
                COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
            GROUP BY GeometryType(geom)
            ORDER BY GeometryType(geom);
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        geometry_types = dict(
            cur.fetchall()
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT mine_code
                FROM core.mining_leases
                WHERE source_name = %s
                  AND source_dataset = %s
                GROUP BY mine_code
                HAVING COUNT(*) > 1
            ) multi_polygon_mines;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        multi_polygon_mine_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COALESCE(MAX(cnt), 0)
            FROM (
                SELECT
                    mine_code,
                    COUNT(*) AS cnt
                FROM core.mining_leases
                WHERE source_name = %s
                  AND source_dataset = %s
                GROUP BY mine_code
            ) grouped;
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        maximum_polygons_per_mine = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases
            WHERE source_name = %s
              AND source_dataset = %s
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
              AND (
                  latitude < %s
                  OR latitude > %s
                  OR longitude < %s
                  OR longitude > %s
              );
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
                INDIA_MIN_LAT,
                INDIA_MAX_LAT,
                INDIA_MIN_LON,
                INDIA_MAX_LON,
            ),
        )

        india_lease_anomalies = int(
            cur.fetchone()[0]
        )

    print(
        f"  Lease rows                   : {lease_count}"
    )

    print(
        f"  Unique mine_codes            : {unique_mine_codes}"
    )

    print(
        f"  Facilities represented       : "
        f"{lease_facility_count}"
    )

    print(
        f"  Orphan lease rows            : {orphan_leases}"
    )

    print(
        f"  Missing lease geometry       : "
        f"{missing_geometry}"
    )

    print(
        f"  Valid lease geometries       : "
        f"{valid_geometry}"
    )

    print(
        f"  Invalid lease geometries     : "
        f"{invalid_geometry}"
    )

    print(
        f"  Wrong lease SRID             : "
        f"{wrong_srid}"
    )

    print(
        f"  Geometry types               : "
        f"{geometry_types}"
    )

    print(
        f"  Multi-polygon mine codes     : "
        f"{multi_polygon_mine_count}"
    )

    print(
        f"  Maximum polygons per mine    : "
        f"{maximum_polygons_per_mine}"
    )

    print(
        f"  Lease India-screen anomalies: "
        f"{india_lease_anomalies}"
    )

    failures = []

    if lease_count != EXPECTED_LEASE_ROWS:
        failures.append(
            f"lease rows={lease_count}"
        )

    if unique_mine_codes != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"unique mine_codes={unique_mine_codes}"
        )

    if lease_facility_count != EXPECTED_UNIQUE_MINE_CODES:
        failures.append(
            f"lease-linked facilities={lease_facility_count}"
        )

    if orphan_leases != 0:
        failures.append(
            f"orphan leases={orphan_leases}"
        )

    if missing_geometry != 0:
        failures.append(
            f"missing lease geometry={missing_geometry}"
        )

    if valid_geometry != EXPECTED_LEASE_ROWS:
        failures.append(
            f"valid lease geometries={valid_geometry}"
        )

    if invalid_geometry != 0:
        failures.append(
            f"invalid lease geometries={invalid_geometry}"
        )

    if wrong_srid != 0:
        failures.append(
            f"wrong lease SRID={wrong_srid}"
        )

    if india_lease_anomalies != 0:
        failures.append(
            f"lease India-screen anomalies={india_lease_anomalies}"
        )

    return (
        failures,
        multi_polygon_mine_count,
        maximum_polygons_per_mine,
        geometry_types,
    )


# ============================================================
# Facility -> lease relationship
# ============================================================

def validate_facility_lease_relationship(conn):

    print(
        "\n[6/10] Validating Mining facility -> lease relationship..."
    )

    with conn.cursor() as cur:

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
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM core.mining_leases ml
                  WHERE ml.facility_id = f.facility_id
                    AND ml.source_name = %s
                    AND ml.source_dataset = %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        facilities_without_leases = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.mining_leases ml
            LEFT JOIN core.facilities f
              ON f.facility_id = ml.facility_id
            WHERE ml.source_name = %s
              AND ml.source_dataset = %s
              AND (
                  f.facility_id IS NULL
                  OR f.facility_level <> 'MINE'
              );
            """,
            (
                LEASE_SOURCE,
                LEASE_DATASET,
            ),
        )

        invalid_facility_links = int(
            cur.fetchone()[0]
        )

    print(
        f"  Mining facilities without leases : "
        f"{facilities_without_leases}"
    )

    print(
        f"  Invalid lease -> facility links  : "
        f"{invalid_facility_links}"
    )

    failures = []

    if facilities_without_leases != 0:
        failures.append(
            f"facilities without leases={facilities_without_leases}"
        )

    if invalid_facility_links != 0:
        failures.append(
            f"invalid lease facility links={invalid_facility_links}"
        )

    return failures


# ============================================================
# Facility geometry layer + indexes
# ============================================================

def validate_facility_geometry_table(conn):

    print(
        "\n[7/10] Checking Mining facility geometry layer..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facility_geometries fg
            WHERE fg.is_current = TRUE
              AND EXISTS (
                  SELECT 1
                  FROM core.facility_sources fs
                  WHERE fs.facility_id = fg.facility_id
                    AND fs.source_name = %s
                    AND fs.dataset_name = %s
              );
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        current_geometry_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM pg_indexes
            WHERE schemaname = 'core'
              AND tablename = 'mining_leases'
              AND indexdef ILIKE '%%USING gist%%';
            """
        )

        lease_gist_index_count = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM pg_indexes
            WHERE schemaname = 'core'
              AND tablename = 'facility_coordinates'
              AND indexdef ILIKE '%%USING gist%%';
            """
        )

        coordinate_gist_index_count = int(
            cur.fetchone()[0]
        )

    print(
        f"  Current Mining facility geometries : "
        f"{current_geometry_count}"
    )

    print(
        f"  Mining lease GIST indexes          : "
        f"{lease_gist_index_count}"
    )

    print(
        f"  Facility-coordinate GIST indexes   : "
        f"{coordinate_gist_index_count}"
    )

    warnings = []

    # Lease polygons are the Mining facility spatial footprint.
    if current_geometry_count == 0:

        warnings.append(
            "No current Mining rows in core.facility_geometries; "
            "lease polygons are the available Mining spatial footprint."
        )

    if lease_gist_index_count == 0:

        warnings.append(
            "No GIST index detected on core.mining_leases."
        )

    if coordinate_gist_index_count == 0:

        warnings.append(
            "No GIST index detected on core.facility_coordinates."
        )

    return warnings


# ============================================================
# Company linkage
# ============================================================

def validate_company_links(conn):

    print(
        "\n[8/10] Validating Mining company relationships..."
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_sources fs
              ON fs.facility_id = f.facility_id
            LEFT JOIN core.companies c
              ON c.company_id = f.company_id
            WHERE fs.source_name = %s
              AND fs.dataset_name = %s
              AND f.company_id IS NOT NULL
              AND c.company_id IS NULL;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        broken_company_links = int(
            cur.fetchone()[0]
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM core.facilities f
            JOIN core.facility_sources fs
              ON fs.facility_id = f.facility_id
            WHERE fs.source_name = %s
              AND fs.dataset_name = %s
              AND f.company_id IS NULL;
            """,
            (
                NGDR_SOURCE,
                NGDR_DATASET,
            ),
        )

        facilities_without_company = int(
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

    warnings = []

    if facilities_without_company != 0:

        warnings.append(
            f"{facilities_without_company} Mining facilities "
            "have no company_id."
        )

    failures = []

    if broken_company_links != 0:

        failures.append(
            f"broken company links={broken_company_links}"
        )

    return (
        failures,
        warnings,
    )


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
                EXPECTED_FACILITIES
                + EXPECTED_LEASE_ROWS,
                EXPECTED_FACILITIES
                + EXPECTED_LEASE_ROWS,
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
                EXPECTED_FACILITIES
                + EXPECTED_LEASE_ROWS,
                EXPECTED_FACILITIES
                + EXPECTED_LEASE_ROWS,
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
        # 2. Facilities
        # ----------------------------------------------------

        all_failures.extend(
            validate_mining_facilities(conn)
        )

        # ----------------------------------------------------
        # 3. Coordinates
        # ----------------------------------------------------

        (
            coordinate_failures,
            duplicate_coordinate_groups,
        ) = validate_coordinates(conn)

        all_failures.extend(
            coordinate_failures
        )

        if duplicate_coordinate_groups > 0:

            warnings.append(
                f"{duplicate_coordinate_groups} duplicate "
                "current Mining coordinate groups detected."
            )

        # ----------------------------------------------------
        # 4. Supporting tables
        # ----------------------------------------------------

        all_failures.extend(
            validate_supporting_tables(conn)
        )

        # ----------------------------------------------------
        # 5. Leases
        # ----------------------------------------------------

        (
            lease_failures,
            multi_polygon_mine_count,
            maximum_polygons_per_mine,
            geometry_types,
        ) = validate_leases(conn)

        all_failures.extend(
            lease_failures
        )

        # Multiple lease polygons are expected.
        if multi_polygon_mine_count > 0:

            warnings.append(
                f"{multi_polygon_mine_count} Mining mine_codes "
                "have multiple lease geometry rows; these are "
                "preserved intentionally."
            )

        # ----------------------------------------------------
        # 6. Facility -> lease relationship
        # ----------------------------------------------------

        all_failures.extend(
            validate_facility_lease_relationship(
                conn
            )
        )

        # ----------------------------------------------------
        # 7. Facility geometry / spatial indexes
        # ----------------------------------------------------

        warnings.extend(
            validate_facility_geometry_table(
                conn
            )
        )

        # ----------------------------------------------------
        # 8. Company relationships
        # ----------------------------------------------------

        (
            company_failures,
            company_warnings,
        ) = validate_company_links(
            conn
        )

        all_failures.extend(
            company_failures
        )

        warnings.extend(
            company_warnings
        )

        # ----------------------------------------------------
        # Final validation
        # ----------------------------------------------------

        if all_failures:

            print(
                "\nMINING CORE GIS VALIDATION FAILED"
            )

            print(
                "---------------------------------------"
            )

            print(
                f"Failure count: {len(all_failures)}"
            )

            for failure in all_failures:

                print(
                    f"  - {failure}"
                )

            raise RuntimeError(
                "Mining CORE GIS validation failed."
            )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
        )

        print(
            "\n[10/10] MINING CORE GIS VALIDATION SUCCESS"
        )

        print(
            "---------------------------------------------"
        )

        print(
            f"Mining facilities              : "
            f"{EXPECTED_FACILITIES}"
        )

        print(
            f"Current coordinates            : "
            f"{EXPECTED_COORDINATES}"
        )

        print(
            f"Mining detail rows             : "
            f"{EXPECTED_DETAILS}"
        )

        print(
            f"Lease rows                     : "
            f"{EXPECTED_LEASE_ROWS}"
        )

        print(
            f"Unique lease mine_codes        : "
            f"{EXPECTED_UNIQUE_MINE_CODES}"
        )

        print(
            f"Multi-polygon mine codes       : "
            f"{multi_polygon_mine_count}"
        )

        print(
            f"Maximum polygons per mine      : "
            f"{maximum_polygons_per_mine}"
        )

        print(
            f"Lease geometry types           : "
            f"{geometry_types}"
        )

        if warnings:

            print(
                "\nWarnings:"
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
            f"\nPipeline Run ID                : "
            f"{pipeline_run_id}"
        )

        print(
            "\nMining CORE is ready for the "
            "unified spatial / FIRMS stage."
        )

    except Exception as exc:

        print(
            "\nMINING CORE GIS VALIDATION FAILED"
        )

        print(
            "---------------------------------------"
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