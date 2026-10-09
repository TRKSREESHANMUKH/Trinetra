"""
30_worldcover_class_catalog.py

SIH 2026
Industrial Thermal Intelligence ETL

Purpose
-------
Populate and validate the ESA WorldCover 2021 v200 semantic class catalog in:

    core.landcover_reference

The actual 10 m WorldCover raster is stored separately in:

    reference.worldcover_2021

Architecture
------------
reference.worldcover_2021
        |
        | raster cell value
        v
    class_code
        |
        v
core.landcover_reference
        |
        v
    class_name

Example:

    raster value 40
          |
          v
    class_code = 40
          |
          v
    class_name = Cropland

Important design rules
----------------------
- Do not modify the WorldCover raster.
- Do not modify thermal events.
- Do not create event-level land-cover records.
- Do not create raster polygons.
- Do not duplicate raster pixels.
- Keep core.landcover_reference as a semantic catalog.
- class_code must be unique.
- Use ESA WorldCover 2021 v200 terminology.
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


# Semantic catalog
TARGET_SCHEMA = "core"
TARGET_TABLE = "landcover_reference"
TARGET = f"{TARGET_SCHEMA}.{TARGET_TABLE}"


# Actual raster
RASTER_SCHEMA = "reference"
RASTER_TABLE = "worldcover_2021"
RASTER_TARGET = f"{RASTER_SCHEMA}.{RASTER_TABLE}"


# PostgreSQL executable
PSQL_EXE = Path(
    r"C:\Program Files\PostgreSQL\18\bin\psql.exe"
)


# Logging
LOG_DIR = Path(
    r"C:\industrial_thermal_etl\logs\worldcover"
)

LOG_DIR.mkdir(
    parents=True,
    exist_ok=True
)


# =============================================================================
# SOURCE METADATA
# =============================================================================

SOURCE_NAME = "ESA_WORLDCOVER"
SOURCE_VERSION = "2021_v200"


# =============================================================================
# WORLDCOVER CLASS CATALOG
# =============================================================================
#
# ESA WorldCover 2021 v200 classes.
#
# The database stores class_code as TEXT because the existing schema defines
# class_code as TEXT.
#
# =============================================================================

WORLDCOVER_CLASSES = [
    {
        "class_code": "10",
        "class_name": "Tree cover",
    },
    {
        "class_code": "20",
        "class_name": "Shrubland",
    },
    {
        "class_code": "30",
        "class_name": "Grassland",
    },
    {
        "class_code": "40",
        "class_name": "Cropland",
    },
    {
        "class_code": "50",
        "class_name": "Built-up",
    },
    {
        "class_code": "60",
        "class_name": "Bare / sparse vegetation",
    },
    {
        "class_code": "70",
        "class_name": "Snow / ice",
    },
    {
        "class_code": "80",
        "class_name": "Permanent water bodies",
    },
    {
        "class_code": "90",
        "class_name": "Herbaceous wetland",
    },
    {
        "class_code": "95",
        "class_name": "Mangroves",
    },
    {
        "class_code": "100",
        "class_name": "Moss / lichen",
    },
]


# =============================================================================
# BASIC HELPERS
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

    Password comes from PGPASSWORD.
    No password is hard-coded.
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
        f"Database      : {DB_NAME}"
    )

    print(
        f"Target        : {TARGET}"
    )

    print(
        f"Raster target : {RASTER_TARGET}"
    )

    print(
        f"psql          : {PSQL_EXE}"
    )

    # -------------------------------------------------------------------------
    # Database safety
    # -------------------------------------------------------------------------

    if DB_NAME != "industrial_thermal_intelligence":

        fail(
            "Database safety check failed."
        )

    # -------------------------------------------------------------------------
    # PostgreSQL executable
    # -------------------------------------------------------------------------

    if not PSQL_EXE.is_file():

        fail(
            f"psql.exe not found:\n"
            f"{PSQL_EXE}"
        )

    # -------------------------------------------------------------------------
    # Password
    # -------------------------------------------------------------------------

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
        FROM pg_namespace
        WHERE nspname = '{TARGET_SCHEMA}'
    ),

    EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE n.nspname = '{TARGET_SCHEMA}'
          AND c.relname = '{TARGET_TABLE}'
    ),

    EXISTS (
        SELECT 1
        FROM pg_namespace
        WHERE nspname = '{RASTER_SCHEMA}'
    ),

    EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE n.nspname = '{RASTER_SCHEMA}'
          AND c.relname = '{RASTER_TABLE}'
    );
"""

    output = run_psql(sql)

    print(output)

    parts = output.split("|")

    if len(parts) != 6:

        fail(
            "Could not parse database validation result."
        )

    current_database = parts[0].strip()
    current_user = parts[1].strip()

    core_schema_exists = (
        parts[2].strip().lower()
    )

    catalog_exists = (
        parts[3].strip().lower()
    )

    reference_schema_exists = (
        parts[4].strip().lower()
    )

    raster_exists = (
        parts[5].strip().lower()
    )

    if current_database != DB_NAME:

        fail(
            "Wrong database.\n"
            f"Expected: {DB_NAME}\n"
            f"Actual:   {current_database}"
        )

    if current_user != DB_USER:

        fail(
            "Wrong PostgreSQL user.\n"
            f"Expected: {DB_USER}\n"
            f"Actual:   {current_user}"
        )

    if core_schema_exists != "t":

        fail(
            f"Schema does not exist: "
            f"{TARGET_SCHEMA}"
        )

    if catalog_exists != "t":

        fail(
            f"Target table does not exist: "
            f"{TARGET}"
        )

    if reference_schema_exists != "t":

        fail(
            f"Schema does not exist: "
            f"{RASTER_SCHEMA}"
        )

    if raster_exists != "t":

        fail(
            f"Raster table does not exist: "
            f"{RASTER_TARGET}"
        )

    print()
    print(
        "Database validation: PASS"
    )


