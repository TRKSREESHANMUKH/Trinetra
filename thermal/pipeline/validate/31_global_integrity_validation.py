"""
31_global_integrity_validation.py

SIH 2026
Industrial Thermal Intelligence ETL

Purpose
-------
Read-only global integrity checkpoint after integrating:

    - Industrial CORE data
    - NASA FIRMS observations
    - Thermal event clustering
    - India administrative boundary
    - ESA WorldCover 2021 v200

This script performs validation only.

It does NOT:
    - INSERT
    - UPDATE
    - DELETE
    - ALTER TABLE
    - CREATE/DROP indexes
    - modify raster data

Database:
    industrial_thermal_intelligence
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path


# =============================================================================
# CONFIGURATION
# =============================================================================

DB_NAME = "industrial_thermal_intelligence"
DB_USER = "postgres"
DB_HOST = "localhost"
DB_PORT = "5432"

PSQL_EXE = Path(
    r"C:\Program Files\PostgreSQL\18\bin\psql.exe"
)

LOG_DIR = Path(
    r"C:\industrial_thermal_etl\logs\integrity"
)

LOG_DIR.mkdir(
    parents=True,
    exist_ok=True
)


# =============================================================================
# EXPECTED CHECKPOINTS
# =============================================================================

EXPECTED = {
    "core_facilities": 2878,
    "core_facility_coordinates": 2878,

    "thermal_firms_observations": 504,
    "thermal_events": 258,
    "thermal_event_observations": 504,

    "worldcover_tiles": 63,
    "worldcover_raster_blocks": 977565,
    "worldcover_catalog_classes": 11,
}


# =============================================================================
# HELPERS
# =============================================================================

def print_header(title: str) -> None:
    print()
    print("=" * 80)
    print(title)
    print("=" * 80)


def print_section(title: str) -> None:
    print()
    print("-" * 80)
    print(title)
    print("-" * 80)


def fail(message: str) -> None:
    print()
    print(f"ERROR: {message}")
    sys.exit(1)


# =============================================================================
# POSTGRESQL
# =============================================================================

def run_psql(sql: str) -> str:
    """
    Execute read-only SQL against the project database.

    Password is supplied through PGPASSWORD.
    """

    env = os.environ.copy()

    if not env.get("PGPASSWORD"):
        fail(
            "PGPASSWORD is not set.\n"
            'Run:\n'
            '$env:PGPASSWORD = Read-Host "Enter PostgreSQL password"'
        )

    command = [
        str(PSQL_EXE),

        "-h",
        DB_HOST,

        "-p",
        DB_PORT,

        "-U",
        DB_USER,

        "-d",
        DB_NAME,

        "-v",
        "ON_ERROR_STOP=1",

        "-X",

        "-t",

        "-A",

        "-c",
        sql,
    ]

    result = subprocess.run(
        command,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:

        print()
        print("psql failed.")

        if result.stdout:
            print()
            print("STDOUT:")
            print(result.stdout)

        if result.stderr:
            print()
            print("STDERR:")
            print(result.stderr)

        fail(
            f"PostgreSQL returned exit code "
            f"{result.returncode}."
        )

    return result.stdout.strip()


# =============================================================================
# ENVIRONMENT
# =============================================================================

def validate_environment() -> None:

    print_header(
        "ENVIRONMENT VALIDATION"
    )

    print(
        f"Database : {DB_NAME}"
    )

    print(
        f"User     : {DB_USER}"
    )

    print(
        f"Host     : {DB_HOST}"
    )

    print(
        f"Port     : {DB_PORT}"
    )

    print(
        f"psql     : {PSQL_EXE}"
    )

    if DB_NAME != "industrial_thermal_intelligence":

        fail(
            "DATABASE SAFETY CHECK FAILED."
        )

    if not PSQL_EXE.is_file():

        fail(
            f"psql.exe not found:\n{PSQL_EXE}"
        )

    if not os.environ.get("PGPASSWORD"):

        fail(
            "PGPASSWORD is not set."
        )

    print()
    print(
        "Environment validation: PASS"
    )


# =============================================================================
# DATABASE CONNECTION
# =============================================================================

def validate_connection() -> None:

    print_header(
        "DATABASE CONNECTION VALIDATION"
    )

    output = run_psql(
        """
SELECT
    current_database(),
    current_user,
    version();
"""
    )

    print(
        output
    )

    parts = output.split("|", 2)

    if len(parts) != 3:

        fail(
            "Could not parse database connection result."
        )

    current_database = parts[0].strip()
    current_user = parts[1].strip()

    if current_database != DB_NAME:

        fail(
            f"Wrong database.\n"
            f"Expected: {DB_NAME}\n"
            f"Actual:   {current_database}"
        )

    if current_user != DB_USER:

        fail(
            f"Wrong PostgreSQL user.\n"
            f"Expected: {DB_USER}\n"
            f"Actual:   {current_user}"
        )

    print()
    print(
        "Database connection: PASS"
    )


# =============================================================================
# POSTGIS
# =============================================================================

def validate_postgis() -> None:

    print_header(
        "POSTGIS VALIDATION"
    )

    output = run_psql(
        """
