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
# CONFIGURATION
# ============================================================

INPUT_FILE = Path(
    r"C:\datasets\oil_refineries_verified_coordinates_polygons_template.csv"
)

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "REFINERY_RAW_INGEST"
PIPELINE_VERSION = "1.0.0"

SOURCE_NAME = "PROJECT_VERIFIED_REFINERY"
DATASET_NAME = "verified_refinery_coordinates_polygons"


# ============================================================
# EXACT HEADER FROM YOUR CSV
# ============================================================

EXPECTED_COLUMNS = [
    "refinery_id",
    "company",
    "refinery_name",
    "state",
    "capacity_000_mt",
    "osm_id",
    "osm_type",
    "osm_name",
    "osm_operator",
    "latitude",
    "longitude",
    "source_ppac",
    "source_osm",
    "osm_status",
    "verified",
    "previous_latitude",
    "previous_longitude",
    "coordinate_change_status",
    "coordinate_verification_status",
    "coordinate_verification_note",
    "geometry_type",
    "polygon_status",
    "polygon_source",
    "polygon_wkt",
    "geometry_wkt",
    "polygon_download_url",
]


# ============================================================
# HELPERS
# ============================================================

def calculate_sha256(path: Path) -> str:
    sha256 = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(
            lambda: f.read(1024 * 1024),
            b"",
        ):
            sha256.update(chunk)

    return sha256.hexdigest()


def clean_value(value):
    """
    Convert blank/NaN values to None.
    RAW still preserves the actual supplied value for
    non-empty fields.
    """

    if value is None:
        return None

    if pd.isna(value):
        return None

    if isinstance(value, str):

        value = value.strip()

        if value == "":
            return None

    return value


def validate_input_file():

    if not INPUT_FILE.exists():

        raise FileNotFoundError(
            "\nInput file was not found:\n"
            f"{INPUT_FILE}"
        )

    if INPUT_FILE.suffix.lower() != ".csv":

        raise ValueError(
            f"Expected CSV but found: {INPUT_FILE.suffix}"
        )


def load_csv() -> pd.DataFrame:

    print(
        "[1/6] Reading refinery CSV..."
    )

    df = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        encoding="utf-8-sig",
    )

    actual_columns = list(
        df.columns
    )

    missing_columns = [
        column
        for column in EXPECTED_COLUMNS
        if column not in actual_columns
    ]

    if missing_columns:

        raise ValueError(
            "\nMissing required columns:\n"
            + "\n".join(
                f" - {column}"
                for column in missing_columns
            )
        )

    print(
        f"Rows read     : {len(df)}"
    )

    print(
        f"Columns found : {len(actual_columns)}"
    )

    return df


def connect_database():

    print(
        "\n[2/6] Connecting to PostgreSQL..."
    )

    try:

        conn = psycopg2.connect(
            **DB_CONFIG
        )

    except psycopg2.Error as exc:

        print(
            "\nDATABASE CONNECTION FAILED"
        )

        print(exc)

        sys.exit(1)

    # SAFETY CHECK
    if (
        conn.info.dbname
        != "industrial_thermal_intelligence"
    ):

        actual_database = (
            conn.info.dbname
        )

        conn.close()

        raise RuntimeError(
            "\nSAFETY CHECK FAILED.\n"
            f"Connected database: {actual_database}\n"
            "Expected database: "
            "industrial_thermal_intelligence\n"
        )

    print(
        f"Connected database: "
        f"{conn.info.dbname}"
    )

    return conn


# ============================================================
# AUDIT
# ============================================================

def create_pipeline_run(
    conn,
):

    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:8]}"
    )

    sql = """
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
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
            ),
        )

        pipeline_run_id = (
            cur.fetchone()[0]
        )

    conn.commit()

    return (
        pipeline_run_id,
        run_id,
    )


def create_pipeline_stage(
    conn,
    pipeline_run_id: int,
):

    sql = """
        INSERT INTO audit.pipeline_stages (
            pipeline_run_id,
            stage_name,
            stage_order,
            status
        )
        VALUES (
            %s,
            'RAW_REFINERY_INGEST',
            1,
            'RUNNING'
        )
        RETURNING pipeline_stage_id;
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                pipeline_run_id,
            ),
        )

        pipeline_stage_id = (
            cur.fetchone()[0]
        )

    conn.commit()

    return pipeline_stage_id