# =============================================================================
# WORLD COVER RASTER VALIDATION
# =============================================================================

def validate_worldcover_raster() -> None:

    print_header(
        "WORLD COVER RASTER VALIDATION"
    )

    sql = f"""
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
FROM {RASTER_TARGET};
"""

    output = run_psql(sql)

    print(
        "Raster summary:"
    )

    print(output)

    parts = output.split("|")

    if len(parts) != 7:

        fail(
            "Could not parse WorldCover raster summary."
        )

    tile_count = int(
        parts[0]
    )

    block_count = int(
        parts[1]
    )

    srid = parts[2].strip()

    min_x = parts[3].strip()
    max_x = parts[4].strip()
    min_y = parts[5].strip()
    max_y = parts[6].strip()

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

    if tile_count != 63:

        fail(
            "Expected 63 WorldCover tiles, "
            f"found {tile_count}."
        )

    if block_count <= 0:

        fail(
            "WorldCover raster contains no blocks."
        )

    if srid != "4326":

        fail(
            f"Unexpected WorldCover SRID: "
            f"{srid}"
        )

    print()
    print(
        "WorldCover raster validation: PASS"
    )


# =============================================================================
# CATALOG STRUCTURE VALIDATION
# =============================================================================

def validate_catalog_structure() -> None:

    print_header(
        "LANDCOVER CATALOG STRUCTURE VALIDATION"
    )

    sql = f"""
SELECT
    column_name,
    data_type
FROM information_schema.columns
WHERE table_schema = '{TARGET_SCHEMA}'
  AND table_name = '{TARGET_TABLE}'
ORDER BY ordinal_position;
"""

    output = run_psql(sql)

    print(output)

    required_columns = {
        "landcover_id",
        "class_code",
        "class_name",
        "source_name",
        "source_version",
        "geom",
        "valid_from",
        "valid_to",
        "created_at",
    }

    found_columns: set[str] = set()

    for line in output.splitlines():

        parts = line.split("|")

        if parts:

            found_columns.add(
                parts[0].strip()
            )

    missing = (
        required_columns - found_columns
    )

    if missing:

        print()
        print(
            "Missing required columns:"
        )

        for column in sorted(missing):

            print(
                f"  {column}"
            )

        fail(
            "core.landcover_reference does not match "
            "the expected schema."
        )

    print()
    print(
        "Catalog structure validation: PASS"
    )


# =============================================================================
# ENSURE UNIQUE CLASS CODE
# =============================================================================

