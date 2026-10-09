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
# 04_petrochemical_raw_ingest.py
#
# PURPOSE
# -------
# Ingest the EXISTING project-ready petrochemical CSV into
# the PostgreSQL RAW layer.
#
# ACTUAL INPUT FILE
# -----------------
# C:\datasets\petrochemical_complexes_india_coordinates_filled.csv
#
# FLOW
# ----
# CSV
#   ↓
# audit.pipeline_runs
# audit.pipeline_stages
#   ↓
# raw.source_files
#   ↓
# raw.official_records
#
# IMPORTANT
# ---------
# 1. This script does NOT modify staging.* or core.*.
# 2. All source columns are preserved in JSONB.
# 3. The exact same file cannot be ingested twice.
# 4. The script refuses to run against another database.
# ============================================================


# ============================================================
# CONFIGURATION
# ============================================================

INPUT_FILE = Path(
    r"C:\datasets\petrochemical_complexes_india_coordinates_filled.csv"
)

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "PETROCHEMICAL_RAW_INGEST"
PIPELINE_VERSION = "1.2.0"

SOURCE_NAME = "PROJECT_VERIFIED_PETROCHEMICAL"
DATASET_NAME = "petrochemical_complexes_coordinate_enriched"


# ============================================================
# EXACT COLUMNS FROM THE ACTUAL CSV
# ============================================================

EXPECTED_COLUMNS = [
    "petrochemical_id",
    "site_id",
    "company",
    "site_name",
    "state",
    "district",
    "facility_category",
    "facility_categories",
    "latitude",
    "longitude",
    "coordinate_source",
    "coordinate_confidence",
    "coordinate_status",
    "coordinate_method",
    "osm_id",
    "osm_type",
    "osm_name",
    "polygon_status",
    "polygon_source",
    "polygon_source_url",
    "source_primary",
    "source_primary_url",
    "source_secondary",
    "source_secondary_url",
    "operational_status",
    "site_scope",
    "verification_status",
    "qc_status",
    "qc_reason",
    "notes",
]


# ============================================================
# FILE VALIDATION
# ============================================================

def validate_input_file() -> None:
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            "\nINPUT FILE NOT FOUND\n"
            f"Expected:\n{INPUT_FILE}\n"
        )

    if INPUT_FILE.suffix.lower() != ".csv":
        raise ValueError(
            f"Expected a CSV file, found: {INPUT_FILE.suffix}"
        )


def load_csv() -> pd.DataFrame:
    print("[1/6] Reading petrochemical CSV...")
    print(f"Input file: {INPUT_FILE}")

    dataframe = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        encoding="utf-8-sig",
    )

    actual_columns = list(dataframe.columns)

    missing_columns = [
        column
        for column in EXPECTED_COLUMNS
        if column not in actual_columns
    ]

    if missing_columns:
        raise ValueError(
            "\nCSV CONTRACT ERROR\n"
            "The following required columns are missing:\n"
            + "\n".join(
                f" - {column}"
                for column in missing_columns
            )
        )

    extra_columns = [
        column
        for column in actual_columns
        if column not in EXPECTED_COLUMNS
    ]

    print(f"Rows read     : {len(dataframe)}")
    print(f"Columns found : {len(actual_columns)}")
    print(f"Expected core : {len(EXPECTED_COLUMNS)}")

    if extra_columns:
        print("\nExtra columns detected.")
        print("They will also be preserved in RAW JSON:")
        for column in extra_columns:
            print(f" - {column}")

    return dataframe


# ============================================================
# HELPERS
# ============================================================

def clean_value(value):
    """Convert empty/NaN values to None."""
    if value is None:
        return None

    if pd.isna(value):
        return None

    if isinstance(value, str):
        value = value.strip()

        if value == "":
            return None

    return value


def calculate_sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


# ============================================================
# DATABASE CONNECTION
# ============================================================

def connect_database():
    print("\n[2/6] Connecting to PostgreSQL...")

    try:
        connection = psycopg2.connect(**DB_CONFIG)

    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

    # --------------------------------------------------------
    # HARD SAFETY CHECK
    # --------------------------------------------------------
    if connection.info.dbname != "industrial_thermal_intelligence":
        actual_database = connection.info.dbname
        connection.close()

        raise RuntimeError(
            "\nSAFETY CHECK FAILED\n"
            f"Connected database : {actual_database}\n"
            "Expected database  : industrial_thermal_intelligence\n"
            "No data was written."
        )

    print(
        f"Connected database: "
        f"{connection.info.dbname}"
    )

    return connection