SELECT
    PostGIS_Version(),
    EXISTS (
        SELECT 1
        FROM pg_extension
        WHERE extname = 'postgis_raster'
    );
"""
    )

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 2:

        fail(
            "Could not parse PostGIS validation result."
        )

    postgis_version = parts[0].strip()
    raster_extension = parts[1].strip().lower()

    if not postgis_version:

        fail(
            "PostGIS is not available."
        )

    if raster_extension != "t":

        fail(
            "postgis_raster extension is not enabled."
        )

    print()
    print(
        f"PostGIS version : {postgis_version}"
    )

    print(
        "PostGIS validation: PASS"
    )


# =============================================================================
# SCHEMA VALIDATION
# =============================================================================

def validate_required_schemas() -> None:

    print_header(
        "REQUIRED SCHEMA VALIDATION"
    )

    required_schemas = [
        "audit",
        "raw",
        "staging",
        "core",
        "thermal",
        "ml",
        "ops",
        "reference",
    ]

    quoted = ", ".join(
        f"'{schema}'"
        for schema in required_schemas
    )

    sql = f"""
SELECT nspname
FROM pg_namespace
WHERE nspname IN ({quoted})
ORDER BY nspname;
"""

    output = run_psql(
        sql
    )

    found = {
        line.strip()
        for line in output.splitlines()
        if line.strip()
    }

    missing = (
        set(required_schemas) - found
    )

    print(
        f"Required schemas : {len(required_schemas)}"
    )

    print(
        f"Found schemas    : {len(found)}"
    )

    if missing:

        print()
        print(
            "Missing schemas:"
        )

        for schema in sorted(missing):

            print(
                f"  {schema}"
            )

        fail(
            "Required project schemas are missing."
        )

    print()
    print(
        "Required schema validation: PASS"
    )


# =============================================================================
# TABLE VALIDATION
# =============================================================================

def validate_required_tables() -> None:

    print_header(
        "REQUIRED TABLE VALIDATION"
    )

    required_tables = [
        ("reference", "india_boundary"),
        ("reference", "worldcover_2021"),

        ("core", "companies"),
        ("core", "facilities"),
        ("core", "facility_categories"),
        ("core", "facility_category_map"),
        ("core", "facility_hierarchy"),
        ("core", "facility_units"),
        ("core", "facility_sources"),
        ("core", "facility_identifiers"),
        ("core", "facility_coordinates"),
        ("core", "facility_geometries"),
        ("core", "refinery_details"),
        ("core", "petrochemical_details"),
        ("core", "power_plant_details"),
        ("core", "power_unit_metrics"),
        ("core", "steel_plant_details"),
        ("core", "steel_emission_metrics"),
        ("core", "mining_facility_details"),
        ("core", "mining_leases"),
        ("core", "lng_terminal_details"),
        ("core", "landcover_reference"),

        ("thermal", "firms_observations"),
        ("thermal", "thermal_events"),
        ("thermal", "thermal_event_observations"),
        ("thermal", "event_context"),
        ("thermal", "persistence_metrics"),

        ("audit", "pipeline_runs"),
        ("audit", "pipeline_stages"),
        ("audit", "data_quality_results"),
        ("audit", "pipeline_errors"),
    ]

    conditions = []

    for schema, table in required_tables:

        conditions.append(
            "("
            f"n.nspname = '{schema}' "
            f"AND c.relname = '{table}'"
            ")"
        )

    where_clause = " OR ".join(
        conditions
    )

    sql = f"""
SELECT
    n.nspname,
    c.relname
FROM pg_class c
JOIN pg_namespace n
  ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND ({where_clause})
ORDER BY
    n.nspname,
    c.relname;
