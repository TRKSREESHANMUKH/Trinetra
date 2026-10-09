"""
29_worldcover_to_postgis.py

SIH 2026
Industrial Thermal Intelligence ETL

Purpose
-------
Append all India-covering ESA WorldCover 2021 v200 raster tiles into:

    reference.worldcover_2021

Current database checkpoint
---------------------------
One WorldCover tile was already imported successfully during the initial
PostGIS Raster validation:

    ESA_WorldCover_10m_2021_v200_N15E078_Map.tif

Current database state:

    19,306 raster blocks
    1 distinct tile

Expected final state:

    63 India-covering WorldCover tiles

Architecture
------------
SOURCE TIFF FILES
        |
        v
C:\\datasets\\worldcover\\2021
        |
        v
STEP 29
29_worldcover_to_postgis.py
        |
        v
PostGIS Raster
reference.worldcover_2021
        |
        v
Coordinate lookup
        |
        v
WorldCover class

Important design rules
----------------------
1. Do not modify source TIFF files.
2. Do not drop/recreate reference.worldcover_2021.
3. Append only missing tiles.
4. Do not polygonize the raster.
5. Do not create one database row per 10 m pixel.
6. Keep native WorldCover raster values.
7. Keep WorldCover as a permanent reference layer.
8. Do not store land-cover results on thermal events.
9. Use EPSG:4326.
10. Use 256x256 raster blocks.
11. Raster constraints are temporarily removed while the spatial
    extent expands and recreated after the complete load.
12. Do not use ST_Union(rast) during validation because it can
    attempt to construct an enormous in-memory raster.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path


# =============================================================================
# CONFIGURATION
# =============================================================================

# -----------------------------------------------------------------------------
# SOURCE
# -----------------------------------------------------------------------------

WORLD_COVER_DIR = Path(
    r"C:\datasets\worldcover\2021"
)

TILE_LIST_FILE = Path(
    r"C:\datasets\worldcover\india_tiles.txt"
)


# -----------------------------------------------------------------------------
# DATABASE
# -----------------------------------------------------------------------------

DB_NAME = "industrial_thermal_intelligence"
DB_USER = "postgres"
DB_HOST = "localhost"
DB_PORT = "5432"


# -----------------------------------------------------------------------------
# POSTGIS RASTER TARGET
# -----------------------------------------------------------------------------

TARGET_SCHEMA = "reference"
TARGET_TABLE = "worldcover_2021"

TARGET = f"{TARGET_SCHEMA}.{TARGET_TABLE}"


# -----------------------------------------------------------------------------
# EXISTING CHECKPOINT
# -----------------------------------------------------------------------------

ALREADY_IMPORTED_TILE = (
    "ESA_WorldCover_10m_2021_v200_N15E078_Map.tif"
)


# -----------------------------------------------------------------------------
# RASTER PROPERTIES
# -----------------------------------------------------------------------------

RASTER_SRID = "4326"

RASTER_TILE_WIDTH = "256"
RASTER_TILE_HEIGHT = "256"

RASTER_TILE_SIZE = (
    f"{RASTER_TILE_WIDTH}x{RASTER_TILE_HEIGHT}"
)


# -----------------------------------------------------------------------------
# POSTGRESQL 18 TOOLS
# -----------------------------------------------------------------------------

PSQL_EXE = Path(
    r"C:\Program Files\PostgreSQL\18\bin\psql.exe"
)

RASTER2PGSQL_EXE = Path(
    r"C:\Program Files\PostgreSQL\18\bin\raster2pgsql.exe"
)


# -----------------------------------------------------------------------------
# LOGGING
# -----------------------------------------------------------------------------

LOG_DIR = Path(
    r"C:\industrial_thermal_etl\logs\worldcover"
)

LOG_DIR.mkdir(
    parents=True,
    exist_ok=True
)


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
# SHA-256
# =============================================================================

def sha256_file(path: Path) -> str:
    """
    Calculate SHA-256 using streaming reads.
    """

    digest = hashlib.sha256()

    with path.open("rb") as handle:

        while True:

            chunk = handle.read(
                1024 * 1024
            )

            if not chunk:
                break

            digest.update(chunk)

    return digest.hexdigest()


# =============================================================================
# POSTGRESQL EXECUTION
# =============================================================================

def run_psql(sql: str) -> str:
    """
    Execute SQL against the project database.

    Password is obtained from PGPASSWORD.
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
            "PostgreSQL command failed "
            f"with exit code {result.returncode}."
        )

    return result.stdout.strip()


# =============================================================================
# TILE LIST
# =============================================================================