# ============================================================
# AUDIT: PIPELINE RUN + STAGE
# ============================================================

def create_pipeline_run(connection):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:8]}"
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
                'PETROCHEMICAL_RAW_INGEST',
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
# SOURCE FILE REGISTRATION
# ============================================================

def register_source_file(
    connection,
    pipeline_run_id: int,
):
    print("\n[3/6] Registering source file...")

    file_hash = calculate_sha256(INPUT_FILE)
    file_size = INPUT_FILE.stat().st_size

    with connection.cursor() as cursor:

        cursor.execute(
            """
            SELECT
                source_file_id,
                original_filename
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s
            LIMIT 1;
            """,
            (
                SOURCE_NAME,
                file_hash,
            ),
        )

        existing = cursor.fetchone()

        if existing:
            source_file_id = existing[0]
            original_filename = existing[1]

            print(
                "Exact same source file already registered."
            )
            print(
                f"source_file_id : {source_file_id}"
            )
            print(
                f"filename       : {original_filename}"
            )

            return (
                source_file_id,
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
                SOURCE_NAME,
                DATASET_NAME,
                INPUT_FILE.name,
                (
                    "Project-verified petrochemical dataset "
                    "derived from the existing ChemIndia extraction "
                    "and coordinate/verification workflow."
                ),
                file_size,
                file_hash,
                str(INPUT_FILE),
                pipeline_run_id,
                (
                    "Existing project-ready petrochemical master "
                    "used as the input to the new standardized "
                    "ETL database."
                ),
            ),
        )

        source_file_id = cursor.fetchone()[0]

    connection.commit()

    print(
        f"Source File ID: {source_file_id}"
    )
    print(
        f"SHA-256       : {file_hash}"
    )

    return (
        source_file_id,
        True,
        file_hash,
    )


# ============================================================
# DUPLICATE PROTECTION
# ============================================================

def count_raw_records(
    connection,
    source_file_id: int,
) -> int:

    with connection.cursor() as cursor:

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM raw.official_records
            WHERE source_file_id = %s;
            """,
            (source_file_id,),
        )

        return int(cursor.fetchone()[0])


def validate_source_ids(
    dataframe: pd.DataFrame,
) -> None:

    source_ids = []

    for _, row in dataframe.iterrows():

        record_id = clean_value(
            row.get("petrochemical_id")
        )

        site_id = clean_value(
            row.get("site_id")
        )

        stable_id = record_id or site_id

        if stable_id:
            source_ids.append(
                str(stable_id).strip()
            )

    if not source_ids:
        raise ValueError(
            "No petrochemical_id or site_id values "
            "were found. Stable source identity is required."
        )

    counts = (
        pd.Series(source_ids)
        .value_counts()
    )

    duplicates = counts[counts > 1]

    if not duplicates.empty:

        print("\nDUPLICATE SOURCE IDENTIFIERS FOUND")

        for identifier, count in duplicates.items():
            print(
                f"  {identifier}: {count} records"
            )

        raise ValueError(
            "Duplicate petrochemical source identifiers "
            "were detected. RAW ingestion stopped."
        )

    print(
        f"Unique source identifiers: "
        f"{len(source_ids)}"
    )


# ============================================================
# RAW INGESTION
# ============================================================

def ingest_raw_records(
    connection,
    dataframe: pd.DataFrame,
    source_file_id: int,
) -> int:

    print(
        "\n[5/6] Writing rows into "
        "raw.official_records..."
    )

    existing = count_raw_records(
        connection,
        source_file_id,
    )

    if existing > 0:
        raise RuntimeError(
            "RAW records already exist for this exact "
            "source file.\n"
            f"source_file_id = {source_file_id}\n"
            f"existing rows  = {existing}\n"
            "Load stopped to prevent duplicates."
        )

    records = []

    for row_number, row in dataframe.iterrows():

        # Preserve EVERY column from the actual CSV.
        payload = {
            column: clean_value(row[column])
            for column in dataframe.columns
        }

        # Stable identity:
        # 1. petrochemical_id
        # 2. site_id
        # 3. deterministic CSV-row fallback
        source_record_id = (
            clean_value(
                payload.get("petrochemical_id")
            )
            or clean_value(
                payload.get("site_id")
            )
            or f"CSV_ROW_{row_number + 2}"
        )

        records.append(
            (
                source_file_id,
                SOURCE_NAME,
                DATASET_NAME,
                str(source_record_id),
                Json(payload),
            )
        )

    with connection.cursor() as cursor:

        execute_batch(
            cursor,
            """
            INSERT INTO raw.official_records (
                source_file_id,
                source_name,
                dataset_name,
                source_record_id,
                payload,
                ingested_at
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                CURRENT_TIMESTAMP
            );
            """,
            records,
            page_size=200,
        )

    connection.commit()

    print(
        f"RAW records inserted: {len(records)}"
    )

    return len(records)


# ============================================================
# AUDIT SUCCESS
# ============================================================

def mark_success(
    connection,
    pipeline_run_id: int,
    pipeline_stage_id: int,
    records_in: int,
    records_out: int,
):
    with connection.cursor() as cursor:

        cursor.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = 0
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_in,
                records_out,
                pipeline_stage_id,
            ),
        )

        cursor.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = 0
            WHERE pipeline_run_id = %s;
            """,
            (
                records_in,
                records_out,
                pipeline_run_id,
            ),
        )

    connection.commit()