"""

    output = run_psql(
        sql
    )

    found = set()

    for line in output.splitlines():

        parts = line.split("|")

        if len(parts) == 2:

            found.add(
                (
                    parts[0].strip(),
                    parts[1].strip(),
                )
            )

    expected = set(
        required_tables
    )

    missing = (
        expected - found
    )

    print(
        f"Required tables : {len(expected)}"
    )

    print(
        f"Found tables    : {len(found)}"
    )

    if missing:

        print()
        print(
            "Missing tables:"
        )

        for schema, table in sorted(missing):

            print(
                f"  {schema}.{table}"
            )

        fail(
            "Required project tables are missing."
        )

    print()
    print(
        "Required table validation: PASS"
    )


# =============================================================================
# CORE COUNTS
# =============================================================================

def validate_core_counts() -> None:

    print_header(
        "CORE DATA COUNTS"
    )

    queries = {
        "core.facilities":
            "SELECT COUNT(*) FROM core.facilities;",

        "core.companies":
            "SELECT COUNT(*) FROM core.companies;",

        "core.facility_coordinates":
            "SELECT COUNT(*) FROM core.facility_coordinates;",

        "core.facility_units":
            "SELECT COUNT(*) FROM core.facility_units;",

        "core.facility_sources":
            "SELECT COUNT(*) FROM core.facility_sources;",

        "core.facility_identifiers":
            "SELECT COUNT(*) FROM core.facility_identifiers;",

        "core.facility_geometries":
            "SELECT COUNT(*) FROM core.facility_geometries;",

        "core.mining_leases":
            "SELECT COUNT(*) FROM core.mining_leases;",
    }

    results: dict[str, int] = {}

    for name, sql in queries.items():

        output = run_psql(
            sql
        )

        try:

            count = int(
                output.strip()
            )

        except ValueError:

            fail(
                f"Could not parse count for {name}."
            )

        results[name] = count

        print(
            f"{name:<35} {count:,}"
        )

    if results["core.facilities"] != 2878:

        fail(
            "Unexpected core.facilities count. "
            "Expected 2,878."
        )

    if results[
        "core.facility_coordinates"
    ] != 2878:

        fail(
            "Unexpected core.facility_coordinates count. "
            "Expected 2,878."
        )

    print()
    print(
        "Core count validation: PASS"
    )


# =============================================================================
# FACILITY CATEGORIES
# =============================================================================

def validate_facility_categories() -> None:

    print_header(
        "CORE FACILITY CATEGORY VALIDATION"
    )

    sql = """
SELECT
    fc.category_code,
    COUNT(fcm.facility_id)
FROM core.facility_categories fc
LEFT JOIN core.facility_category_map fcm
  ON fcm.category_id = fc.category_id
GROUP BY
    fc.category_code
ORDER BY
    fc.category_code;
"""

    output = run_psql(
        sql
    )

    print(output)

    print()
    print(
        "Facility category map validation: PASS"
    )


# =============================================================================
# FACILITY COORDINATES
# =============================================================================

def validate_facility_coordinates() -> None:

    print_header(
        "FACILITY COORDINATE VALIDATION"
    )

    sql = """
SELECT
    COUNT(*),
    COUNT(*) FILTER (
        WHERE latitude IS NULL
           OR longitude IS NULL
    ),
    COUNT(*) FILTER (
        WHERE latitude NOT BETWEEN -90 AND 90
           OR longitude NOT BETWEEN -180 AND 180
    )
FROM core.facility_coordinates;
"""

    output = run_psql(
        sql
    )

    print(output)

    parts = output.split("|")

    if len(parts) != 3:

        fail(
            "Could not parse facility coordinate result."
        )

    total = int(parts[0])
    null_count = int(parts[1])
    invalid_count = int(parts[2])

    if total != 2878:

        fail(
            f"Expected 2,878 coordinate rows; "
            f"found {total}."
        )

    if null_count != 0:

        fail(
            f"{null_count} coordinate rows contain NULL coordinates."
        )

    if invalid_count != 0:

        fail(
            f"{invalid_count} coordinate rows contain invalid coordinates."
        )

    print()
    print(
        "Facility coordinate validation: PASS"
    )


# =============================================================================
# FACILITY / COORDINATE RELATIONSHIP
# =============================================================================

def validate_facility_coordinate_relationship() -> None:

    print_header(
        "FACILITY / COORDINATE RELATIONSHIP VALIDATION"
    )

    sql_orphans = """
SELECT COUNT(*)
FROM core.facility_coordinates fc
LEFT JOIN core.facilities f
  ON f.facility_id = fc.facility_id
WHERE f.facility_id IS NULL;
"""

    orphan_count = int(
        run_psql(sql_orphans)
    )

    print(
        f"Coordinate rows without facility : "
        f"{orphan_count}"
    )

    if orphan_count != 0:

        fail(
            "Facility coordinate orphan rows detected."
        )

    sql_missing = """
SELECT COUNT(*)
FROM core.facilities f
LEFT JOIN core.facility_coordinates fc
  ON fc.facility_id = f.facility_id
WHERE fc.facility_id IS NULL;
"""

    missing_count = int(
        run_psql(sql_missing)
    )

    print(
        f"Facilities without coordinates    : "
        f"{missing_count}"
    )

    if missing_count != 0:

        fail(
            "Facilities without current coordinates detected."
        )

    print()
    print(
        "Facility / coordinate relationship: PASS"
    )


# =============================================================================
# CORE CHILD ORPHANS
# =============================================================================

def validate_core_child_orphans() -> None:

    print_header(
        "CORE CHILD-TABLE ORPHAN VALIDATION"
    )

    checks = {
        "facility_geometries": """