def read_expected_tiles() -> list[str]:
    """
    Read the exact 63 India-covering WorldCover tile filenames.
    """

    if not TILE_LIST_FILE.exists():

        fail(
            "India tile list not found:\n"
            f"{TILE_LIST_FILE}"
        )

    tiles: list[str] = []

    lines = TILE_LIST_FILE.read_text(
        encoding="utf-8"
    ).splitlines()

    for line in lines:

        value = line.strip()

        if not value:
            continue

        if value.startswith("#"):
            continue

        tiles.append(value)

    # Remove accidental duplicate lines while preserving order.
    tiles = list(
        dict.fromkeys(tiles)
    )

    return tiles


# =============================================================================
# ENVIRONMENT VALIDATION
# =============================================================================

def validate_environment(
    expected_tiles: list[str],
) -> None:

    print_header(
        "ENVIRONMENT VALIDATION"
    )

    print(
        f"Database              : {DB_NAME}"
    )

    print(
        f"Target                : {TARGET}"
    )

    print(
        f"WorldCover directory  : {WORLD_COVER_DIR}"
    )

    print(
        f"Tile list             : {TILE_LIST_FILE}"
    )

    print(
        f"Expected tiles        : {len(expected_tiles)}"
    )

    print(
        f"Raster2pgsql          : {RASTER2PGSQL_EXE}"
    )

    print(
        f"psql                  : {PSQL_EXE}"
    )

    # -------------------------------------------------------------------------
    # Database safety
    # -------------------------------------------------------------------------

    if DB_NAME != "industrial_thermal_intelligence":

        fail(
            "DATABASE SAFETY CHECK FAILED."
        )

    # -------------------------------------------------------------------------
    # Source directory
    # -------------------------------------------------------------------------

    if not WORLD_COVER_DIR.exists():

        fail(
            "WorldCover directory does not exist:\n"
            f"{WORLD_COVER_DIR}"
        )

    # -------------------------------------------------------------------------
    # Executables
    # -------------------------------------------------------------------------

    if not RASTER2PGSQL_EXE.is_file():

        fail(
            "raster2pgsql.exe was not found:\n"
            f"{RASTER2PGSQL_EXE}"
        )

    if not PSQL_EXE.is_file():

        fail(
            "psql.exe was not found:\n"
            f"{PSQL_EXE}"
        )

    # -------------------------------------------------------------------------
    # PostgreSQL password
    # -------------------------------------------------------------------------

    if not os.environ.get("PGPASSWORD"):

        fail(
            "PGPASSWORD is not set."
        )

    # -------------------------------------------------------------------------
    # Expected India tile count
    # -------------------------------------------------------------------------

    if len(expected_tiles) != 63:

        fail(
            "Expected exactly 63 India WorldCover tiles, "
            f"but the tile list contains {len(expected_tiles)}."
        )

    # -------------------------------------------------------------------------
    # Verify all files exist
    # -------------------------------------------------------------------------

    missing: list[str] = []

    for tile_name in expected_tiles:

        tile_path = (
            WORLD_COVER_DIR / tile_name
        )

        if not tile_path.is_file():

            missing.append(tile_name)

    if missing:

        print()
        print(
            "Missing WorldCover files:"
        )

        for tile_name in missing:

            print(
                f"  {tile_name}"
            )

        fail(
            f"{len(missing)} expected WorldCover TIFF files are missing."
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
        FROM pg_extension
        WHERE extname = 'postgis_raster'
    );
"""

    output = run_psql(sql)

    print(output)

    parts = output.split("|")

    if len(parts) != 5:

        fail(
            "Could not parse database validation result."
        )

    current_database = parts[0].strip()
    current_user = parts[1].strip()
    schema_exists = parts[2].strip().lower()
    table_exists = parts[3].strip().lower()
    raster_extension_exists = (
        parts[4].strip().lower()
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

    if schema_exists != "t":

        fail(
            f"Target schema does not exist: "
            f"{TARGET_SCHEMA}"
        )

    if table_exists != "t":

        fail(
            f"Target table does not exist: "
            f"{TARGET}"
        )

    if raster_extension_exists != "t":

        fail(
            "postgis_raster extension is not enabled."
        )

    # -------------------------------------------------------------------------
    # Verify raster column
    # -------------------------------------------------------------------------

    raster_column_sql = f"""
SELECT COUNT(*)
FROM information_schema.columns
WHERE table_schema = '{TARGET_SCHEMA}'
  AND table_name = '{TARGET_TABLE}'
  AND column_name = 'rast';