# ============================================================
# AUDIT FAILURE
# ============================================================

def mark_failure(
    connection,
    pipeline_run_id,
    pipeline_stage_id,
    message,
):
    connection.rollback()

    with connection.cursor() as cursor:

        if pipeline_stage_id is not None:

            cursor.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    message = %s
                WHERE pipeline_stage_id = %s;
                """,
                (
                    str(message)[:4000],
                    pipeline_stage_id,
                ),
            )

        if pipeline_run_id is not None:

            cursor.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    str(message)[:4000],
                    pipeline_run_id,
                ),
            )

    connection.commit()


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 72)
    print("SIH 2026 — PETROCHEMICAL RAW INGESTION")
    print("=" * 72)

    validate_input_file()

    dataframe = load_csv()

    validate_source_ids(dataframe)

    connection = connect_database()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        print(
            "\n[3/6] Creating ETL audit records..."
        )

        (
            pipeline_run_id,
            pipeline_stage_id,
            run_id,
        ) = create_pipeline_run(
            connection
        )

        print(
            f"Pipeline Run ID   : {pipeline_run_id}"
        )

        print(
            f"Pipeline Stage ID : {pipeline_stage_id}"
        )

        print(
            f"Run ID             : {run_id}"
        )

        (
            source_file_id,
            is_new,
            file_hash,
        ) = register_source_file(
            connection,
            pipeline_run_id,
        )

        if not is_new:

            existing = count_raw_records(
                connection,
                source_file_id,
            )

            if existing > 0:

                raise RuntimeError(
                    "The exact same petrochemical CSV "
                    "has already been ingested into RAW.\n"
                    f"Existing RAW rows: {existing}\n"
                    "Nothing was inserted."
                )

        records_written = ingest_raw_records(
            connection,
            dataframe,
            source_file_id,
        )

        mark_success(
            connection,
            pipeline_run_id,
            pipeline_stage_id,
            len(dataframe),
            records_written,
        )

        print(
            "\n[6/6] RAW ingestion completed successfully."
        )

        print("\nINGEST SUMMARY")
        print("-" * 50)
        print(
            f"Input rows          : {len(dataframe)}"
        )
        print(
            f"RAW rows inserted   : {records_written}"
        )
        print(
            f"Source file ID      : {source_file_id}"
        )
        print(
            f"Dataset             : {DATASET_NAME}"
        )
        print(
            f"Pipeline run        : {pipeline_run_id}"
        )

        print("\n" + "=" * 72)
        print("PETROCHEMICAL RAW INGESTION SUCCESS")
        print("=" * 72)

    except Exception as exc:

        print(
            "\nPETROCHEMICAL RAW INGESTION FAILED"
        )
        print(exc)

        try:

            mark_failure(
                connection,
                pipeline_run_id,
                pipeline_stage_id,
                exc,
            )

        except Exception:

            connection.rollback()

        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()