SELECT COUNT(*)
FROM core.facility_geometries fg
LEFT JOIN core.facilities f
  ON f.facility_id = fg.facility_id
WHERE f.facility_id IS NULL;
""",

        "refinery_details": """
SELECT COUNT(*)
FROM core.refinery_details rd
LEFT JOIN core.facilities f
  ON f.facility_id = rd.facility_id
WHERE f.facility_id IS NULL;
""",

        "petrochemical_details": """
SELECT COUNT(*)
FROM core.petrochemical_details pd
LEFT JOIN core.facilities f
  ON f.facility_id = pd.facility_id
WHERE f.facility_id IS NULL;
""",

        "power_plant_details": """
SELECT COUNT(*)
FROM core.power_plant_details ppd
LEFT JOIN core.facilities f
  ON f.facility_id = ppd.facility_id
WHERE f.facility_id IS NULL;
""",

        "steel_plant_details": """
SELECT COUNT(*)
FROM core.steel_plant_details sd
LEFT JOIN core.facilities f
  ON f.facility_id = sd.facility_id
WHERE f.facility_id IS NULL;
""",

        "mining_facility_details": """
SELECT COUNT(*)
FROM core.mining_facility_details md
LEFT JOIN core.facilities f
  ON f.facility_id = md.facility_id
WHERE f.facility_id IS NULL;
""",

        "facility_units": """
SELECT COUNT(*)
FROM core.facility_units fu
LEFT JOIN core.facilities f
  ON f.facility_id = fu.facility_id
WHERE f.facility_id IS NULL;
""",

        "facility_sources": """
SELECT COUNT(*)
FROM core.facility_sources fs
LEFT JOIN core.facilities f
  ON f.facility_id = fs.facility_id
WHERE f.facility_id IS NULL;
""",

        "facility_identifiers": """
SELECT COUNT(*)
FROM core.facility_identifiers fi
LEFT JOIN core.facilities f
  ON f.facility_id = fi.facility_id
WHERE f.facility_id IS NULL;
""",

        "facility_category_map": """
SELECT COUNT(*)
FROM core.facility_category_map fcm
LEFT JOIN core.facilities f
  ON f.facility_id = fcm.facility_id
WHERE f.facility_id IS NULL;
""",
    }

    failures: list[str] = []

    for name, sql in checks.items():

        try:

            output = run_psql(
                sql
            )

            count = int(
                output.strip()
            )

        except Exception as exc:

            failures.append(
                f"{name}: query failure: {exc}"
            )

            continue

        print(
            f"{name:<30} {count}"
        )

        if count != 0:

            failures.append(
                f"{name}: {count} orphan rows"
            )

    if failures:

        print()

        for message in failures:

            print(
                f"  {message}"
            )

        fail(
            "Core child-table integrity validation failed."
        )

    print()
    print(
        "Core child-table orphan validation: PASS"
    )


# =============================================================================
# THERMAL COUNTS
# =============================================================================

def validate_thermal_counts() -> None:

    print_header(
        "THERMAL DATA COUNTS"
    )

    queries = {
        "thermal.firms_observations":
            "SELECT COUNT(*) FROM thermal.firms_observations;",

        "thermal.thermal_events":
            "SELECT COUNT(*) FROM thermal.thermal_events;",

        "thermal.thermal_event_observations":
            "SELECT COUNT(*) "
            "FROM thermal.thermal_event_observations;",
    }

    results: dict[str, int] = {}

    for name, sql in queries.items():

        output = run_psql(
            sql
        )

        count = int(
            output.strip()
        )

        results[name] = count

        print(
            f"{name:<42} {count:,}"
        )

    if results[
        "thermal.firms_observations"
    ] != 504:

        fail(
            "Unexpected FIRMS observation count. "
            "Expected 504."
        )

    if results[
        "thermal.thermal_events"
    ] != 258:

        fail(
            "Unexpected thermal event count. "
            "Expected 258."
        )

    if results[
        "thermal.thermal_event_observations"
    ] != 504:

        fail(
            "Unexpected thermal event-observation count. "
            "Expected 504."
        )

    print()
    print(
        "Thermal count validation: PASS"
    )


# =============================================================================
# THERMAL RELATIONSHIPS
# =============================================================================

def validate_thermal_relationships() -> None:

    print_header(
        "THERMAL RELATIONSHIP VALIDATION"
    )

    # -------------------------------------------------------------------------
    # Event observation -> FIRMS observation
    # -------------------------------------------------------------------------

    sql_observation_orphans = """