def ensure_unique_class_code() -> None:
    """
    Ensure class_code is uniquely constrained.

    This is required for:

        ON CONFLICT (class_code)

    Existing data is checked first so we never silently discard or merge
    duplicate catalog rows.
    """

    print_header(
        "ENSURE UNIQUE CLASS CODE"
    )

    # -------------------------------------------------------------------------
    # Check duplicate class codes first.
    # -------------------------------------------------------------------------

    duplicate_sql = f"""
SELECT
    class_code,
    COUNT(*)
FROM {TARGET}
GROUP BY class_code
HAVING COUNT(*) > 1
ORDER BY class_code;
"""

    duplicate_output = run_psql(
        duplicate_sql
    )

    if duplicate_output:

        print(
            "Duplicate class_code values detected:"
        )

        print(
            duplicate_output
        )

        fail(
            "Cannot create UNIQUE class_code enforcement "
            "while duplicate class codes exist."
        )

    # -------------------------------------------------------------------------
    # Check whether an appropriate unique index already exists.
    # -------------------------------------------------------------------------

    existing_index_sql = f"""
SELECT
    COUNT(*)
FROM pg_indexes
WHERE schemaname = '{TARGET_SCHEMA}'
  AND tablename = '{TARGET_TABLE}'
  AND indexdef ILIKE '%UNIQUE%'
  AND indexdef ILIKE '%class_code%';
"""

    existing_index_output = run_psql(
        existing_index_sql
    )

    existing_index_count = int(
        existing_index_output.strip()
    )

    if existing_index_count > 0:

        print(
            "Unique class_code index/constraint already exists."
        )

        print(
            "Unique class_code validation: PASS"
        )

        return

    # -------------------------------------------------------------------------
    # Create the unique index.
    #
    # IF NOT EXISTS prevents failure if the index name already exists.
    # The duplicate check above protects us from silently changing data.
    # -------------------------------------------------------------------------

    create_index_sql = f"""
CREATE UNIQUE INDEX IF NOT EXISTS
    uq_landcover_reference_class_code
ON {TARGET}
(
    class_code
);
"""

    run_psql(
        create_index_sql
    )

    # -------------------------------------------------------------------------
    # Verify.
    # -------------------------------------------------------------------------

    verify_sql = f"""
SELECT COUNT(*)
FROM pg_indexes
WHERE schemaname = '{TARGET_SCHEMA}'
  AND tablename = '{TARGET_TABLE}'
  AND indexname = 'uq_landcover_reference_class_code'
  AND indexdef ILIKE '%UNIQUE%';
"""

    verify_output = run_psql(
        verify_sql
    )

    if verify_output.strip() != "1":

        fail(
            "Unique class_code index could not be verified."
        )

    print()
    print(
        "Created unique index:"
    )

    print(
        "uq_landcover_reference_class_code"
    )

    print()
    print(
        "Unique class_code validation: PASS"
    )


# =============================================================================
# UPSERT CLASS CATALOG
# =============================================================================

def upsert_class_catalog() -> None:

    print_header(
        "UPSERT WORLDCOVER CLASS CATALOG"
    )

    values: list[str] = []

    for item in WORLDCOVER_CLASSES:

        class_code = (
            item["class_code"]
            .replace("'", "''")
        )

        class_name = (
            item["class_name"]
            .replace("'", "''")
        )

        values.append(
            "("
            f"'{class_code}', "
            f"'{class_name}', "
            f"'{SOURCE_NAME}', "
            f"'{SOURCE_VERSION}'"
            ")"
        )

    values_sql = ",\n".join(
        values
    )

    sql = f"""
INSERT INTO {TARGET}
(
    class_code,
    class_name,
    source_name,
    source_version
)
VALUES
{values_sql}
ON CONFLICT (class_code)
DO UPDATE
SET
    class_name = EXCLUDED.class_name,
    source_name = EXCLUDED.source_name,
    source_version = EXCLUDED.source_version;
"""

    run_psql(
        sql
    )

    print()
    print(
        f"Upserted {len(WORLDCOVER_CLASSES)} "
        "WorldCover semantic classes."
    )


# =============================================================================
# CLASS CATALOG VALIDATION
# =============================================================================

