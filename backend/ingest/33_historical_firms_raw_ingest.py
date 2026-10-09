from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

import psycopg2
from psycopg2.extras import Json, execute_values


# ============================================================
# 33_historical_firms_raw_ingest.py
# SIH 2026 — HISTORICAL NASA FIRMS RAW INGESTION
#
# PURPOSE
#   Ingest the verified 2024 historical FIRMS CSV into:
#       raw.source_files
#       raw.firms_records
#
#   This stage ONLY creates the immutable RAW representation.
#   It does NOT modify STAGING or THERMAL tables.
#
# INPUT
#   viirs-jpss1_2024_India.csv
#
# DEFAULT INPUT PATH
#   C:\Users\ragha\Downloads\viirs-jpss1_2024_India.csv
#
# SAFETY
#   - Database must be industrial_thermal_intelligence.
#   - Original input is never modified.
#   - Exact source snapshot is copied to the ETL snapshot folder.
#   - SHA-256 is calculated before registration.
#   - Exact source-file re-runs are idempotently skipped.
#   - Raw records retain the original CSV values.
# ============================================================

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

EXPECTED_DATABASE = "industrial_thermal_intelligence"

SOURCE_NAME = "NASA_FIRMS"
DATASET_NAME = "VIIRS_JPSS1_2024_INDIA"
SOURCE_AGENCY = "NASA FIRMS"
SOURCE_VERSION = "2"
PIPELINE_NAME = "HISTORICAL_FIRMS_RAW_INGEST"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "HISTORICAL_FIRMS_RAW_INGEST"

DEFAULT_INPUT = Path(
    r"C:\Users\ragha\Downloads\viirs-jpss1_2024_India.csv"
)

SNAPSHOT_DIR = Path(
    r"C:\industrial_thermal_etl\logs\firms_snapshots\historical"
)

EXPECTED_COLUMNS = [
    "latitude",
    "longitude",
    "bright_ti4",
    "scan",
    "track",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "version",
    "bright_ti5",
    "frp",
    "daynight",
    "type",
]

BATCH_SIZE = 5000


def resolve_input_path() -> Path:
    configured = os.getenv("HISTORICAL_FIRMS_FILE", "").strip()
    path = Path(configured) if configured else DEFAULT_INPUT

    if not path.exists():
        raise FileNotFoundError(
            "Historical FIRMS CSV was not found.\n"
            f"Expected path: {path}\n"
            "You may override it with PowerShell:\n"
            '  $env:HISTORICAL_FIRMS_FILE="C:\\path\\file.csv"'
        )

    if not path.is_file():
        raise RuntimeError(f"Input path is not a file: {path}")

    return path


def connect_db():
    print("\n[1/7] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD is not set in this PowerShell session."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != EXPECTED_DATABASE:
        actual = conn.info.dbname
        conn.close()
        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            f"Expected database: {EXPECTED_DATABASE}"
        )

    print(f"Connected database: {conn.info.dbname}")
    return conn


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
                status,
                metadata
            )
            VALUES (%s, %s, %s, 'RUNNING', %s)
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                Json(
                    {
                        "source_name": SOURCE_NAME,
                        "dataset_name": DATASET_NAME,
                        "source_version": SOURCE_VERSION,
                        "input_type": "historical_csv",
                        "target_tables": [
                            "raw.source_files",
                            "raw.firms_records",
                        ],
                        "batch_size": BATCH_SIZE,
                    }
                ),
            ),
        )
        run_pk = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO audit.pipeline_stages (
                pipeline_run_id,
                stage_name,
                stage_order,
                status
            )
            VALUES (%s, %s, 1, 'RUNNING')
            RETURNING pipeline_stage_id;
            """,
            (run_pk, STAGE_NAME),
        )
        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


def sha256_file(path: Path) -> tuple[str, int]:
    print("\n[2/7] Calculating source SHA-256...")
    digest = hashlib.sha256()
    size = 0

    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)

    sha256 = digest.hexdigest()
    print(f"File size: {size:,} bytes")
    print(f"SHA-256 : {sha256}")
    return sha256, size


def copy_snapshot(path: Path, sha256: str) -> Path:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    snapshot_path = SNAPSHOT_DIR / f"{path.stem}_{sha256[:16]}.csv"

    if snapshot_path.exists():
        return snapshot_path

    shutil.copy2(path, snapshot_path)
    return snapshot_path


def check_existing_source(conn, sha256: str):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_file_id, original_filename, file_size_bytes
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s;
            """,
            (SOURCE_NAME, sha256),
        )
        return cur.fetchone()


def validate_header(path: Path) -> list[str]:
    print("\n[3/7] Validating CSV header...")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)

    if header is None:
        raise RuntimeError("Historical FIRMS CSV is empty.")

    if header != EXPECTED_COLUMNS:
        raise RuntimeError(
            "Historical FIRMS header does not match the expected 15-column contract.\n"
            f"Expected: {EXPECTED_COLUMNS}\n"
            f"Actual  : {header}"
        )

    print(f"Columns validated: {len(header)}")
    return header