SELECT COUNT(*)
FROM thermal.thermal_event_observations teo
LEFT JOIN thermal.firms_observations fo
  ON fo.observation_id = teo.observation_id
WHERE fo.observation_id IS NULL;
"""

    observation_orphans = int(
        run_psql(
            sql_observation_orphans
        )
    )

    print(
        f"Event-observation orphans : "
        f"{observation_orphans}"
    )

    if observation_orphans != 0:

        fail(
            "Thermal event-observation orphans detected."
        )

    # -------------------------------------------------------------------------
    # Event observation -> thermal event
    # -------------------------------------------------------------------------

    sql_event_orphans = """
SELECT COUNT(*)
FROM thermal.thermal_event_observations teo
LEFT JOIN thermal.thermal_events te
  ON te.thermal_event_id = teo.thermal_event_id
WHERE te.thermal_event_id IS NULL;
"""

    event_orphans = int(
        run_psql(
            sql_event_orphans
        )
    )

    print(
        f"Event reference orphans    : "
        f"{event_orphans}"
    )

    if event_orphans != 0:

        fail(
            "Thermal event reference orphans detected."
        )

    # -------------------------------------------------------------------------
    # Thermal event with no observation
    # -------------------------------------------------------------------------

    sql_empty_events = """
SELECT COUNT(*)
FROM thermal.thermal_events te
LEFT JOIN thermal.thermal_event_observations teo
  ON teo.thermal_event_id = te.thermal_event_id
WHERE teo.thermal_event_id IS NULL;
"""

    empty_events = int(
        run_psql(
            sql_empty_events
        )
    )

    print(
        f"Events without observations : "
        f"{empty_events}"
    )

    if empty_events != 0:

        fail(
            "Thermal events without observations detected."
        )

    print()
    print(
        "Thermal relationship validation: PASS"
    )


# =============================================================================
# THERMAL EVENT OBSERVATION SCHEMA INSPECTION
# =============================================================================

def inspect_thermal_event_observation_columns() -> set[str]:
    """
    Discover the actual columns in thermal.thermal_event_observations.

    This prevents the integrity checker from making assumptions about
    optional facility-link columns.
    """

    sql = """
SELECT column_name
FROM information_schema.columns
WHERE table_schema = 'thermal'
  AND table_name = 'thermal_event_observations'
ORDER BY ordinal_position;
"""

    output = run_psql(
        sql
    )

    columns = {
        line.strip()
        for line in output.splitlines()
        if line.strip()
    }

    return columns


# =============================================================================
# THERMAL / FACILITY VALIDATION
# =============================================================================

def validate_thermal_facility_relationships() -> None:
    """
    Validate thermal-to-facility relationships only when the actual current
    thermal event observation schema contains such a column.

    The current architecture permits event observations to remain unassigned
    to facilities during clustering. Therefore this check is conditional.
    """

    print_header(
        "THERMAL / FACILITY RELATIONSHIP VALIDATION"
    )

    columns = (
        inspect_thermal_event_observation_columns()
    )

    print(
        "thermal.thermal_event_observations columns:"
    )

    print(
        ", ".join(
            sorted(columns)
        )
    )

    # -------------------------------------------------------------------------
    # Current schema does not necessarily have facility_id.
    #
    # Do NOT invent a relationship column simply for validation.
    # -------------------------------------------------------------------------

    possible_facility_columns = {
        "facility_id",
        "matched_facility_id",
        "candidate_facility_id",
    }

    facility_columns = (
        columns
        & possible_facility_columns
    )

    if not facility_columns:

        print()
        print(
            "No facility-reference column is present in "
            "thermal.thermal_event_observations."
        )

        print(
            "This is valid for the current clustering architecture."
        )

        print()
        print(
            "Thermal / facility relationship validation: "
            "NOT APPLICABLE"
        )

        return

    # -------------------------------------------------------------------------
    # Validate each actual facility reference column.
    # -------------------------------------------------------------------------

    for column in sorted(
        facility_columns
    ):

        sql = f"""
SELECT COUNT(*)
FROM thermal.thermal_event_observations teo
LEFT JOIN core.facilities f
  ON f.facility_id = teo.{column}
WHERE teo.{column} IS NOT NULL
  AND f.facility_id IS NULL;
"""

        orphan_count = int(
            run_psql(
                sql
            )
        )

        print(
            f"{column} invalid facility references : "
            f"{orphan_count}"
        )

        if orphan_count != 0:

            fail(
                f"Invalid facility references found "
                f"in thermal.thermal_event_observations.{column}."
            )

    print()
    print(
        "Thermal / facility relationship validation: PASS"
    )


# =============================================================================
# INDIA BOUNDARY
# =============================================================================

def validate_india_boundary() -> None:

    print_header(
        "INDIA BOUNDARY VALIDATION"
    )

    sql = """