def validate_class_catalog() -> None:

    print_header(
        "VALIDATE WORLDCOVER CLASS CATALOG"
    )

    sql = f"""
SELECT
    class_code,
    class_name,
    source_name,
    source_version
FROM {TARGET}
WHERE source_name = '{SOURCE_NAME}'
  AND source_version = '{SOURCE_VERSION}'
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
    END;
"""

    output = run_psql(
        sql
    )

    print(output)

    rows: list[tuple[str, str, str, str]] = []

    for line in output.splitlines():

        parts = line.split("|")

        if len(parts) != 4:
            continue

        rows.append(
            tuple(
                part.strip()
                for part in parts
            )
        )

    expected = [
        (
            item["class_code"],
            item["class_name"],
            SOURCE_NAME,
            SOURCE_VERSION,
        )
        for item in WORLDCOVER_CLASSES
    ]

    if len(rows) != len(expected):

        fail(
            "WorldCover class count mismatch.\n"
            f"Expected: {len(expected)}\n"
            f"Found:    {len(rows)}"
        )

    if rows != expected:

        fail(
            "WorldCover class catalog values do not "
            "match the expected definitions."
        )

    print()
    print(
        "Class catalog validation: PASS"
    )


# =============================================================================
# CLASS CODE UNIQUENESS VALIDATION
# =============================================================================

def validate_class_code_uniqueness() -> None:

    print_header(
        "VALIDATE CLASS CODE UNIQUENESS"
    )

    sql = f"""
SELECT COUNT(*)
FROM (
    SELECT class_code
    FROM {TARGET}
    GROUP BY class_code
    HAVING COUNT(*) > 1
) duplicates;
"""

    output = run_psql(
        sql
    )

    duplicate_group_count = int(
        output.strip()
    )

    print(
        f"Duplicate class_code groups: "
        f"{duplicate_group_count}"
    )

    if duplicate_group_count != 0:

        fail(
            "Duplicate class_code values remain."
        )

    print()
    print(
        "Class code uniqueness: PASS"
    )


# =============================================================================
# GEOMETRY DESIGN VALIDATION
# =============================================================================

def validate_geometry_design() -> None:

    print_header(
        "VALIDATE LANDCOVER CATALOG GEOMETRY DESIGN"
    )

    sql = f"""
SELECT
    COUNT(*),
    COUNT(geom)
FROM {TARGET};
"""

    output = run_psql(
        sql
    )

    print(
        f"Rows / geometry rows: {output}"
    )

    # No raster polygons are created by this script.
    #
    # We intentionally do not DELETE or NULL existing geometry values because
    # that would mutate potentially pre-existing catalog data.
    #
    # The actual WorldCover raster remains in reference.worldcover_2021.

    print()
    print(
        "Catalog geometry check completed."
    )

    print(
        "No raster-to-vector data was created by Step 30."
    )


# =============================================================================
# FUNCTIONAL RASTER -> CLASS LOOKUP
# =============================================================================

def verify_functional_lookup() -> None:
    """
    End-to-end test:

        coordinate
            ->
        WorldCover raster
            ->
        raster class code
            ->
        semantic catalog
            ->
        class name

    Previously validated coordinate:

        longitude = 79.588450
        latitude  = 16.465530

    Expected:

        40 -> Cropland
    """

    print_header(
        "FUNCTIONAL WORLD COVER CLASS LOOKUP"
    )

    longitude = 79.588450
    latitude = 16.465530

    sql = f"""
SELECT
    wc.class_code,
    wc.class_name
FROM {RASTER_TARGET} r
JOIN {TARGET} wc
  ON wc.class_code = CAST(
       ST_Value(
           r.rast,
           ST_SetSRID(
               ST_Point(
                   {longitude},
                   {latitude}
               ),
               4326
           )
       ) AS text
     )
WHERE ST_Intersects(
    r.rast,
    ST_SetSRID(
        ST_Point(
            {longitude},
            {latitude}
        ),
        4326
    )
)
AND wc.source_name = '{SOURCE_NAME}'
AND wc.source_version = '{SOURCE_VERSION}'
LIMIT 1;
"""

    output = run_psql(
        sql
    )

    print(
        f"Longitude : {longitude}"
    )

    print(
        f"Latitude  : {latitude}"
    )

    print(
        f"Result    : {output}"
    )

    if not output:

        fail(
            "Functional raster-to-class lookup returned no result."
        )

    parts = output.split("|")

    if len(parts) != 2:

        fail(
            "Could not parse functional lookup result."
        )

    class_code = parts[0].strip()
    class_name = parts[1].strip()

    if class_code != "40":

        fail(
            "Unexpected WorldCover class code.\n"
            f"Returned: {class_code}\n"
            "Expected: 40"
        )

    if class_name != "Cropland":

        fail(
            "Unexpected WorldCover class name.\n"
            f"Returned: {class_name}\n"
            "Expected: Cropland"
        )

    print()
    print(
        "Functional lookup: PASS"
    )

    print(
        "40 -> Cropland"
    )