def stable_source_record_id(row: dict[str, str]) -> str:
    material = "|".join(
        "" if row.get(column) is None else str(row.get(column))
        for column in EXPECTED_COLUMNS
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def normalize_csv_value(value: str | None) -> str | None:
    if value is None:
        return None
    return value


def register_source_file(
    conn,
    path: Path,
    sha256: str,
    size_bytes: int,
    snapshot_path: Path,
    run_pk: int,
):
    existing = check_existing_source(conn, sha256)
    if existing:
        return existing[0], True

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO raw.source_files (
                source_name,
                dataset_name,
                original_filename,
                file_type,
                source_agency,
                source_version,
                downloaded_at,
                file_size_bytes,
                sha256_hash,
                storage_uri,
                pipeline_run_id,
                notes
            )
            VALUES (
                %s, %s, %s, 'csv', %s, %s,
                CURRENT_TIMESTAMP, %s, %s, %s, %s, %s
            )
            RETURNING source_file_id;
            """,
            (
                SOURCE_NAME,
                DATASET_NAME,
                path.name,
                SOURCE_AGENCY,
                SOURCE_VERSION,
                size_bytes,
                sha256,
                str(snapshot_path),
                run_pk,
                (
                    "Historical 2024 VIIRS JPSS-1 FIRMS CSV. "
                    "Original file preserved as an immutable local snapshot."
                ),
            ),
        )
        return cur.fetchone()[0], False


def ingest_records(
    conn,
    path: Path,
    source_file_id: int,
):
    print("\n[5/7] Streaming records into raw.firms_records...")

    records_read = 0
    records_written = 0
    duplicate_ids = 0
    invalid_coordinates = 0
    invalid_frp = 0
    seen_ids: set[str] = set()
    batch = []

    insert_sql = """
        INSERT INTO raw.firms_records (
            source_file_id,
            source,
            source_record_id,
            payload
        )
        VALUES %s;
    """

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)

        if reader.fieldnames != EXPECTED_COLUMNS:
            raise RuntimeError(
                "CSV header changed during ingestion. Aborting."
            )

        for row in reader:
            records_read += 1

            # Preserve source values exactly as strings inside RAW.
            payload = {
                key: normalize_csv_value(row.get(key))
                for key in EXPECTED_COLUMNS
            }
            payload["_dataset"] = DATASET_NAME
            payload["_source_record_id_rule"] = (
                "SHA256(all 15 expected FIRMS source fields)"
            )
            payload["_ingest_scope"] = "historical_2024_india"

            latitude_text = row.get("latitude", "").strip()
            longitude_text = row.get("longitude", "").strip()
            frp_text = row.get("frp", "").strip()

            try:
                latitude = float(latitude_text)
                longitude = float(longitude_text)
            except (TypeError, ValueError):
                invalid_coordinates += 1
                continue

            if not (
                -90.0 <= latitude <= 90.0
                and -180.0 <= longitude <= 180.0
            ):
                invalid_coordinates += 1
                continue

            if frp_text:
                try:
                    frp = float(frp_text)
                except ValueError:
                    invalid_frp += 1
                    continue
                if frp < 0:
                    invalid_frp += 1
                    continue

            source_record_id = stable_source_record_id(row)

            if source_record_id in seen_ids:
                duplicate_ids += 1
                continue

            seen_ids.add(source_record_id)
            batch.append(
                (
                    source_file_id,
                    SOURCE_NAME,
                    source_record_id,
                    Json(payload),
                )
            )

            if len(batch) >= BATCH_SIZE:
                with conn.cursor() as cur:
                    execute_values(
                        cur,
                        insert_sql,
                        batch,
                        page_size=BATCH_SIZE,
                    )
                records_written += len(batch)
                batch.clear()

                if records_read % 50000 == 0:
                    print(
                        f"  processed={records_read:,} "
                        f"written={records_written:,}"
                    )

        if batch:
            with conn.cursor() as cur:
                execute_values(
                    cur,
                    insert_sql,
                    batch,
                    page_size=BATCH_SIZE,
                )
            records_written += len(batch)

    return {
        "records_read": records_read,
        "records_written": records_written,
        "duplicate_ids": duplicate_ids,
        "invalid_coordinates": invalid_coordinates,
        "invalid_frp": invalid_frp,
    }


def finish_stage(
    conn,
    run_pk: int,
    stage_pk: int,
    status: str,
    records_read: int,
    records_written: int,
    records_rejected: int,
    message: str,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET completed_at = CURRENT_TIMESTAMP,
                status = %s,
                records_in = %s,
                records_out = %s,
                records_rejected = %s,
                message = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                status,
                records_read,
                records_written,
                records_rejected,
                message,
                stage_pk,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET completed_at = CURRENT_TIMESTAMP,
                status = %s,
                records_read = %s,
                records_written = %s,
                records_rejected = %s,
                error_message = CASE
                    WHEN %s = 'SUCCESS' THEN NULL
                    ELSE %s
                END
            WHERE pipeline_run_id = %s;
            """,
            (
                "SUCCESS" if status in {"SUCCESS", "SKIPPED"} else status,
                records_read,
                records_written,
                records_rejected,
                "SUCCESS" if status in {"SUCCESS", "SKIPPED"} else status,
                message if status not in {"SUCCESS", "SKIPPED"} else None,
                run_pk,
            ),
        )

    conn.commit()