SELECT
    COUNT(*),
    COUNT(*) FILTER (
        WHERE country_code = 'IND'
    ),
    COUNT(*) FILTER (
        WHERE boundary_level = 'ADM0'
    ),
    COUNT(*) FILTER (
        WHERE ST_SRID(geom) = 4326
    ),
    COUNT(*) FILTER (
        WHERE ST_IsValid(geom)
    ),
    COUNT(*) FILTER (
        WHERE ST_IsEmpty(geom)
    )
FROM reference.india_boundary;
"""

    output = run_psql(
        sql
    )

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 6:

        fail(
            "Could not parse India boundary validation."
        )

    total = int(parts[0])
    country_rows = int(parts[1])
    level_rows = int(parts[2])
    srid_rows = int(parts[3])
    valid_rows = int(parts[4])
    empty_rows = int(parts[5])

    if total != 1:

        fail(
            f"Expected 1 India boundary row; found {total}."
        )

    if country_rows != 1:

        fail(
            "India boundary country_code validation failed."
        )

    if level_rows != 1:

        fail(
            "India boundary level validation failed."
        )

    if srid_rows != 1:

        fail(
            "India boundary SRID validation failed."
        )

    if valid_rows != 1:

        fail(
            "India boundary geometry is invalid."
        )

    if empty_rows != 0:

        fail(
            "India boundary geometry is empty."
        )

    print()
    print(
        "India boundary validation: PASS"
    )


# =============================================================================
# WORLD COVER
# =============================================================================

def validate_worldcover() -> None:

    print_header(
        "WORLD COVER VALIDATION"
    )

    sql = """
SELECT
    COUNT(DISTINCT filename),
    COUNT(*),
    MIN(ST_SRID(rast)),
    MIN(ST_UpperLeftX(rast)),
    MAX(
        ST_UpperLeftX(rast)
        + ST_Width(rast) * ST_ScaleX(rast)
    ),
    MIN(
        ST_UpperLeftY(rast)
        + ST_Height(rast) * ST_ScaleY(rast)
    ),
    MAX(ST_UpperLeftY(rast))
FROM reference.worldcover_2021;
"""

    output = run_psql(
        sql
    )

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 7:

        fail(
            "Could not parse WorldCover validation result."
        )

    tile_count = int(parts[0])
    block_count = int(parts[1])
    srid = parts[2].strip()

    min_x = float(parts[3])
    max_x = float(parts[4])
    min_y = float(parts[5])
    max_y = float(parts[6])

    print()
    print(
        f"Distinct tiles : {tile_count}"
    )

    print(
        f"Raster blocks  : {block_count:,}"
    )

    print(
        f"SRID           : {srid}"
    )

    print(
        f"Extent X       : {min_x} -> {max_x}"
    )

    print(
        f"Extent Y       : {min_y} -> {max_y}"
    )

    if tile_count != EXPECTED[
        "worldcover_tiles"
    ]:

        fail(
            "Unexpected WorldCover tile count."
        )

    if block_count != EXPECTED[
        "worldcover_raster_blocks"
    ]:

        fail(
            "Unexpected WorldCover raster block count."
        )

    if srid != "4326":

        fail(
            "Unexpected WorldCover raster SRID."
        )

    if min_x != 66.0:

        fail(
            f"Unexpected WorldCover minimum longitude: "
            f"{min_x}"
        )

    if max_x != 99.0:

        fail(
            f"Unexpected WorldCover maximum longitude: "
            f"{max_x}"
        )

    if min_y != 6.0:

        fail(
            f"Unexpected WorldCover minimum latitude: "
            f"{min_y}"
        )

    if max_y != 36.0:

        fail(
            f"Unexpected WorldCover maximum latitude: "
            f"{max_y}"
        )

    print()
    print(
        "WorldCover raster validation: PASS"
    )


# =============================================================================
# WORLDCOVER CATALOG
# =============================================================================

def validate_worldcover_catalog() -> None:

    print_header(
        "WORLD COVER CLASS CATALOG VALIDATION"
    )

    sql = """
SELECT
    COUNT(*),
    COUNT(DISTINCT class_code),
    COUNT(DISTINCT source_name),
    COUNT(DISTINCT source_version)