"""

    raster_column_count = run_psql(
        raster_column_sql
    )

    if raster_column_count.strip() != "1":

        fail(
            f"Raster column 'rast' not found in {TARGET}."
        )

    print()
    print(
        "Database validation: PASS"
    )


# =============================================================================
# RASTER STRUCTURE VALIDATION
# =============================================================================

def validate_raster_structure() -> None:

    print_header(
        "RASTER TABLE STRUCTURE VALIDATION"
    )

    # IMPORTANT:
    # Only inspect one raster block.
    # Do not construct a union of the complete raster table.

    sql = f"""
SELECT
    ST_SRID(rast),
    ST_Width(rast),
    ST_Height(rast),
    ST_NumBands(rast),
    ST_ScaleX(rast),
    ST_ScaleY(rast)
FROM {TARGET}
LIMIT 1;
"""

    output = run_psql(sql)

    if not output:

        fail(
            f"No raster data exists in {TARGET}."
        )

    print(
        "Representative raster metadata:"
    )

    print(output)

    parts = output.split("|")

    if len(parts) != 6:

        fail(
            "Could not parse representative raster metadata."
        )

    srid = parts[0].strip()
    width = parts[1].strip()
    height = parts[2].strip()
    bands = parts[3].strip()

    if srid != RASTER_SRID:

        fail(
            f"Unexpected raster SRID: {srid}"
        )

    if width != RASTER_TILE_WIDTH:

        fail(
            f"Unexpected raster width: {width}"
        )

    if height != RASTER_TILE_HEIGHT:

        fail(
            f"Unexpected raster height: {height}"
        )

    if bands != "1":

        fail(
            f"Unexpected raster band count: {bands}"
        )

    print()
    print(
        "Raster structure validation: PASS"
    )


# =============================================================================
# EXISTING TILE DISCOVERY
# =============================================================================

def get_existing_tiles() -> set[str]:
    """
    Return distinct WorldCover filenames already represented in the
    PostGIS Raster table.
    """

    sql = f"""
SELECT DISTINCT filename
FROM {TARGET}
WHERE filename IS NOT NULL
ORDER BY filename;
"""

    output = run_psql(sql)

    tiles: set[str] = set()

    for line in output.splitlines():

        value = line.strip()

        if not value:
            continue

        tiles.add(
            Path(value).name
        )

    return tiles


# =============================================================================
# CHECK EXISTING CHECKPOINT
# =============================================================================

def verify_existing_checkpoint(
    existing_tiles: set[str],
    expected_tiles: list[str],
) -> None:

    print_header(
        "CHECK EXISTING WORLD COVER LOAD"
    )

    print(
        f"Already represented tiles: "
        f"{len(existing_tiles)}"
    )

    for tile in sorted(existing_tiles):

        print(
            f"  {tile}"
        )

    expected_set = set(
        expected_tiles
    )

    # -------------------------------------------------------------------------
    # Existing data must belong to current India tile list
    # -------------------------------------------------------------------------

    unexpected_tiles = (
        existing_tiles - expected_set
    )

    if unexpected_tiles:

        print()
        print(
            "Unexpected tiles already present:"
        )

        for tile in sorted(
            unexpected_tiles
        ):

            print(
                f"  {tile}"
            )

        fail(
            "Target table contains WorldCover tiles "
            "outside the current India tile list."
        )

    # -------------------------------------------------------------------------
    # Sprint-1 checkpoint must still exist
    # -------------------------------------------------------------------------

    if ALREADY_IMPORTED_TILE not in existing_tiles:

        fail(
            "Original Sprint-1 checkpoint tile is missing:\n"
            f"{ALREADY_IMPORTED_TILE}"
        )

    print()
    print(
        "Checkpoint tile present:"
    )

    print(
        f"  {ALREADY_IMPORTED_TILE}"
    )

    print()
    print(
        "Existing-load checkpoint: PASS"
    )


# =============================================================================
# LIGHTWEIGHT RASTER STATISTICS
# =============================================================================

def get_raster_stats() -> dict[str, str]:
    """
    Obtain lightweight statistics directly from individual raster blocks.

    ST_Union(rast) is intentionally NOT used.
    """

    sql = f"""
SELECT
    COUNT(*) AS raster_blocks,

    COUNT(DISTINCT filename)
        AS distinct_filenames,

    MIN(ST_SRID(rast))
        AS srid,

    MIN(
        ST_UpperLeftX(rast)
    ) AS min_x,

    MAX(
        ST_UpperLeftX(rast)
        + ST_Width(rast) * ST_ScaleX(rast)
    ) AS max_x,

    MIN(
        ST_UpperLeftY(rast)
        + ST_Height(rast) * ST_ScaleY(rast)
    ) AS min_y,

    MAX(
        ST_UpperLeftY(rast)
    ) AS max_y