def main():
    path = resolve_input_path()
    print("=" * 72)
    print("STEP 33 — HISTORICAL FIRMS RAW INGEST")
    print("=" * 72)
    print(f"Input : {path}")
    print(f"Dataset: {DATASET_NAME}")

    conn = connect_db()
    run_pk = stage_pk = None

    try:
        run_pk, stage_pk, run_id = create_pipeline_run(conn)

        sha256, size_bytes = sha256_file(path)
        header = validate_header(path)
        snapshot_path = copy_snapshot(path, sha256)

        print("\n[4/7] Checking exact-snapshot idempotency...")
        existing = check_existing_source(conn, sha256)
        if existing:
            source_file_id = existing[0]
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM raw.firms_records
                    WHERE source_file_id = %s;
                    """,
                    (source_file_id,),
                )
                existing_count = cur.fetchone()[0]

            conn.commit()
            print("Exact snapshot already registered.")
            print(f"Source file ID       : {source_file_id}")
            print(f"Existing RAW records: {existing_count:,}")

            finish_stage(
                conn,
                run_pk,
                stage_pk,
                "SKIPPED",
                existing_count,
                existing_count,
                0,
                "Exact source snapshot already registered; no duplicate ingestion performed.",
            )
            print("\nRESULT: SKIPPED — exact snapshot already present.")
            return

        # Keep source-file registration and RAW loading in one transaction.
        source_file_id, was_existing = register_source_file(
            conn,
            path,
            sha256,
            size_bytes,
            snapshot_path,
            run_pk,
        )

        if was_existing:
            raise RuntimeError(
                "Source snapshot became registered concurrently. "
                "Re-run is safely stopped."
            )

        print(f"Source file ID: {source_file_id}")
        print(f"Snapshot     : {snapshot_path}")

        stats = ingest_records(
            conn,
            path,
            source_file_id,
        )

        # Commit source registration + all RAW records atomically.
        conn.commit()

        print("\n[6/7] Final source/RAW counts...")
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM raw.firms_records
                WHERE source_file_id = %s;
                """,
                (source_file_id,),
            )
            raw_count = cur.fetchone()[0]

        if raw_count != stats["records_written"]:
            raise RuntimeError(
                "RAW count verification failed: "
                f"expected {stats['records_written']}, found {raw_count}."
            )

        rejected = (
            stats["duplicate_ids"]
            + stats["invalid_coordinates"]
            + stats["invalid_frp"]
        )

        finish_stage(
            conn,
            run_pk,
            stage_pk,
            "SUCCESS",
            stats["records_read"],
            stats["records_written"],
            rejected,
            json.dumps(
                {
                    "source_file_id": source_file_id,
                    "sha256": sha256,
                    "header_columns": len(header),
                    "duplicate_ids": stats["duplicate_ids"],
                    "invalid_coordinates": stats["invalid_coordinates"],
                    "invalid_frp": stats["invalid_frp"],
                },
                separators=(",", ":"),
            ),
        )

        print("\n[7/7] SUCCESS")
        print(f"Records read       : {stats['records_read']:,}")
        print(f"Records written    : {stats['records_written']:,}")
        print(f"Duplicate IDs      : {stats['duplicate_ids']:,}")
        print(f"Invalid coordinates: {stats['invalid_coordinates']:,}")
        print(f"Invalid FRP        : {stats['invalid_frp']:,}")
        print(f"Source file ID     : {source_file_id}")
        print(f"Pipeline run ID    : {run_id}")

    except Exception as exc:
        conn.rollback()

        if run_pk is not None and stage_pk is not None:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE audit.pipeline_stages
                        SET completed_at = CURRENT_TIMESTAMP,
                            status = 'FAILED',
                            message = %s
                        WHERE pipeline_stage_id = %s;
                        """,
                        (str(exc), stage_pk),
                    )
                    cur.execute(
                        """
                        UPDATE audit.pipeline_runs
                        SET completed_at = CURRENT_TIMESTAMP,
                            status = 'FAILED',
                            error_message = %s
                        WHERE pipeline_run_id = %s;
                        """,
                        (str(exc), run_pk),
                    )
                conn.commit()
            except Exception:
                conn.rollback()

        print("\nRESULT: FAILED")
        print(str(exc))
        sys.exit(1)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
