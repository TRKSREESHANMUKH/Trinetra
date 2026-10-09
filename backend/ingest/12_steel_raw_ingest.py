from __future__ import annotations

import hashlib
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import Json, execute_batch


# ============================================================
# STEP 12 — STEEL RAW INGEST
#
# PRIMARY SOURCE
#   C:\datasets\iron_steel_plants_india_operating.csv
#
# SUPPLEMENTARY SOURCE
#   C:\datasets\steel_plants.csv
#
# SCOPE
#   - RAW ONLY
#   - No STAGING / CORE writes
#   - Preserve source payloads in JSONB
#   - Supplementary source: India records only
#   - No geometry fabricated
# ============================================================


DATASET_DIR = Path(r"C:\datasets")

GEM_FILE = DATASET_DIR / "iron_steel_plants_india_operating.csv"
SUPPLEMENTARY_FILE = DATASET_DIR / "steel_plants.csv"


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "STEEL_RAW_INGEST"
PIPELINE_VERSION = "1.0.1"


GEM_SOURCE_NAME = "GEM_GLOBAL_IRON_STEEL_TRACKER"
GEM_DATASET_NAME = "INDIA_OPERATING_STEEL_PLANTS"

SUPP_SOURCE_NAME = "STEEL_PLANTS_SUPPLEMENTARY"
SUPP_DATASET_NAME = "STEEL_PLANTS_MIXED_COUNTRY"


GEM_REQUIRED_COLUMNS = [
    "name",
    "category",
    "mineral_type",
    "latitude",
    "longitude",
    "status",
    "capacity",
    "owner",
    "source",
    "location_precision",
    "source_url_or_reference",
]


SUPP_REQUIRED_COLUMNS = [
    "id",
    "name",
    "lat",
    "lon",
    "type",
    "fuel",
    "region",
    "country",
    "status",
    "capacity_tonnes",
    "emfpm10",
    "pm10_t_yr",
    "emfpm25",
    "pm25_t_yr",
    "emfso2",
    "so2_t_yr",
    "emfnox",
    "nox_t_yr",
    "source",
]


# ============================================================
# HELPERS
# ============================================================

def clean_value(value):
    """Convert empty values to None while preserving actual values."""
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass

    if isinstance(value, str):
        value = value.strip()
        return value if value else None

    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def ensure_file(path: Path):
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")


def read_csv(path: Path) -> pd.DataFrame:
    """
    Read CSV and normalize ONLY column-name whitespace.

    Example:
        ' fuel' -> 'fuel'

    Source values themselves are not changed here.
    """
    df = pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        encoding="utf-8-sig",
    )

    df.columns = [str(column).strip() for column in df.columns]

    return df


def validate_columns(
    df: pd.DataFrame,
    required_columns: list[str],
    label: str,
):
    missing = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing:
        raise ValueError(
            f"{label} is missing required columns:\n"
            + "\n".join(f" - {column}" for column in missing)
        )


def validate_coordinates(
    df: pd.DataFrame,
    latitude_column: str,
    longitude_column: str,
    label: str,
):
    latitude = pd.to_numeric(
        df[latitude_column],
        errors="coerce",
    )

    longitude = pd.to_numeric(
        df[longitude_column],
        errors="coerce",
    )

    missing_latitude = int(latitude.isna().sum())
    missing_longitude = int(longitude.isna().sum())

    invalid_latitude = int(
        ((latitude < -90) | (latitude > 90)).sum()
    )

    invalid_longitude = int(
        ((longitude < -180) | (longitude > 180)).sum()
    )

    print(f"{label} missing latitude  : {missing_latitude}")
    print(f"{label} missing longitude : {missing_longitude}")
    print(f"{label} invalid latitude  : {invalid_latitude}")
    print(f"{label} invalid longitude : {invalid_longitude}")


# ============================================================
# AUDIT
# ============================================================