FROM {TARGET};
"""

    output = run_psql(sql)

    parts = output.split("|")

    if len(parts) != 7:

        fail(
            "Could not parse raster statistics."
        )

    return {
        "raster_blocks": parts[0],
        "distinct_filenames": parts[1],
        "srid": parts[2],
        "min_x": parts[3],
        "max_x": parts[4],
        "min_y": parts[5],
        "max_y": parts[6],
    }


def print_raster_stats(
    title: str,
) -> dict[str, str]:

    print_section(title)

    stats = get_raster_stats()

    print(
        f"Raster blocks       : "
        f"{stats['raster_blocks']}"
    )

    print(
        f"Distinct filenames  : "
        f"{stats['distinct_filenames']}"
    )

    print(
        f"SRID                : "
        f"{stats['srid']}"
    )

    print(
        f"Extent X            : "
        f"{stats['min_x']} -> {stats['max_x']}"
    )

    print(
        f"Extent Y            : "
        f"{stats['min_y']} -> {stats['max_y']}"
    )

    return stats


# =============================================================================
# DROP RASTER CONSTRAINTS
# =============================================================================

def drop_raster_constraints() -> None:
    """
    Temporarily remove inferred PostGIS Raster constraints.

    The first N15E078 tile established a small raster extent:

        78E -> 81E
        15N -> 18N

    The remaining India tiles expand this extent substantially.

    Therefore the extent constraint cannot remain in place during the
    incremental append.
    """

    print_header(
        "DROP RASTER CONSTRAINTS BEFORE EXTENT EXPANSION"
    )

    sql = f"""
SELECT DropRasterConstraints(
    '{TARGET_SCHEMA}'::name,
    '{TARGET_TABLE}'::name,
    'rast'::name
);
"""

    output = run_psql(sql)

    if output:
        print(
            output
        )

    print()
    print(
        "Raster constraints temporarily removed."
    )


# =============================================================================
# REAPPLY RASTER CONSTRAINTS
# =============================================================================

def reapply_raster_constraints() -> None:
    """
    Recreate raster constraints after all 63 tiles have been loaded.

    This rebuilds constraints describing the complete raster dataset,
    including its final extent.
    """

    print_header(
        "REAPPLY RASTER CONSTRAINTS"
    )

    sql = f"""
