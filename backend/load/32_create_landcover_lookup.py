"""
32_create_landcover_lookup.py

SIH 2026
Industrial Thermal Intelligence ETL

Purpose
-------
Create and validate the reusable PostgreSQL/PostGIS function:

    core.get_landcover_at_coordinate(latitude, longitude)

Function behavior
-----------------
    latitude + longitude
            |
            v
    coordinate validation
            |
            v
    India boundary check
            |
            v
    WorldCover raster lookup
            |
            v
    EXACTLY ONE matching raster block
            |
       +----+----+
       |         |
      0          1
       |         |
    no result   ST_Value()
                 |
                 v
            class_code
                 |
                 v
        core.landcover_reference
                 |
                 v
       class_name + provenance

If more than one raster block matches the coordinate, the function raises
an exception instead of silently selecting the first row.

Important
---------
- Does not modify the WorldCover raster.
- Does not create another raster table.
- Does not create event-level land-cover records.
- Does not modify thermal events.
- Does not create one row per raster pixel.
- Keeps WorldCover as a permanent reference layer.
- Restricts successful lookups to India.
- Uses the existing PostGIS raster and India boundary.
- Does not use LIMIT 1 to hide multiple raster matches.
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
    r"C:\industrial_thermal_etl\logs\worldcover"
)

LOG_DIR.mkdir(
    parents=True,
    exist_ok=True
)


# =============================================================================
# DATABASE OBJECTS
# =============================================================================

FUNCTION_SCHEMA = "core"

FUNCTION_NAME = (
    "get_landcover_at_coordinate"
)

FUNCTION_SIGNATURE = (
    "core.get_landcover_at_coordinate("
    "double precision, double precision)"
)

RASTER_TABLE = (
    "reference.worldcover_2021"
)

BOUNDARY_TABLE = (
    "reference.india_boundary"
)

CATALOG_TABLE = (
    "core.landcover_reference"
)


# =============================================================================
# EXPECTED WORLDCOVER DATA
# =============================================================================

EXPECTED_TILE_COUNT = 63
EXPECTED_BLOCK_COUNT = 977565
EXPECTED_SRID = 4326
EXPECTED_MAX_BLOCK_WIDTH = 256
EXPECTED_MAX_BLOCK_HEIGHT = 256


# =============================================================================
# KNOWN FUNCTIONAL TEST
# =============================================================================

TEST_LATITUDE = 16.465530
TEST_LONGITUDE = 79.588450

EXPECTED_TEST_CLASS_CODE = "40"
EXPECTED_TEST_CLASS_NAME = "Cropland"
EXPECTED_TEST_SOURCE = "ESA_WORLDCOVER"
EXPECTED_TEST_VERSION = "2021_v200"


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
    Execute SQL against the project database.

    Password is read from PGPASSWORD.
    """

    env = os.environ.copy()

    if not env.get("PGPASSWORD"):

        fail(
            "PGPASSWORD is not set.\n\n"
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
# ENVIRONMENT VALIDATION
# =============================================================================

def validate_environment() -> None:

    print_header(
        "ENVIRONMENT VALIDATION"
    )

    print(
        f"Database : {DB_NAME}"
    )

    print(
        f"Function : {FUNCTION_SIGNATURE}"
    )

    print(
        f"Raster   : {RASTER_TABLE}"
    )

    print(
        f"Boundary : {BOUNDARY_TABLE}"
    )

    print(
        f"Catalog  : {CATALOG_TABLE}"
    )

    print(
        f"psql     : {PSQL_EXE}"
    )

    if DB_NAME != "industrial_thermal_intelligence":

        fail(
            "Database safety check failed."
        )

    if not PSQL_EXE.is_file():

        fail(
            f"psql.exe not found:\n"
            f"{PSQL_EXE}"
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
# DATABASE VALIDATION
# =============================================================================

def validate_database() -> None:

    print_header(
        "DATABASE VALIDATION"
    )

    sql = f"""
SELECT
    current_database(),
    current_user,

    EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE n.nspname = 'reference'
          AND c.relname = 'worldcover_2021'
    ),

    EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE n.nspname = 'reference'
          AND c.relname = 'india_boundary'
    ),

    EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE n.nspname = 'core'
          AND c.relname = 'landcover_reference'
    );
"""

    output = run_psql(sql)

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 5:

        fail(
            "Could not parse database validation result."
        )

    current_database = parts[0].strip()
    current_user = parts[1].strip()

    raster_exists = (
        parts[2].strip().lower()
    )

    boundary_exists = (
        parts[3].strip().lower()
    )

    catalog_exists = (
        parts[4].strip().lower()
    )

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

    if raster_exists != "t":

        fail(
            f"WorldCover raster table does not exist:\n"
            f"{RASTER_TABLE}"
        )

    if boundary_exists != "t":

        fail(
            f"India boundary table does not exist:\n"
            f"{BOUNDARY_TABLE}"
        )

    if catalog_exists != "t":

        fail(
            f"Land-cover catalog does not exist:\n"
            f"{CATALOG_TABLE}"
        )

    print()
    print(
        "Database validation: PASS"
    )


# =============================================================================
# WORLDCOVER DATA VALIDATION
# =============================================================================

def validate_worldcover_data() -> None:

    print_header(
        "WORLD COVER DATA VALIDATION"
    )

    sql = f"""
SELECT
    COUNT(DISTINCT filename),
    COUNT(*),
    MIN(ST_SRID(rast)),

    MIN(ST_Width(rast)),
    MAX(ST_Width(rast)),

    MIN(ST_Height(rast)),
    MAX(ST_Height(rast)),

    COUNT(*) FILTER (
        WHERE ST_Width(rast) <= 0
           OR ST_Width(rast) > {EXPECTED_MAX_BLOCK_WIDTH}
    ),

    COUNT(*) FILTER (
        WHERE ST_Height(rast) <= 0
           OR ST_Height(rast) > {EXPECTED_MAX_BLOCK_HEIGHT}
    )

FROM {RASTER_TABLE};
"""

    output = run_psql(sql)

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 9:

        fail(
            "Could not parse WorldCover data summary."
        )

    tile_count = int(parts[0])
    block_count = int(parts[1])
    srid = int(parts[2])

    min_width = int(parts[3])
    max_width = int(parts[4])

    min_height = int(parts[5])
    max_height = int(parts[6])

    invalid_width_blocks = int(parts[7])
    invalid_height_blocks = int(parts[8])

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
        f"Block width    : "
        f"{min_width} -> {max_width}"
    )

    print(
        f"Block height   : "
        f"{min_height} -> {max_height}"
    )

    print(
        f"Invalid widths  : "
        f"{invalid_width_blocks}"
    )

    print(
        f"Invalid heights : "
        f"{invalid_height_blocks}"
    )

    if tile_count != EXPECTED_TILE_COUNT:

        fail(
            f"Expected {EXPECTED_TILE_COUNT} WorldCover tiles, "
            f"found {tile_count}."
        )

    if block_count != EXPECTED_BLOCK_COUNT:

        fail(
            f"Expected {EXPECTED_BLOCK_COUNT:,} raster blocks, "
            f"found {block_count:,}."
        )

    if srid != EXPECTED_SRID:

        fail(
            f"Expected SRID {EXPECTED_SRID}, "
            f"found {srid}."
        )

    if invalid_width_blocks != 0:

        fail(
            "Some WorldCover raster blocks have invalid widths."
        )

    if invalid_height_blocks != 0:

        fail(
            "Some WorldCover raster blocks have invalid heights."
        )

    if max_width != EXPECTED_MAX_BLOCK_WIDTH:

        fail(
            f"Unexpected maximum block width: "
            f"{max_width}"
        )

    if max_height != EXPECTED_MAX_BLOCK_HEIGHT:

        fail(
            f"Unexpected maximum block height: "
            f"{max_height}"
        )

    print()
    print(
        "WorldCover data validation: PASS"
    )


# =============================================================================
# CATALOG VALIDATION
# =============================================================================

def validate_catalog() -> None:

    print_header(
        "LANDCOVER CATALOG VALIDATION"
    )

    sql = f"""
SELECT
    COUNT(*),
    COUNT(DISTINCT class_code)
FROM {CATALOG_TABLE};
"""

    output = run_psql(sql)

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 2:

        fail(
            "Could not parse land-cover catalog summary."
        )

    row_count = int(parts[0])
    distinct_codes = int(parts[1])

    print()
    print(
        f"Catalog rows         : {row_count}"
    )

    print(
        f"Distinct class codes : {distinct_codes}"
    )

    if row_count != 11:

        fail(
            f"Expected 11 catalog rows, "
            f"found {row_count}."
        )

    if distinct_codes != 11:

        fail(
            "WorldCover class codes are not unique."
        )

    print()
    print(
        "Land-cover catalog validation: PASS"
    )


# =============================================================================
# INDIA BOUNDARY VALIDATION
# =============================================================================

def validate_india_boundary() -> None:

    print_header(
        "INDIA BOUNDARY VALIDATION"
    )

    sql = f"""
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
        WHERE NOT ST_IsEmpty(geom)
    )

FROM {BOUNDARY_TABLE};
"""

    output = run_psql(sql)

    print(
        output
    )

    parts = output.split("|")

    if len(parts) != 6:

        fail(
            "Could not parse India boundary validation."
        )

    total = int(parts[0])
    country_count = int(parts[1])
    level_count = int(parts[2])
    srid_count = int(parts[3])
    valid_count = int(parts[4])
    nonempty_count = int(parts[5])

    if total != 1:

        fail(
            f"Expected 1 India boundary row, "
            f"found {total}."
        )

    if country_count != 1:

        fail(
            "India boundary country_code validation failed."
        )

    if level_count != 1:

        fail(
            "India boundary level validation failed."
        )

    if srid_count != 1:

        fail(
            "India boundary SRID validation failed."
        )

    if valid_count != 1:

        fail(
            "India boundary geometry is invalid."
        )

    if nonempty_count != 1:

        fail(
            "India boundary geometry is empty."
        )

    print()
    print(
        "India boundary validation: PASS"
    )


# =============================================================================
# FUNCTION CREATION
# =============================================================================

def create_landcover_function() -> None:
    """
    Create a strict coordinate -> WorldCover lookup function.

    No LIMIT 1 is used.

    Candidate raster blocks are counted first.

        0 candidates
            -> no row

        1 candidate
            -> extract ST_Value and resolve catalog

        >1 candidates
            -> raise an exception

    The function is PL/pgSQL because explicit branching is required.
    """

    print_header(
        "CREATE LANDCOVER COORDINATE LOOKUP FUNCTION"
    )

    sql = f"""
CREATE OR REPLACE FUNCTION {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    p_latitude double precision,
    p_longitude double precision
)
RETURNS TABLE (
    class_code text,
    class_name text,
    source_name text,
    source_version text
)
LANGUAGE plpgsql
STABLE
AS $function$

DECLARE
    v_point geometry;
    v_raster_match_count integer;
    v_class_code text;

BEGIN

    --------------------------------------------------------------------------
    -- Coordinate validation
    --------------------------------------------------------------------------

    IF p_latitude IS NULL
       OR p_longitude IS NULL
    THEN
        RETURN;
    END IF;

    IF p_latitude NOT BETWEEN -90 AND 90
       OR p_longitude NOT BETWEEN -180 AND 180
    THEN
        RETURN;
    END IF;


    --------------------------------------------------------------------------
    -- Construct EPSG:4326 point
    --------------------------------------------------------------------------

    v_point := ST_SetSRID(
        ST_Point(
            p_longitude,
            p_latitude
        ),
        4326
    );


    --------------------------------------------------------------------------
    -- India boundary check
    --------------------------------------------------------------------------

    IF NOT EXISTS (
        SELECT 1
        FROM {BOUNDARY_TABLE} b
        WHERE ST_Covers(
            b.geom,
            v_point
        )
    )
    THEN
        RETURN;
    END IF;


    --------------------------------------------------------------------------
    -- Count raster blocks whose actual ST_Value lookup returns a value.
    --
    -- We intentionally do NOT use LIMIT 1.
    --------------------------------------------------------------------------

    SELECT
        COUNT(*)
    INTO
        v_raster_match_count

    FROM {RASTER_TABLE} r

    WHERE ST_Intersects(
        r.rast,
        v_point
    )

    AND ST_Value(
        r.rast,
        v_point,
        TRUE
    ) IS NOT NULL;


    --------------------------------------------------------------------------
    -- No raster match
    --------------------------------------------------------------------------

    IF v_raster_match_count = 0
    THEN
        RETURN;
    END IF;


    --------------------------------------------------------------------------
    -- More than one raster block
    --
    -- Do not silently select a value.
    --------------------------------------------------------------------------

    IF v_raster_match_count > 1
    THEN

        RAISE EXCEPTION
            'WorldCover lookup matched % raster blocks for '
            'latitude %, longitude %.',
            v_raster_match_count,
            p_latitude,
            p_longitude;

    END IF;


    --------------------------------------------------------------------------
    -- Exactly one raster match
    --------------------------------------------------------------------------

    SELECT
        CAST(
            ST_Value(
                r.rast,
                v_point,
                TRUE
            ) AS integer
        )::text

    INTO
        v_class_code

    FROM {RASTER_TABLE} r

    WHERE ST_Intersects(
        r.rast,
        v_point
    )

    AND ST_Value(
        r.rast,
        v_point,
        TRUE
    ) IS NOT NULL;


    --------------------------------------------------------------------------
    -- Resolve class code through semantic catalog.
    --------------------------------------------------------------------------

    RETURN QUERY

    SELECT
        lc.class_code,
        lc.class_name,
        lc.source_name,
        lc.source_version

    FROM {CATALOG_TABLE} lc

    WHERE lc.class_code = v_class_code;

END;

$function$;
"""

    run_psql(
        sql
    )

    print()
    print(
        "Created/replaced function:"
    )

    print(
        f"  {FUNCTION_SIGNATURE}"
    )

    print()
    print(
        "Function creation: PASS"
    )


# =============================================================================
# FUNCTION EXISTENCE VALIDATION
# =============================================================================

def validate_function_exists() -> None:

    print_header(
        "FUNCTION EXISTENCE VALIDATION"
    )

    sql = f"""
SELECT
    COUNT(*)

FROM pg_proc p

JOIN pg_namespace n
  ON n.oid = p.pronamespace

WHERE n.nspname = '{FUNCTION_SCHEMA}'
  AND p.proname = '{FUNCTION_NAME}'
  AND p.pronargs = 2

  AND p.proargtypes[0]
      = 'float8'::regtype::oid

  AND p.proargtypes[1]
      = 'float8'::regtype::oid;
"""

    output = run_psql(
        sql
    )

    count = int(
        output.strip()
    )

    print(
        f"Matching function count: {count}"
    )

    if count != 1:

        fail(
            "Expected exactly one land-cover coordinate lookup "
            "function with two double-precision arguments."
        )

    print()
    print(
        "Function existence: PASS"
    )


# =============================================================================
# FUNCTION METADATA VALIDATION
# =============================================================================

def validate_function_metadata() -> None:

    print_header(
        "FUNCTION METADATA VALIDATION"
    )

    sql = f"""
SELECT
    p.oid::regprocedure,
    pg_get_function_result(p.oid),
    l.lanname,
    p.provolatile,
    p.pronargs,
    pg_get_function_arguments(p.oid)

FROM pg_proc p

JOIN pg_namespace n
  ON n.oid = p.pronamespace

JOIN pg_language l
  ON l.oid = p.prolang

WHERE n.nspname = '{FUNCTION_SCHEMA}'
  AND p.proname = '{FUNCTION_NAME}'
  AND p.pronargs = 2

  AND p.proargtypes[0]
      = 'float8'::regtype::oid

  AND p.proargtypes[1]
      = 'float8'::regtype::oid;
"""

    output = run_psql(
        sql
    )

    print(
        output
    )

    if not output:

        fail(
            "Could not retrieve land-cover function metadata."
        )

    parts = output.split("|")

    if len(parts) != 6:

        fail(
            "Could not parse function metadata."
        )

    signature = parts[0].strip()
    return_type = parts[1].strip()
    language = parts[2].strip()
    volatility = parts[3].strip()
    argument_count = parts[4].strip()
    arguments = parts[5].strip()

    print()
    print(
        f"Signature      : {signature}"
    )

    print(
        f"Returns        : {return_type}"
    )

    print(
        f"Language       : {language}"
    )

    print(
        f"Volatility     : {volatility}"
    )

    print(
        f"Argument count : {argument_count}"
    )

    print(
        f"Arguments      : {arguments}"
    )

    if language != "plpgsql":

        fail(
            f"Expected PL/pgSQL function, "
            f"found {language}."
        )

    if volatility != "s":

        fail(
            "Expected STABLE function."
        )

    if argument_count != "2":

        fail(
            "Expected exactly two arguments."
        )

    expected_return = (
        "TABLE("
        "class_code text, "
        "class_name text, "
        "source_name text, "
        "source_version text"
        ")"
    )

    if return_type != expected_return:

        fail(
            "Unexpected function return structure.\n"
            f"Expected: {expected_return}\n"
            f"Actual:   {return_type}"
        )

    print()
    print(
        "Function metadata validation: PASS"
    )


# =============================================================================
# KNOWN COORDINATE TEST
# =============================================================================

def test_known_coordinate() -> None:

    print_header(
        "KNOWN COORDINATE FUNCTION TEST"
    )

    sql = f"""
SELECT
    class_code,
    class_name,
    source_name,
    source_version
FROM {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    {TEST_LATITUDE},
    {TEST_LONGITUDE}
);
"""

    output = run_psql(
        sql
    )

    print(
        f"Latitude  : {TEST_LATITUDE}"
    )

    print(
        f"Longitude : {TEST_LONGITUDE}"
    )

    print(
        f"Result    : {output}"
    )

    expected = (
        f"{EXPECTED_TEST_CLASS_CODE}|"
        f"{EXPECTED_TEST_CLASS_NAME}|"
        f"{EXPECTED_TEST_SOURCE}|"
        f"{EXPECTED_TEST_VERSION}"
    )

    if output != expected:

        fail(
            "Known coordinate lookup failed.\n"
            f"Expected: {expected}\n"
            f"Actual:   {output}"
        )

    print()
    print(
        "Known coordinate lookup: PASS"
    )


# =============================================================================
# INVALID COORDINATE TEST
# =============================================================================

def test_invalid_coordinate() -> None:

    print_header(
        "INVALID COORDINATE TEST"
    )

    # -------------------------------------------------------------------------
    # Invalid latitude
    # -------------------------------------------------------------------------

    sql = f"""
SELECT COUNT(*)
FROM {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    100.0,
    79.588450
);
"""

    output = run_psql(
        sql
    )

    invalid_latitude_rows = int(
        output.strip()
    )

    print(
        f"Invalid latitude result rows: "
        f"{invalid_latitude_rows}"
    )

    if invalid_latitude_rows != 0:

        fail(
            "Invalid latitude unexpectedly returned a result."
        )

    # -------------------------------------------------------------------------
    # Invalid longitude
    # -------------------------------------------------------------------------

    sql = f"""
SELECT COUNT(*)
FROM {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    16.465530,
    200.0
);
"""

    output = run_psql(
        sql
    )

    invalid_longitude_rows = int(
        output.strip()
    )

    print(
        f"Invalid longitude result rows: "
        f"{invalid_longitude_rows}"
    )

    if invalid_longitude_rows != 0:

        fail(
            "Invalid longitude unexpectedly returned a result."
        )

    print()
    print(
        "Invalid coordinate validation: PASS"
    )


# =============================================================================
# OUTSIDE INDIA TEST
# =============================================================================

def test_outside_india() -> None:

    print_header(
        "OUTSIDE-INDIA LOOKUP TEST"
    )

    latitude = 31.0
    longitude = 74.0

    sql = f"""
SELECT COUNT(*)
FROM {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    {latitude},
    {longitude}
);
"""

    output = run_psql(
        sql
    )

    count = int(
        output.strip()
    )

    print(
        f"Coordinate    : {latitude}, {longitude}"
    )

    print(
        f"Returned rows : {count}"
    )

    if count != 0:

        fail(
            "Outside-India coordinate unexpectedly returned "
            "a WorldCover result."
        )

    print()
    print(
        "India-scope lookup validation: PASS"
    )


# =============================================================================
# SECOND INDIA COORDINATE TEST
# =============================================================================

def test_second_india_coordinate() -> None:

    print_header(
        "SECOND INDIA COORDINATE TEST"
    )

    latitude = 17.385044
    longitude = 78.486671

    sql = f"""
SELECT
    COUNT(*),
    COALESCE(
        MAX(class_code),
        ''
    ),
    COALESCE(
        MAX(class_name),
        ''
    )
FROM {FUNCTION_SCHEMA}.{FUNCTION_NAME}(
    {latitude},
    {longitude}
);
"""

    output = run_psql(
        sql
    )

    print(
        f"Coordinate : {latitude}, {longitude}"
    )

    print(
        f"Result     : {output}"
    )

    parts = output.split("|")

    if len(parts) != 3:

        fail(
            "Could not parse second India-coordinate result."
        )

    row_count = int(parts[0])

    class_code = parts[1].strip()
    class_name = parts[2].strip()

    if row_count != 1:

        fail(
            "Second India coordinate did not return exactly "
            "one WorldCover result."
        )

    if not class_code:

        fail(
            "Second India coordinate returned an empty class code."
        )

    if not class_name:

        fail(
            "Second India coordinate returned an empty class name."
        )

    print()
    print(
        f"Resolved class: "
        f"{class_code} -> {class_name}"
    )

    print()
    print(
        "Second India coordinate lookup: PASS"
    )


# =============================================================================
# RETURN STRUCTURE VALIDATION
# =============================================================================

def validate_function_return_structure() -> None:

    print_header(
        "FUNCTION RETURN STRUCTURE VALIDATION"
    )

    sql = f"""
SELECT
    pg_get_function_result(p.oid)

FROM pg_proc p

JOIN pg_namespace n
  ON n.oid = p.pronamespace

WHERE n.nspname = '{FUNCTION_SCHEMA}'
  AND p.proname = '{FUNCTION_NAME}'
  AND p.pronargs = 2

  AND p.proargtypes[0]
      = 'float8'::regtype::oid

  AND p.proargtypes[1]
      = 'float8'::regtype::oid;
"""

    output = run_psql(
        sql
    )

    print(
        f"Return type: {output}"
    )

    expected = (
        "TABLE("
        "class_code text, "
        "class_name text, "
        "source_name text, "
        "source_version text"
        ")"
    )

    if output != expected:

        fail(
            "Function return structure does not match "
            "the expected schema."
        )

    print()
    print(
        "Function return structure: PASS"
    )


# =============================================================================
# SPATIAL INDEX VALIDATION
# =============================================================================

def validate_spatial_indexes() -> None:

    print_header(
        "SPATIAL INDEX VALIDATION"
    )

    # -------------------------------------------------------------------------
    # India boundary GiST
    # -------------------------------------------------------------------------

    boundary_sql = """
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = 'reference'
  AND tablename = 'india_boundary'
  AND indexdef ILIKE '%gist%';
"""

    boundary_gist = int(
        run_psql(boundary_sql)
    )

    print(
        f"India boundary GiST indexes : "
        f"{boundary_gist}"
    )

    if boundary_gist < 1:

        fail(
            "India boundary GiST index not found."
        )

    # -------------------------------------------------------------------------
    # WorldCover raster GiST
    # -------------------------------------------------------------------------

    raster_sql = """
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = 'reference'
  AND tablename = 'worldcover_2021'
  AND indexdef ILIKE '%gist%';
"""

    raster_gist = int(
        run_psql(raster_sql)
    )

    print(
        f"WorldCover raster GiST indexes : "
        f"{raster_gist}"
    )

    if raster_gist < 1:

        fail(
            "WorldCover raster GiST index not found."
        )

    # -------------------------------------------------------------------------
    # Land-cover class-code unique index
    # -------------------------------------------------------------------------

    catalog_sql = """
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = 'core'
  AND tablename = 'landcover_reference'
  AND indexname = 'uq_landcover_reference_class_code'
  AND indexdef ILIKE '%UNIQUE%';
"""

    catalog_unique = int(
        run_psql(catalog_sql)
    )

    print(
        f"Class-code unique index : "
        f"{catalog_unique}"
    )

    if catalog_unique != 1:

        fail(
            "WorldCover class-code unique index not found."
        )

    print()
    print(
        "Spatial/index validation: PASS"
    )


# =============================================================================
# FUNCTION DEFINITION
# =============================================================================

def print_function_definition() -> None:

    print_header(
        "LANDCOVER LOOKUP FUNCTION DEFINITION"
    )

    sql = f"""
SELECT
    pg_get_functiondef(p.oid)

FROM pg_proc p

JOIN pg_namespace n
  ON n.oid = p.pronamespace

WHERE n.nspname = '{FUNCTION_SCHEMA}'
  AND p.proname = '{FUNCTION_NAME}'
  AND p.pronargs = 2

  AND p.proargtypes[0]
      = 'float8'::regtype::oid

  AND p.proargtypes[1]
      = 'float8'::regtype::oid;
"""

    output = run_psql(
        sql
    )

    if not output:

        fail(
            "Could not retrieve stored function definition."
        )

    print(
        output
    )


# =============================================================================
# FINAL SUMMARY
# =============================================================================

def final_summary() -> None:

    print_header(
        "STEP 32 FINAL SUMMARY"
    )

    print(
        "WorldCover raster              : VERIFIED"
    )

    print(
        "India boundary                 : VERIFIED"
    )

    print(
        "WorldCover semantic catalog    : VERIFIED"
    )

    print(
        "Coordinate lookup function     : VERIFIED"
    )

    print(
        "India-only scope               : VERIFIED"
    )

    print(
        "Known coordinate lookup        : VERIFIED"
    )

    print(
        "Second India coordinate        : VERIFIED"
    )

    print(
        "Invalid coordinate handling    : VERIFIED"
    )

    print(
        "Outside-India handling         : VERIFIED"
    )

    print(
        "Multiple-match protection      : ENABLED"
    )

    print(
        "Raster edge blocks             : VERIFIED"
    )

    print(
        "Spatial indexes                : VERIFIED"
    )

    print()
    print(
        "LANDCOVER LOOKUP STEP 32: PASS"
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
        / f"landcover_lookup_{timestamp}.log"
    )

    elapsed = (
        time.time() - started_at
    )

    contents = "\n".join(
        [
            "SIH 2026 - STEP 32",
            "Strict WorldCover Coordinate Lookup",
            "=" * 70,
            f"Database: {DB_NAME}",
            f"Function: {FUNCTION_SIGNATURE}",
            f"Raster: {RASTER_TABLE}",
            f"Boundary: {BOUNDARY_TABLE}",
            f"Catalog: {CATALOG_TABLE}",
            f"Expected tiles: {EXPECTED_TILE_COUNT}",
            f"Expected raster blocks: {EXPECTED_BLOCK_COUNT}",
            "Multiple raster matches: ERROR",
            f"Success: {success}",
            f"Duration seconds: {elapsed:.2f}",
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
        "SIH 2026 - STEP 32 - LANDCOVER COORDINATE LOOKUP"
    )

    try:

        # ---------------------------------------------------------------------
        # 1. Environment
        # ---------------------------------------------------------------------

        validate_environment()

        # ---------------------------------------------------------------------
        # 2. Database
        # ---------------------------------------------------------------------

        validate_database()

        # ---------------------------------------------------------------------
        # 3. WorldCover raster
        # ---------------------------------------------------------------------

        validate_worldcover_data()

        # ---------------------------------------------------------------------
        # 4. Semantic catalog
        # ---------------------------------------------------------------------

        validate_catalog()

        # ---------------------------------------------------------------------
        # 5. India boundary
        # ---------------------------------------------------------------------

        validate_india_boundary()

        # ---------------------------------------------------------------------
        # 6. Create strict lookup function
        # ---------------------------------------------------------------------

        create_landcover_function()

        # ---------------------------------------------------------------------
        # 7. Verify function exists
        # ---------------------------------------------------------------------

        validate_function_exists()

        # ---------------------------------------------------------------------
        # 8. Validate function metadata
        # ---------------------------------------------------------------------

        validate_function_metadata()

        # ---------------------------------------------------------------------
        # 9. Known coordinate
        # ---------------------------------------------------------------------

        test_known_coordinate()

        # ---------------------------------------------------------------------
        # 10. Invalid coordinates
        # ---------------------------------------------------------------------

        test_invalid_coordinate()

        # ---------------------------------------------------------------------
        # 11. India-only behavior
        # ---------------------------------------------------------------------

        test_outside_india()

        # ---------------------------------------------------------------------
        # 12. Second India coordinate
        # ---------------------------------------------------------------------

        test_second_india_coordinate()

        # ---------------------------------------------------------------------
        # 13. Return structure
        # ---------------------------------------------------------------------

        validate_function_return_structure()

        # ---------------------------------------------------------------------
        # 14. Indexes
        # ---------------------------------------------------------------------

        validate_spatial_indexes()

        # ---------------------------------------------------------------------
        # 15. Stored function definition
        # ---------------------------------------------------------------------

        print_function_definition()

        # ---------------------------------------------------------------------
        # SUCCESS
        # ---------------------------------------------------------------------

        success = True

        final_summary()

    except KeyboardInterrupt:

        print()
        print(
            "Step 32 interrupted by user."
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