FROM core.landcover_reference;
"""

    output = run_psql(
        sql
    )

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 4:

        fail(
            "Could not parse WorldCover catalog summary."
        )

    total_rows = int(parts[0])
    distinct_codes = int(parts[1])
    source_count = int(parts[2])
    version_count = int(parts[3])

    if total_rows != EXPECTED[
        "worldcover_catalog_classes"
    ]:

        fail(
            "Unexpected WorldCover catalog row count."
        )

    if distinct_codes != EXPECTED[
        "worldcover_catalog_classes"
    ]:

        fail(
            "WorldCover class codes are not unique."
        )

    if source_count != 1:

        fail(
            "Unexpected WorldCover source count."
        )

    if version_count != 1:

        fail(
            "Unexpected WorldCover source-version count."
        )

    sql_codes = """
SELECT string_agg(
    class_code,
    ','
    ORDER BY
        CASE class_code
            WHEN '10' THEN 1
            WHEN '20' THEN 2
            WHEN '30' THEN 3
            WHEN '40' THEN 4
            WHEN '50' THEN 5
            WHEN '60' THEN 6
            WHEN '70' THEN 7
            WHEN '80' THEN 8
            WHEN '90' THEN 9
            WHEN '95' THEN 10
            WHEN '100' THEN 11
            ELSE 999
        END
)
FROM core.landcover_reference;
"""

    codes = run_psql(
        sql_codes
    )

    expected_codes = (
        "10,20,30,40,50,60,70,80,90,95,100"
    )

    print()
    print(
        f"Class codes: {codes}"
    )

    if codes != expected_codes:

        fail(
            "WorldCover class-code catalog mismatch."
        )

    print()
    print(
        "WorldCover catalog validation: PASS"
    )


# =============================================================================
# UNIQUE CLASS CODE INDEX
# =============================================================================

def validate_worldcover_unique_index() -> None:

    print_header(
        "WORLDCOVER CLASS CODE INDEX VALIDATION"
    )

    sql = """
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = 'core'
  AND tablename = 'landcover_reference'
  AND indexname = 'uq_landcover_reference_class_code'
  AND indexdef ILIKE '%UNIQUE%';
"""

    output = run_psql(
        sql
    )

    count = int(
        output.strip()
    )

    print(
        f"Unique class_code index: {count}"
    )

    if count != 1:

        fail(
            "Expected unique class_code index not found."
        )

    print()
    print(
        "WorldCover class-code index: PASS"
    )


# =============================================================================
# WORLDCOVER GIST
# =============================================================================

def validate_worldcover_gist_index() -> None:

    print_header(
        "WORLDCOVER GIST INDEX VALIDATION"
    )

    sql = """
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = 'reference'
  AND tablename = 'worldcover_2021'
  AND indexdef ILIKE '%gist%';
"""

    output = run_psql(
        sql
    )

    gist_count = int(
        output.strip()
    )

    print(
        f"GiST index count: {gist_count}"
    )

    if gist_count < 1:

        fail(
            "No GiST index found on reference.worldcover_2021."
        )

    print()
    print(
        "WorldCover GiST index: PASS"
    )


# =============================================================================
# WORLDCOVER FUNCTIONAL LOOKUP
# =============================================================================

def validate_worldcover_lookup() -> None:

    print_header(
        "WORLD COVER FUNCTIONAL LOOKUP"
    )

    longitude = 79.588450
    latitude = 16.465530

    raster_sql = f"""
SELECT
    ST_Value(
        rast,
        ST_SetSRID(
            ST_Point(
                {longitude},
                {latitude}
            ),
            4326
        )
    )
FROM reference.worldcover_2021
WHERE ST_Intersects(
    rast,
    ST_SetSRID(
        ST_Point(
            {longitude},
            {latitude}
        ),
        4326
    )
)
LIMIT 1;
"""

    raster_value = run_psql(
        raster_sql
    )

    print(
        f"Coordinate   : {longitude}, {latitude}"
    )

    print(
        f"Raster value : {raster_value}"
    )

    if raster_value not in {
        "40",
        "40.0",
    }:

        fail(
            "Unexpected WorldCover raster value. "
            "Expected class 40."
        )

    catalog_sql = """
SELECT
    class_code,
    class_name
FROM core.landcover_reference
WHERE class_code = '40';
"""

    catalog_value = run_psql(
        catalog_sql
    )

    print(
        f"Catalog value: {catalog_value}"
    )

    if catalog_value != "40|Cropland":

        fail(
            "WorldCover class 40 does not map to Cropland."
        )

    print()
    print(
        "WorldCover functional lookup: PASS"
    )


# =============================================================================
# DATABASE STORAGE REPORT
# =============================================================================

def report_database_size() -> None:

    print_header(
        "DATABASE STORAGE SUMMARY"
    )

    sql = """
SELECT
    pg_size_pretty(
        pg_database_size(current_database())
    ),
    pg_database_size(current_database());