SELECT AddRasterConstraints(
    '{TARGET_SCHEMA}'::name,
    '{TARGET_TABLE}'::name,
    'rast'::name,
    TRUE,
    TRUE,
    TRUE,
    TRUE,
    TRUE,
    TRUE,
    FALSE,
    TRUE,
    TRUE,
    TRUE,
    TRUE,
    TRUE
);
"""

    output = run_psql(sql)

    if output:
        print(
            output
        )

    print()
    print(
        "Raster constraints successfully rebuilt."
    )


# =============================================================================
# LOAD ONE TILE
# =============================================================================

def load_tile(
    tile_path: Path,
    index: int,
    total: int,
) -> int:
    """
    Append one WorldCover GeoTIFF into the existing PostGIS Raster table.

    Pipeline:

        raster2pgsql stdout
                |
                v
             psql stdin

    The tile is processed independently so failures are isolated.
    """

    print()
    print("=" * 80)

    print(
        f"LOADING TILE {index}/{total}"
    )

    print("=" * 80)

    print(
        f"Tile : {tile_path.name}"
    )

    print(
        f"Size : {tile_path.stat().st_size:,} bytes"
    )

    # -------------------------------------------------------------------------
    # Provenance checksum
    # -------------------------------------------------------------------------

    print(
        "SHA-256 calculation..."
    )

    checksum = sha256_file(
        tile_path
    )

    print(
        f"SHA-256 : {checksum}"
    )

    # -------------------------------------------------------------------------
    # raster2pgsql
    #
    # IMPORTANT:
    # Use "-s", "4326", not "-s4326".
    #
    # -a          append
    # -s 4326     EPSG:4326
    # -t 256x256  raster blocks
    # -F          preserve source filename
    # -Y 5000     COPY batch size
    #
    # No -c.
    # No -I.
    # No -C.
    # No -M.
    #
    # The table/index already exist.
    # -------------------------------------------------------------------------

    raster_command = [
        str(RASTER2PGSQL_EXE),

        "-a",

        "-s",
        RASTER_SRID,

        "-t",
        RASTER_TILE_SIZE,

        "-F",

        "-Y",
        "5000",

        str(tile_path),

        TARGET,
    ]

    # -------------------------------------------------------------------------
    # psql
    # -------------------------------------------------------------------------

    psql_command = [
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
    ]

    print()
    print(
        "raster2pgsql command:"
    )

    print(
        " ".join(
            (
                f'"{argument}"'
                if " " in argument
                else argument
            )
            for argument in raster_command
        )
    )

    print()
    print(
        "Starting raster2pgsql -> psql..."
    )

    env = os.environ.copy()

    started = time.time()

    # -------------------------------------------------------------------------
    # Start raster2pgsql
    # -------------------------------------------------------------------------

    raster_process = subprocess.Popen(
        raster_command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )

    if raster_process.stdout is None:
        fail(
            "Unable to open raster2pgsql stdout."
        )

    if raster_process.stderr is None:
        fail(
            "Unable to open raster2pgsql stderr."
        )

    # -------------------------------------------------------------------------
    # Start psql using raster2pgsql stdout
    # -------------------------------------------------------------------------

    psql_process = subprocess.Popen(
        psql_command,
        stdin=raster_process.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )

    # Parent no longer needs its copy of the pipe.
    raster_process.stdout.close()

    # -------------------------------------------------------------------------
    # IMPORTANT:
    #
    # Use communicate() on psql first so its stdout/stderr are fully drained.
    # Then wait for raster2pgsql.
    #
    # This avoids the closed-readerthread issue encountered in the previous
    # implementation.
    # -------------------------------------------------------------------------

    psql_stdout, psql_stderr = (
        psql_process.communicate()
    )

    raster_returncode = (
        raster_process.wait()
    )

    # Read raster2pgsql stderr after process completion.
    raster_stderr = (
        raster_process.stderr.read()
        if raster_process.stderr is not None
        else b""
    )

    elapsed = (
        time.time() - started
    )

    # -------------------------------------------------------------------------
    # Return codes
    # -------------------------------------------------------------------------

    print()
    print(
        f"raster2pgsql exit code : "
        f"{raster_returncode}"
    )

    print(
        f"psql exit code         : "
        f"{psql_process.returncode}"
    )

    print(
        f"Elapsed time           : "
        f"{elapsed:.1f} seconds"
    )

    # -------------------------------------------------------------------------
    # Diagnostics
    # -------------------------------------------------------------------------

    raster_error_text = (
        raster_stderr.decode(
            "utf-8",
            errors="replace",
        ).strip()
    )

    psql_output_text = (
        psql_stdout.decode(
            "utf-8",
            errors="replace",
        ).strip()
        if psql_stdout
        else ""
    )

    psql_error_text = (
        psql_stderr.decode(
            "utf-8",
            errors="replace",
        ).strip()
        if psql_stderr
        else ""
    )

    if raster_error_text:

        print()
        print(
            "raster2pgsql output:"
        )

        print(
            raster_error_text
        )

    if psql_output_text:

        print()
        print(
            "psql output:"
        )

        print(
            psql_output_text
        )

    if psql_error_text:

        print()
        print(
            "psql error output:"
        )

        print(
            psql_error_text
        )

    # -------------------------------------------------------------------------
    # Process checks
    # -------------------------------------------------------------------------

    if raster_returncode != 0:

        fail(
            "raster2pgsql failed for:\n"
            f"{tile_path.name}"
        )

    if psql_process.returncode != 0:

        fail(
            "psql failed while loading:\n"
            f"{tile_path.name}"
        )

    # -------------------------------------------------------------------------
    # Verify this tile exists in DB
    # -------------------------------------------------------------------------

    verification_sql = f"""
SELECT COUNT(*)
FROM {TARGET}
WHERE filename = '{tile_path.name}';
"""

    output = run_psql(
        verification_sql
    )

    try:

        block_count = int(
            output.strip()
        )

    except ValueError:

        fail(
            "Could not parse the post-load block count "
            f"for {tile_path.name}."
        )

    if block_count <= 0:

        fail(
            "Tile reported successful loading but no blocks "
            f"were found for {tile_path.name}."
        )

    print()
    print(
        f"SUCCESS: {tile_path.name}"
    )

    print(
        f"Raster blocks represented: "
        f"{block_count:,}"
    )

    return block_count


# =============================================================================
# ANALYZE
# =============================================================================

def analyze_target() -> None:

    print_header(
        "ANALYZE POSTGIS RASTER TABLE"
    )

    run_psql(
        f"ANALYZE {TARGET};"
    )

    print(
        "ANALYZE completed."
    )


# =============================================================================
# GIST INDEX VERIFICATION
# =============================================================================

def verify_gist_index() -> None:

    print_header(
        "VERIFY GIST INDEX"
    )

    sql = f"""
SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = '{TARGET_SCHEMA}'
  AND tablename = '{TARGET_TABLE}'
ORDER BY indexname;
"""

    output = run_psql(sql)

    if not output:

        fail(
            f"No indexes found on {TARGET}."
        )

    print(
        output
    )

    if "gist" not in output.lower():

        fail(
            f"No GiST index detected on {TARGET}."
        )

    print()
    print(
        "GiST index verification: PASS"
    )


# =============================================================================
# FINAL TILE COVERAGE
# =============================================================================

def verify_final_tile_coverage(
    expected_tiles: list[str],
) -> set[str]:

    print_header(
        "FINAL TILE COVERAGE VERIFICATION"
    )

    expected_set = set(
        expected_tiles
    )

    loaded_set = (
        get_existing_tiles()
    )

    print(
        f"Expected India tiles : "
        f"{len(expected_set)}"
    )

    print(
        f"Loaded tiles         : "
        f"{len(loaded_set)}"
    )

    missing = (
        expected_set - loaded_set
    )

    unexpected = (
        loaded_set - expected_set
    )

    if missing:

        print()
        print(
            "Missing tiles:"
        )

        for tile in sorted(missing):

            print(
                f"  {tile}"
            )

        fail(
            f"{len(missing)} expected WorldCover tiles are missing."
        )

    if unexpected:

        print()
        print(
            "Unexpected tiles:"
        )

        for tile in sorted(unexpected):

            print(
                f"  {tile}"
            )

        fail(
            f"{len(unexpected)} unexpected WorldCover tiles exist."
        )

    if len(loaded_set) != 63:

        fail(
            "Final tile count is incorrect.\n"
            f"Expected: 63\n"
            f"Actual:   {len(loaded_set)}"
        )

    print()
    print(
        "India WorldCover tile coverage: PASS"
    )

    return loaded_set


# =============================================================================
# FINAL EXTENT
# =============================================================================

def verify_final_extent(
    stats: dict[str, str],
) -> None:

    print_header(
        "FINAL RASTER EXTENT VERIFICATION"
    )

    if stats["srid"] != RASTER_SRID:

        fail(
            f"Unexpected final SRID: "
            f"{stats['srid']}"
        )

    try:

        min_x = float(
            stats["min_x"]
        )

        max_x = float(
            stats["max_x"]
        )

        min_y = float(
            stats["min_y"]
        )

        max_y = float(
            stats["max_y"]
        )

    except ValueError:

        fail(
            "Could not parse final raster extent."
        )

    # The 63 selected tiles are those intersecting India.
    # The final raster extent is therefore the extent of those 3x3 degree
    # source tiles and does not equal a clipped administrative boundary.

    if not (
        68.0 <= min_x <= 71.0
    ):

        fail(
            f"Unexpected western raster extent: "
            f"{min_x}"
        )

    if not (
        95.0 <= max_x <= 99.0
    ):

        fail(
            f"Unexpected eastern raster extent: "
            f"{max_x}"
        )

    if not (
        6.0 <= min_y <= 9.0
    ):

        fail(
            f"Unexpected southern raster extent: "
            f"{min_y}"
        )

    if not (
        36.0 <= max_y <= 40.0
    ):

        fail(
            f"Unexpected northern raster extent: "
            f"{max_y}"
        )

    print(
        f"Extent X: {min_x} -> {max_x}"
    )

    print(
        f"Extent Y: {min_y} -> {max_y}"
    )

    print()
    print(
        "Final raster extent sanity check: PASS"
    )


# =============================================================================
# FUNCTIONAL COORDINATE TEST
# =============================================================================

def verify_coordinate_lookup() -> None:
    """
    Functional PostGIS Raster lookup using the previously validated
    thermal event coordinate.

    Coordinate:

        longitude = 79.588450
        latitude  = 16.465530

    Expected WorldCover class:

        40 = Cropland
    """

    print_header(
        "FUNCTIONAL WORLD COVER COORDINATE TEST"
    )

    longitude = 79.588450
    latitude = 16.465530

    sql = f"""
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
FROM {TARGET}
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

    output = run_psql(sql)

    print(
        f"Longitude : {longitude}"
    )

    print(
        f"Latitude  : {latitude}"
    )

    print(
        f"Class     : {output}"
    )

    if not output:

        fail(
            "WorldCover coordinate lookup returned no value."
        )

    if output not in {
        "40",
        "40.0",
    }:

        fail(
            "Unexpected WorldCover class returned.\n"
            f"Returned: {output}\n"
            "Expected: 40 (Cropland)"
        )

    print()
    print(
        "Functional lookup: PASS"
    )

    print(
        "WorldCover class 40 = Cropland"
    )