def create_pipeline_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:8]}"
    )

    with conn.cursor() as cursor:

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
                'STEEL_RAW_INGEST',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cursor.fetchone()[0]

    conn.commit()

    return (
        pipeline_run_id,
        pipeline_stage_id,
        run_id,
    )


# ============================================================
# SOURCE REGISTRATION
# ============================================================

def register_source_file(
    conn,
    pipeline_run_id: int,
    source_name: str,
    dataset_name: str,
    path: Path,
    source_agency: str | None,
    notes: str,
):
    file_hash = sha256_file(path)
    file_size = path.stat().st_size

    with conn.cursor() as cursor:

        cursor.execute(
            """
            SELECT source_file_id
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s
            LIMIT 1;
            """,
            (
                source_name,
                file_hash,
            ),
        )

        existing = cursor.fetchone()

        if existing:
            return (
                existing[0],
                False,
                file_hash,
            )

        cursor.execute(
            """
            INSERT INTO raw.source_files (
                source_name,
                dataset_name,
                original_filename,
                file_type,
                source_agency,
                downloaded_at,
                file_size_bytes,
                sha256_hash,
                storage_uri,
                pipeline_run_id,
                notes
            )
            VALUES (
                %s,
                %s,
                %s,
                'csv',
                %s,
                CURRENT_TIMESTAMP,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            RETURNING source_file_id;
            """,
            (
                source_name,
                dataset_name,
                path.name,
                source_agency,
                file_size,
                file_hash,
                str(path),
                pipeline_run_id,
                notes,
            ),
        )

        source_file_id = cursor.fetchone()[0]

    conn.commit()

    return (
        source_file_id,
        True,
        file_hash,
    )