# ============================================================
# SOURCE FILE REGISTRATION
# ============================================================

def register_source_file(
    conn,
    pipeline_run_id: int,
):

    print(
        "\n[4/6] Registering source file..."
    )

    file_hash = calculate_sha256(
        INPUT_FILE
    )

    file_size = INPUT_FILE.stat().st_size

    # --------------------------------------------------------
    # Check exact file already registered
    # --------------------------------------------------------

    lookup_sql = """
        SELECT
            source_file_id,
            original_filename
        FROM raw.source_files
        WHERE source_name = %s
          AND sha256_hash = %s
        LIMIT 1;
    """

    with conn.cursor() as cur:

        cur.execute(
            lookup_sql,
            (
                SOURCE_NAME,
                file_hash,
            ),
        )

        existing = cur.fetchone()

    if existing:

        source_file_id = (
            existing[0]
        )

        print(
            "Same source file already registered.\n"
            f"source_file_id = {source_file_id}"
        )

        return (
            source_file_id,
            False,
            file_hash,
        )

    # --------------------------------------------------------
    # Register new source file
    # --------------------------------------------------------

    insert_sql = """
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
    """

    with conn.cursor() as cur:

        cur.execute(
            insert_sql,
            (
                SOURCE_NAME,
                DATASET_NAME,
                INPUT_FILE.name,
                "Project-verified refinery master",
                file_size,
                file_hash,
                str(INPUT_FILE),
                pipeline_run_id,
                (
                    "Previously verified refinery "
                    "coordinate/polygon master reused "
                    "as input for the standardized "
                    "SIH database."
                ),
            ),
        )

        source_file_id = (
            cur.fetchone()[0]
        )

    conn.commit()

    print(
        f"Source File ID: {source_file_id}"
    )

    return (
        source_file_id,
        True,
        file_hash,
    )


# ============================================================
# DUPLICATE SAFETY
# ============================================================

def count_existing_raw_records(
    conn,
    source_file_id: int,
) -> int:

    sql = """
        SELECT COUNT(*)
        FROM raw.official_records
        WHERE source_file_id = %s;
    """

    with conn.cursor() as cur:

        cur.execute(
            sql,
            (
                source_file_id,
            ),
        )

        return int(
            cur.fetchone()[0]
        )


# ============================================================
# RAW INGESTION
# ============================================================

def ingest_raw_records(
    conn,
    df: pd.DataFrame,
    source_file_id: int,
) -> int:

    print(
        "\n[5/6] Writing refinery rows "
        "into raw.official_records..."
    )

    existing_count = (
        count_existing_raw_records(
            conn,
            source_file_id,
        )
    )

    # --------------------------------------------------------
    # IDEMPOTENT BEHAVIOR
    # --------------------------------------------------------

    if existing_count > 0:

        print(
            "Exact source file already has "
            f"{existing_count} RAW records."
        )

        print(
            "No duplicate records will be inserted."
        )

        return 0

    # --------------------------------------------------------
    # Insert new records
    # --------------------------------------------------------

    insert_sql = """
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
    """

    rows = []

    # Use enumerate over dictionaries.
    #
    # start=2 because:
    #   row 1 = CSV header
    #   row 2 = first data row

    records = df.to_dict(
        orient="records"
    )

    for row_number, row in enumerate(
        records,
        start=2,
    ):

        payload = {
            column: clean_value(
                row[column]
            )
            for column in EXPECTED_COLUMNS
        }

        source_record_id = (
            payload.get(
                "refinery_id"
            )
        )

        # Safety fallback if refinery_id is unexpectedly empty.
        if not source_record_id:

            source_record_id = (
                f"CSV_ROW_{row_number}"
            )

        rows.append(
            (
                source_file_id,
                SOURCE_NAME,
                DATASET_NAME,
                str(source_record_id),
                Json(payload),
            )
        )

    with conn.cursor() as cur:

        execute_batch(
            cur,
            insert_sql,
            rows,
            page_size=200,
        )

    conn.commit()

    print(
        f"RAW records inserted: "
        f"{len(rows)}"
    )

    return len(rows)