# =============================================================================
# RUN LOG
# =============================================================================

def write_run_log(
    *,
    expected_tiles: list[str],
    loaded_before: set[str],
    appended_tiles: list[str],
    appended_blocks: int,
    started_at: float,
    success: bool,
) -> None:

    timestamp = time.strftime(
        "%Y%m%dT%H%M%SZ",
        time.gmtime()
    )

    log_path = (
        LOG_DIR
        / f"worldcover_load_{timestamp}.log"
    )

    elapsed = (
        time.time() - started_at
    )

    lines = [
        "SIH 2026 - STEP 29",
        "WorldCover PostGIS Raster Load",
        "=" * 70,
        f"Database: {DB_NAME}",
        f"Target: {TARGET}",
        f"Expected tiles: {len(expected_tiles)}",
        f"Loaded before run: {len(loaded_before)}",
        f"Appended tiles: {len(appended_tiles)}",
        f"Appended/verified blocks: {appended_blocks:,}",
        f"Success: {success}",
        f"Duration seconds: {elapsed:.2f}",
        "",
        "Appended tiles:",
    ]

    for tile_name in appended_tiles:

        tile_path = (
            WORLD_COVER_DIR
            / tile_name
        )

        try:

            size = (
                tile_path.stat().st_size
            )

            checksum = (
                sha256_file(tile_path)
            )

            lines.append(
                f"{tile_name} | "
                f"bytes={size:,} | "
                f"sha256={checksum}"
            )

        except Exception as exc:

            lines.append(
                f"{tile_name} | "
                f"provenance_error={exc}"
            )

    log_path.write_text(
        "\n".join(lines),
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

    expected_tiles: list[str] = []

    loaded_before: set[str] = set()

    appended_tiles: list[str] = []

    appended_blocks = 0

    constraints_dropped = False

    success = False

    print_header(
        "SIH 2026 - STEP 29 - WORLD COVER TO POSTGIS"
    )

    try:

        # ---------------------------------------------------------------------
        # 1. Read exact India tile list.
        # ---------------------------------------------------------------------

        expected_tiles = (
            read_expected_tiles()
        )

        # ---------------------------------------------------------------------
        # 2. Validate local environment.
        # ---------------------------------------------------------------------

        validate_environment(
            expected_tiles
        )

        # ---------------------------------------------------------------------
        # 3. Validate database.
        # ---------------------------------------------------------------------

        validate_database()

        # ---------------------------------------------------------------------
        # 4. Validate existing raster structure.
        # ---------------------------------------------------------------------

        validate_raster_structure()

        # ---------------------------------------------------------------------
        # 5. Get currently loaded tiles.
        # ---------------------------------------------------------------------

        loaded_before = (
            get_existing_tiles()
        )

        # ---------------------------------------------------------------------
        # 6. Verify checkpoint and dataset consistency.
        # ---------------------------------------------------------------------

        verify_existing_checkpoint(
            loaded_before,
            expected_tiles,
        )

        # ---------------------------------------------------------------------
        # 7. Pre-load statistics.
        # ---------------------------------------------------------------------

        print_raster_stats(
            "PRE-LOAD RASTER TABLE STATISTICS"
        )

        # ---------------------------------------------------------------------
        # 8. Determine missing tiles.
        # ---------------------------------------------------------------------

        expected_set = set(
            expected_tiles
        )

        tiles_to_append = [
            tile
            for tile in expected_tiles
            if tile not in loaded_before
        ]

        # Safety check.
        if loaded_before - expected_set:

            fail(
                "Existing database tiles contain filenames "
                "outside the expected India tile set."
            )

        print()
        print(
            "LOAD PLAN"
        )

        print(
            "-" * 80
        )

        print(
            f"Expected India tiles : "
            f"{len(expected_tiles)}"
        )

        print(
            f"Already loaded       : "
            f"{len(loaded_before)}"
        )

        print(
            f"Remaining to append  : "
            f"{len(tiles_to_append)}"
        )

        # ---------------------------------------------------------------------
        # 9. Temporarily remove raster constraints.
        #
        # The original table extent was established from N15E078 only.
        # The remaining 62 tiles expand the coverage extent.
        # ---------------------------------------------------------------------

        if tiles_to_append:

            drop_raster_constraints()

            constraints_dropped = True

            # -----------------------------------------------------------------
            # 10. Append missing tiles one at a time.
            # -----------------------------------------------------------------

            print()
            print(
                "Beginning append load..."
            )

            total_tiles = (
                len(tiles_to_append)
            )

            for index, tile_name in enumerate(
                tiles_to_append,
                start=1,
            ):

                tile_path = (
                    WORLD_COVER_DIR
                    / tile_name
                )

                block_count = load_tile(
                    tile_path=tile_path,
                    index=index,
                    total=total_tiles,
                )

                appended_tiles.append(
                    tile_name
                )

                appended_blocks += (
                    block_count
                )

        else:

            print()
            print(
                "No missing tiles require loading."
            )

        # ---------------------------------------------------------------------
        # 11. Analyze after load.
        # ---------------------------------------------------------------------

        if appended_tiles:

            analyze_target()

        # ---------------------------------------------------------------------
        # 12. Reapply raster constraints.
        # ---------------------------------------------------------------------

        if constraints_dropped:

            reapply_raster_constraints()

            constraints_dropped = False

        # ---------------------------------------------------------------------
        # 13. Verify complete 63-tile coverage.
        # ---------------------------------------------------------------------

        verify_final_tile_coverage(
            expected_tiles
        )

        # ---------------------------------------------------------------------
        # 14. Verify final raster statistics.
        # ---------------------------------------------------------------------

        final_stats = print_raster_stats(
            "FINAL RASTER TABLE STATISTICS"
        )

        # ---------------------------------------------------------------------
        # 15. Verify final spatial extent.
        # ---------------------------------------------------------------------

        verify_final_extent(
            final_stats
        )

        # ---------------------------------------------------------------------
        # 16. Verify GiST index.
        # ---------------------------------------------------------------------

        verify_gist_index()

        # ---------------------------------------------------------------------
        # 17. Functional coordinate lookup.
        # ---------------------------------------------------------------------

        verify_coordinate_lookup()

        # ---------------------------------------------------------------------
        # 18. Success.
        # ---------------------------------------------------------------------

        success = True

        final_loaded_tiles = (
            get_existing_tiles()
        )

        print()
        print("=" * 80)
        print(
            "WORLD COVER STEP 29: SUCCESS"
        )
        print("=" * 80)

        print()
        print(
            f"Expected tiles       : "
            f"{len(expected_tiles)}"
        )

        print(
            f"Loaded before run    : "
            f"{len(loaded_before)}"
        )

        print(
            f"Appended this run    : "
            f"{len(appended_tiles)}"
        )

        print(
            f"Blocks this run      : "
            f"{appended_blocks:,}"
        )

        print(
            f"Final tile count     : "
            f"{len(final_loaded_tiles)}"
        )

        print()
        print(
            f"Target: {TARGET}"
        )

        print()
        print(
            "WorldCover is now available as a permanent "
            "PostGIS Raster reference layer."
        )

    except KeyboardInterrupt:

        print()
        print(
            "WorldCover load interrupted by user."
        )

        # If constraints were dropped, restore them.
        if constraints_dropped:

            print()
            print(
                "Restoring raster constraints..."
            )

            try:

                reapply_raster_constraints()

            except Exception as restore_error:

                print()
                print(
                    "WARNING: Failed to restore raster constraints:"
                )

                print(
                    repr(restore_error)
                )

        raise

    except SystemExit:

        # Do not attempt recovery here because fail() already exits
        # intentionally at a controlled checkpoint.
        raise

    except Exception as exc:

        print()
        print("=" * 80)
        print(
            "UNEXPECTED FAILURE"
        )
        print("=" * 80)

        print(
            repr(exc)
        )

        # ---------------------------------------------------------------------
        # Safety recovery:
        #
        # If the load failed after constraints were dropped, rebuild them
        # before exiting.
        # ---------------------------------------------------------------------

        if constraints_dropped:

            print()
            print(
                "Load failed after constraints were removed."
            )

            print(
                "Attempting to restore raster constraints..."
            )

            try:

                reapply_raster_constraints()

                constraints_dropped = False

                print(
                    "Raster constraints restored."
                )

            except Exception as restore_error:

                print()
                print(
                    "WARNING: Could not restore raster constraints."
                )

                print(
                    repr(restore_error)
                )

        raise

    finally:

        write_run_log(
            expected_tiles=expected_tiles,
            loaded_before=loaded_before,
            appended_tiles=appended_tiles,
            appended_blocks=appended_blocks,
            started_at=started_at,
            success=success,
        )


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":

    main()