def existing_raw_count(
    conn,
    source_file_id: int,
) -> int:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM raw.official_records
            WHERE source_file_id = %s;
            """,
            (source_file_id,),
        )

        return int(cursor.fetchone()[0])


# ============================================================
# SOURCE RECORD IDS
# ============================================================

def gem_record_id(
    payload: dict,
    row_number: int,
) -> str:

    name = clean_value(
        payload.get("name")
    ) or "UNKNOWN"

    owner = clean_value(
        payload.get("owner")
    ) or "UNKNOWN"

    latitude = clean_value(
        payload.get("latitude")
    ) or "NA"

    longitude = clean_value(
        payload.get("longitude")
    ) or "NA"

    canonical = (
        f"{name}|{owner}|{latitude}|{longitude}"
    )

    if canonical == "UNKNOWN|UNKNOWN|NA|NA":
        return f"GEM_STEEL_ROW_{row_number}"

    digest = hashlib.sha1(
        canonical.encode("utf-8")
    ).hexdigest()[:20]

    return f"GEM_STEEL_{digest}"


def supplementary_record_id(
    payload: dict,
    row_number: int,
) -> str:

    source_id = clean_value(
        payload.get("id")
    )

    if source_id:
        return f"SUPP_STEEL_{source_id}"

    name = clean_value(
        payload.get("name")
    ) or "UNKNOWN"

    latitude = clean_value(
        payload.get("lat")
    ) or "NA"

    longitude = clean_value(
        payload.get("lon")
    ) or "NA"

    canonical = (
        f"{name}|{latitude}|{longitude}"
    )

    digest = hashlib.sha1(
        canonical.encode("utf-8")
    ).hexdigest()[:20]

    return (
        f"SUPP_STEEL_{digest}_{row_number}"
    )


# ============================================================
# RAW INSERT
# ============================================================

def insert_raw_records(
    conn,
    df: pd.DataFrame,
    source_file_id: int,
    source_name: str,
    dataset_name: str,
    id_builder,
    project_source_role: str,
) -> int:

    existing_count = existing_raw_count(
        conn,
        source_file_id,
    )

    if existing_count > 0:
        raise RuntimeError(
            f"RAW records already exist for "
            f"source_file_id={source_file_id}. "
            "Stopping to prevent duplicate ingestion."
        )

    records = []
    generated_ids = set()

    for index, row in df.iterrows():

        payload = {
            column: clean_value(row[column])
            for column in df.columns
        }

        # Project metadata.
        # Original source fields remain untouched.
        payload["_project_category"] = "STEEL"

        payload["_project_source_role"] = (
            project_source_role
        )

        if source_name == GEM_SOURCE_NAME:
            payload["_source_record_id_rule"] = (
                "SHA1(name|owner|latitude|longitude)"
            )
        else:
            payload["_source_record_id_rule"] = (
                "source id when present"
            )

        source_record_id = id_builder(
            payload,
            index + 2,
        )

        if source_record_id in generated_ids:
            raise ValueError(
                "Duplicate source_record_id generated: "
                f"{source_record_id}"
            )

        generated_ids.add(source_record_id)

        records.append(
            (
                source_file_id,
                source_name,
                dataset_name,
                source_record_id,
                Json(payload),
            )
        )

    with conn.cursor() as cursor:

        execute_batch(
            cursor,
            """
            INSERT INTO raw.official_records (
                source_file_id,
                source_name,
                dataset_name,
                source_record_id,
                payload
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s
            );
            """,
            records,
            page_size=250,
        )

    conn.commit()

    return len(records)


# ============================================================
# AUDIT FINISH
# ============================================================

def finish_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
):
    with conn.cursor() as cursor:

        cursor.execute(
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

        cursor.execute(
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


def finish_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):
    try:
        with conn.cursor() as cursor:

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
                (error_message[:4000], pipeline_run_id),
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

        print("=" * 72)
        print("STEP 12 — STEEL RAW INGEST")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. Files
        # ----------------------------------------------------

        print("\n[1/7] Reading source files...")

        ensure_file(GEM_FILE)
        ensure_file(SUPPLEMENTARY_FILE)

        gem = read_csv(GEM_FILE)
        supplementary = read_csv(
            SUPPLEMENTARY_FILE
        )

        print(
            f"GEM rows                 : {len(gem)}"
        )

        print(
            "Supplementary rows total : "
            f"{len(supplementary)}"
        )

        # ----------------------------------------------------
        # 2. Schema validation
        # ----------------------------------------------------

        print(
            "\n[2/7] Validating source schemas..."
        )

        validate_columns(
            gem,
            GEM_REQUIRED_COLUMNS,
            "GEM steel source",
        )

        validate_columns(
            supplementary,
            SUPP_REQUIRED_COLUMNS,
            "Supplementary steel source",
        )

        # ----------------------------------------------------
        # 3. Coordinates + India filter
        # ----------------------------------------------------

        print(
            "\n[3/7] Validating coordinates..."
        )

        validate_coordinates(
            gem,
            "latitude",
            "longitude",
            "GEM",
        )

        validate_coordinates(
            supplementary,
            "lat",
            "lon",
            "Supplementary",
        )

        supplementary["country_normalized"] = (
            supplementary["country"]
            .astype(str)
            .str.strip()
            .str.casefold()
        )

        supplementary_india = supplementary[
            supplementary["country_normalized"] == "india"
        ].copy()

        supplementary_india.drop(
            columns=["country_normalized"],
            inplace=True,
        )

        print(
            "\nSupplementary India rows: "
            f"{len(supplementary_india)}"
        )

        print(
            "Excluded non-India rows  : "
            f"{len(supplementary) - len(supplementary_india)}"
        )

        # ----------------------------------------------------
        # 4. Database
        # ----------------------------------------------------

        print(
            "\n[4/7] Connecting to PostgreSQL..."
        )

        if not DB_CONFIG["password"]:
            raise RuntimeError(
                "POSTGRES_PASSWORD environment variable "
                "is not set."
            )

        conn = psycopg2.connect(
            **DB_CONFIG
        )

        if (
            conn.info.dbname
            != "industrial_thermal_intelligence"
        ):
            actual_database = conn.info.dbname

            conn.close()

            raise RuntimeError(
                "SAFETY CHECK FAILED.\n"
                f"Connected database: {actual_database}\n"
                "Expected database: "
                "industrial_thermal_intelligence"
            )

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
        # 5. Register source snapshots
        # ----------------------------------------------------

        print(
            "\n[5/7] Registering source files..."
        )

        (
            gem_source_file_id,
            gem_is_new,
            gem_hash,
        ) = register_source_file(
            conn=conn,
            pipeline_run_id=pipeline_run_id,
            source_name=GEM_SOURCE_NAME,
            dataset_name=GEM_DATASET_NAME,
            path=GEM_FILE,
            source_agency="Global Energy Monitor",
            notes=(
                "Primary project Steel facility source. "
                "India operating steel-plant records. "
                "Source provenance preserved."
            ),
        )

        (
            supplementary_source_file_id,
            supplementary_is_new,
            supplementary_hash,
        ) = register_source_file(
            conn=conn,
            pipeline_run_id=pipeline_run_id,
            source_name=SUPP_SOURCE_NAME,
            dataset_name=SUPP_DATASET_NAME,
            path=SUPPLEMENTARY_FILE,
            source_agency=None,
            notes=(
                "Supplementary mixed-country Steel dataset. "
                "Only country=India rows are loaded by this "
                "project pipeline. Source agency was not "
                "inferred from the file."
            ),
        )

        print(
            "GEM source_file_id          : "
            f"{gem_source_file_id}"
            f" ({'new' if gem_is_new else 'already registered'})"
        )

        print(
            "Supplementary source_file_id: "
            f"{supplementary_source_file_id}"
            f" ({'new' if supplementary_is_new else 'already registered'})"
        )

        print(
            f"GEM SHA-256                 : {gem_hash}"
        )

        print(
            "Supplementary SHA-256       : "
            f"{supplementary_hash}"
        )

        # ----------------------------------------------------
        # 6. RAW writes
        # ----------------------------------------------------

        print(
            "\n[6/7] Writing RAW records..."
        )

        gem_written = insert_raw_records(
            conn=conn,
            df=gem,
            source_file_id=gem_source_file_id,
            source_name=GEM_SOURCE_NAME,
            dataset_name=GEM_DATASET_NAME,
            id_builder=gem_record_id,
            project_source_role=(
                "PRIMARY_STEEL_FACILITY"
            ),
        )

        supplementary_written = insert_raw_records(
            conn=conn,
            df=supplementary_india,
            source_file_id=supplementary_source_file_id,
            source_name=SUPP_SOURCE_NAME,
            dataset_name=SUPP_DATASET_NAME,
            id_builder=supplementary_record_id,
            project_source_role=(
                "SUPPLEMENTARY_STEEL_TECHNICAL"
            ),
        )

        total_written = (
            gem_written
            + supplementary_written
        )

        total_records_read = (
            len(gem)
            + len(supplementary)
        )

        # ----------------------------------------------------
        # 7. Audit success
        # ----------------------------------------------------

        finish_success(
            conn=conn,
            pipeline_run_id=pipeline_run_id,
            pipeline_stage_id=pipeline_stage_id,
            records_read=total_records_read,
            records_written=total_written,
        )

        print(
            "\n[7/7] STEEL RAW INGEST SUCCESS"
        )

        print("-" * 72)

        print(
            f"GEM input rows                  : {len(gem)}"
        )

        print(
            f"GEM RAW rows written            : {gem_written}"
        )

        print(
            "Supplementary input rows        : "
            f"{len(supplementary)}"
        )

        print(
            "Supplementary India rows        : "
            f"{len(supplementary_india)}"
        )

        print(
            "Supplementary RAW rows written  : "
            f"{supplementary_written}"
        )

        print(
            "Total source rows examined      : "
            f"{total_records_read}"
        )

        print(
            "Total RAW rows written          : "
            f"{total_written}"
        )

        print(
            f"Pipeline Run ID                 : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL RAW INGEST FAILED"
        )

        print("-" * 72)

        print(
            f"{type(exc).__name__}: {exc}"
        )

        if (
            conn is not None
            and pipeline_run_id is not None
        ):
            finish_failure(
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