# =============================================================================
# FINAL SUMMARY
# =============================================================================

def print_final_summary() -> None:

    print_header(
        "FINAL WORLDCOVER CATALOG SUMMARY"
    )

    sql = f"""
SELECT
    COUNT(*) AS catalog_rows,
    COUNT(DISTINCT class_code) AS distinct_class_codes,
    COUNT(DISTINCT source_name) AS source_count,
    COUNT(DISTINCT source_version) AS version_count
FROM {TARGET}
WHERE source_name = '{SOURCE_NAME}'
  AND source_version = '{SOURCE_VERSION}';
"""

    output = run_psql(
        sql
    )

    print(output)

    parts = output.split("|")

    if len(parts) != 4:

        fail(
            "Could not parse final catalog summary."
        )

    catalog_rows = int(parts[0])
    distinct_codes = int(parts[1])

    if catalog_rows != 11:

        fail(
            f"Expected 11 WorldCover catalog rows, "
            f"found {catalog_rows}."
        )

    if distinct_codes != 11:

        fail(
            f"Expected 11 distinct class codes, "
            f"found {distinct_codes}."
        )

    print()
    print(
        "Final catalog summary validation: PASS"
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
        / f"worldcover_class_catalog_{timestamp}.log"
    )

    elapsed = (
        time.time() - started_at
    )

    contents = "\n".join(
        [
            "SIH 2026 - STEP 30",
            "WorldCover Class Catalog",
            "=" * 70,
            f"Database: {DB_NAME}",
            f"Target: {TARGET}",
            f"Raster target: {RASTER_TARGET}",
            f"Source: {SOURCE_NAME}",
            f"Version: {SOURCE_VERSION}",
            f"Expected classes: {len(WORLDCOVER_CLASSES)}",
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
        "SIH 2026 - STEP 30 - WORLDCOVER CLASS CATALOG"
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
        # 3. Verify complete WorldCover raster
        # ---------------------------------------------------------------------

        validate_worldcover_raster()

        # ---------------------------------------------------------------------
        # 4. Verify catalog structure
        # ---------------------------------------------------------------------

        validate_catalog_structure()

        # ---------------------------------------------------------------------
        # 5. Ensure class_code can be used safely for upsert
        # ---------------------------------------------------------------------

        ensure_unique_class_code()

        # ---------------------------------------------------------------------
        # 6. Insert / update the 11 classes
        # ---------------------------------------------------------------------

        upsert_class_catalog()

        # ---------------------------------------------------------------------
        # 7. Validate exact catalog contents
        # ---------------------------------------------------------------------

        validate_class_catalog()

        # ---------------------------------------------------------------------
        # 8. Validate uniqueness
        # ---------------------------------------------------------------------

        validate_class_code_uniqueness()

        # ---------------------------------------------------------------------
        # 9. Ensure no raster-to-vector duplication
        # ---------------------------------------------------------------------

        validate_geometry_design()

        # ---------------------------------------------------------------------
        # 10. End-to-end spatial lookup
        # ---------------------------------------------------------------------

        verify_functional_lookup()

        # ---------------------------------------------------------------------
        # 11. Final summary
        # ---------------------------------------------------------------------

        print_final_summary()

        # ---------------------------------------------------------------------
        # SUCCESS
        # ---------------------------------------------------------------------

        success = True

        print()
        print("=" * 80)
        print(
            "WORLD COVER STEP 30: SUCCESS"
        )
        print("=" * 80)

        print()
        print(
            f"Source       : {SOURCE_NAME}"
        )

        print(
            f"Version      : {SOURCE_VERSION}"
        )

        print(
            f"Classes      : {len(WORLDCOVER_CLASSES)}"
        )

        print(
            f"Catalog      : {TARGET}"
        )

        print(
            f"Raster       : {RASTER_TARGET}"
        )

        print()
        print(
            "Semantic mapping verified:"
        )

        print(
            "40 -> Cropland"
        )

    except KeyboardInterrupt:

        print()
        print(
            "Step 30 interrupted by user."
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