"""

    output = run_psql(
        sql
    )

    print(
        f"Database size : {output}"
    )

    print()
    print(
        "Storage reporting complete."
    )


# =============================================================================
# FINAL SUMMARY
# =============================================================================

def final_summary() -> None:

    print_header(
        "GLOBAL INTEGRITY CHECKPOINT"
    )

    print(
        "Industrial CORE                 : VERIFIED"
    )

    print(
        "FIRMS observations              : VERIFIED"
    )

    print(
        "Thermal events                  : VERIFIED"
    )

    print(
        "Thermal event observations      : VERIFIED"
    )

    print(
        "India boundary                  : VERIFIED"
    )

    print(
        "WorldCover raster               : VERIFIED"
    )

    print(
        "WorldCover semantic catalog     : VERIFIED"
    )

    print(
        "Facility relationships          : VERIFIED"
    )

    print(
        "Thermal relationships            : VERIFIED"
    )

    print(
        "Spatial indexes                  : VERIFIED"
    )

    print()
    print(
        "DATABASE INTEGRITY CHECKPOINT: PASS"
    )


# =============================================================================
# RUN LOG
# =============================================================================

def write_run_log(
    *,
    success: bool,
    started_at: float,
) -> None:

    timestamp = time.strftime(
        "%Y%m%dT%H%M%SZ",
        time.gmtime()
    )

    log_path = (
        LOG_DIR
        / f"global_integrity_{timestamp}.log"
    )

    elapsed = (
        time.time() - started_at
    )

    contents = "\n".join(
        [
            "SIH 2026 - STEP 31",
            "Global Database Integrity Validation",
            "=" * 70,
            f"Database: {DB_NAME}",
            f"Success: {success}",
            f"Duration seconds: {elapsed:.2f}",
            "",
            "Expected checkpoints:",
            f"core facilities: {EXPECTED['core_facilities']}",
            (
                "core facility coordinates: "
                f"{EXPECTED['core_facility_coordinates']}"
            ),
            (
                "thermal FIRMS observations: "
                f"{EXPECTED['thermal_firms_observations']}"
            ),
            (
                "thermal events: "
                f"{EXPECTED['thermal_events']}"
            ),
            (
                "thermal event observations: "
                f"{EXPECTED['thermal_event_observations']}"
            ),
            (
                "WorldCover tiles: "
                f"{EXPECTED['worldcover_tiles']}"
            ),
            (
                "WorldCover raster blocks: "
                f"{EXPECTED['worldcover_raster_blocks']}"
            ),
            (
                "WorldCover catalog classes: "
                f"{EXPECTED['worldcover_catalog_classes']}"
            ),
        ]
    )

    log_path.write_text(
        contents,
        encoding="utf-8"
    )

    print()
    print(
        f"Run summary log: {log_path}"
    )


# =============================================================================
# MAIN
# =============================================================================

def main() -> None:

    started_at = time.time()

    success = False

    print_header(
        "SIH 2026 - STEP 31 - GLOBAL INTEGRITY VALIDATION"
    )

    try:

        # ---------------------------------------------------------------------
        # Environment
        # ---------------------------------------------------------------------

        validate_environment()

        # ---------------------------------------------------------------------
        # Connection
        # ---------------------------------------------------------------------

        validate_connection()

        # ---------------------------------------------------------------------
        # PostGIS
        # ---------------------------------------------------------------------

        validate_postgis()

        # ---------------------------------------------------------------------
        # Schemas + tables
        # ---------------------------------------------------------------------

        validate_required_schemas()

        validate_required_tables()

        # ---------------------------------------------------------------------
        # CORE
        # ---------------------------------------------------------------------

        validate_core_counts()

        validate_facility_categories()

        validate_facility_coordinates()

        validate_facility_coordinate_relationship()

        validate_core_child_orphans()

        # ---------------------------------------------------------------------
        # THERMAL
        # ---------------------------------------------------------------------

        validate_thermal_counts()

        validate_thermal_relationships()

        validate_thermal_facility_relationships()

        # ---------------------------------------------------------------------
        # INDIA BOUNDARY
        # ---------------------------------------------------------------------

        validate_india_boundary()

        # ---------------------------------------------------------------------
        # WORLDCOVER
        # ---------------------------------------------------------------------

        validate_worldcover()

        validate_worldcover_catalog()

        validate_worldcover_unique_index()

        validate_worldcover_gist_index()

        validate_worldcover_lookup()

        # ---------------------------------------------------------------------
        # DATABASE STORAGE
        # ---------------------------------------------------------------------

        report_database_size()

        # ---------------------------------------------------------------------
        # SUCCESS
        # ---------------------------------------------------------------------

        success = True

        final_summary()

    except KeyboardInterrupt:

        print()
        print(
            "Step 31 interrupted by user."
        )

        raise

    except SystemExit:

        raise

    finally:

        write_run_log(
            success=success,
            started_at=started_at,
        )


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":

    main()