# ============================================================
# AUDIT COMPLETION
# ============================================================

def mark_success(
    conn,
    pipeline_run_id: int,
    pipeline_stage_id: int,
    records_read: int,
    records_written: int,
):

    with conn.cursor() as cur:

        cur.execute(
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
                records_read,
                records_written,
                pipeline_stage_id,
            ),
        )

        cur.execute(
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
                records_read,
                records_written,
                pipeline_run_id,
            ),
        )

    conn.commit()


def mark_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):

    conn.rollback()

    with conn.cursor() as cur:

        if pipeline_stage_id is not None:

            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    message = %s
                WHERE pipeline_stage_id = %s;
                """,
                (
                    error_message[:4000],
                    pipeline_stage_id,
                ),
            )

        if pipeline_run_id is not None:

            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    error_message[:4000],
                    pipeline_run_id,
                ),
            )

    conn.commit()


# ============================================================
# MAIN
# ============================================================

def main():

    print(
        "=" * 72
    )

    print(
        "SIH 2026 — REFINERY RAW INGESTION"
    )

    print(
        "=" * 72
    )

    # --------------------------------------------------------
    # 1. Validate
    # --------------------------------------------------------

    validate_input_file()

    df = load_csv()

    # --------------------------------------------------------
    # 2. Connect
    # --------------------------------------------------------

    conn = connect_database()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        # ----------------------------------------------------
        # 3. Audit
        # ----------------------------------------------------

        print(
            "\n[3/6] Creating ETL audit records..."
        )

        (
            pipeline_run_id,
            run_id,
        ) = create_pipeline_run(
            conn
        )

        pipeline_stage_id = (
            create_pipeline_stage(
                conn,
                pipeline_run_id,
            )
        )

        print(
            f"Pipeline Run ID   : "
            f"{pipeline_run_id}"
        )

        print(
            f"Pipeline Stage ID : "
            f"{pipeline_stage_id}"
        )

        print(
            f"Run ID            : "
            f"{run_id}"
        )

        # ----------------------------------------------------
        # 4. Source registration
        # ----------------------------------------------------

        (
            source_file_id,
            is_new_source,
            file_hash,
        ) = register_source_file(
            conn,
            pipeline_run_id,
        )

        print(
            f"SHA-256           : "
            f"{file_hash}"
        )

        # ----------------------------------------------------
        # 5. RAW ingestion
        # ----------------------------------------------------

        records_written = (
            ingest_raw_records(
                conn,
                df,
                source_file_id,
            )
        )

        # ----------------------------------------------------
        # Audit success.
        #
        # Important:
        # records_written = 0 is SUCCESS for an exact
        # duplicate/idempotent rerun.
        # ----------------------------------------------------

        mark_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            len(df),
            records_written,
        )

        print(
            "\n[6/6] RAW ingestion "
            "completed successfully."
        )

        if not is_new_source:

            print(
                "Operation type     : "
                "IDEMPOTENT NO-OP"
            )

        else:

            print(
                "Operation type     : "
                "NEW SOURCE INGESTION"
            )

        print(
            f"Records read       : "
            f"{len(df)}"
        )

        print(
            f"Records written    : "
            f"{records_written}"
        )

        print(
            "=" * 72
        )

        print(
            "SUCCESS"
        )

        print(
            "=" * 72
        )

    except Exception as exc:

        error_message = str(
            exc
        )

        print(
            "\nRAW INGESTION FAILED"
        )

        print(
            error_message
        )

        try:

            mark_failure(
                conn,
                pipeline_run_id,
                pipeline_stage_id,
                error_message,
            )

        except Exception as audit_error:

            print(
                "Could not update audit failure:",
                audit_error,
            )

        raise

    finally:

        conn.close()


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()