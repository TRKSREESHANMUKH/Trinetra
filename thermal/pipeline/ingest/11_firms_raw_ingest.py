from __future__ import annotations

import csv
import hashlib
import io
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg2
from psycopg2.extras import Json, execute_batch


# ============================================================
# 11_firms_raw_ingest.py
# SIH 2026 — NASA FIRMS RAW INGESTION
#
# PURPOSE
#   Download the project's selected FIRMS snapshot and land the
#   original observation records into:
#
#       raw.source_files
#       raw.firms_records
#
#   No staging / thermal / core tables are modified.
#
# SOURCE
#   NASA FIRMS
#   Dataset: VIIRS_NOAA21_NRT
#   Area: India screening bbox (68,6,98,38)
#   Window: 3 days
#
# API credential:
#   FIRMS_MAP_KEY or NASA_FIRMS_MAP_KEY environment variable
#
# IMPORTANT
#   The MAP_KEY is never printed and is never written into the DB.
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
DATASET_NAME = "VIIRS_NOAA21_NRT_INDIA_3DAY"
FIRMS_PRODUCT = "VIIRS_NOAA21_NRT"
FIRMS_AREA = "68,6,98,38"
FIRMS_DAYS = 3

PIPELINE_NAME = "FIRMS_RAW_INGEST"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "FIRMS_RAW_INGEST"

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
]


SNAPSHOT_DIR = Path(
    r"C:\industrial_thermal_etl\logs\firms_snapshots"
)


def get_map_key():
    key = (
        os.getenv("FIRMS_MAP_KEY")
        or os.getenv("NASA_FIRMS_MAP_KEY")
        or ""
    ).strip()

    if not key:
        raise RuntimeError(
            "FIRMS API key is not configured.\n"
            "Set one of these environment variables in PowerShell:\n"
            "  $env:FIRMS_MAP_KEY=\"<your key>\"\n"
            "or\n"
            "  $env:NASA_FIRMS_MAP_KEY=\"<your key>\"\n"
            "Do not paste the key into this Python file."
        )

    return key


def connect_db():
    print("\n[1/7] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD is not set in this PowerShell session."
        )

    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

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
            VALUES (
                %s,
                %s,
                %s,
                'RUNNING',
                %s
            )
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
                        "product": FIRMS_PRODUCT,
                        "area": FIRMS_AREA,
                        "days": FIRMS_DAYS,
                        "target_tables": [
                            "raw.source_files",
                            "raw.firms_records",
                        ],
                        "credential_source": (
                            "FIRMS_MAP_KEY or NASA_FIRMS_MAP_KEY "
                            "environment variable"
                        ),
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
            VALUES (
                %s,
                %s,
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (run_pk, STAGE_NAME),
        )

        stage_pk = cur.fetchone()[0]

    conn.commit()

    return run_pk, stage_pk, run_id


def build_url(map_key):
    return (
        "https://firms.modaps.eosdis.nasa.gov/"
        f"api/area/csv/{map_key}/"
        f"{FIRMS_PRODUCT}/{FIRMS_AREA}/{FIRMS_DAYS}"
    )


def download_snapshot(map_key):
    print("\n[2/7] Downloading NASA FIRMS snapshot...")
    print(f"Dataset : {FIRMS_PRODUCT}")
    print(f"Area    : {FIRMS_AREA}")
    print(f"Window  : {FIRMS_DAYS} days")

    url = build_url(map_key)

    request = Request(
        url,
        headers={
            "User-Agent": (
                "SIH-2026-Industrial-Thermal-Intelligence/1.0"
            )
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=120) as response:
            data = response.read()
            content_type = response.headers.get(
                "Content-Type",
                "",
            )
    except HTTPError as exc:
        body = exc.read().decode(
            "utf-8",
            errors="replace",
        )
        raise RuntimeError(
            "NASA FIRMS HTTP error "
            f"{exc.code}: {body[:1000]}"
        ) from exc
    except URLError as exc:
        raise RuntimeError(
            f"NASA FIRMS connection error: {exc.reason}"
        ) from exc

    if not data:
        raise RuntimeError(
            "NASA FIRMS returned an empty response."
        )

    SNAPSHOT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%dT%H%M%SZ")

    snapshot_path = (
        SNAPSHOT_DIR
        / f"firms_{FIRMS_PRODUCT.lower()}_"
        f"{FIRMS_AREA}_{FIRMS_DAYS}day_{timestamp}.csv"
    )

    snapshot_path.write_bytes(data)

    digest = hashlib.sha256(data).hexdigest()

    print(f"Snapshot file : {snapshot_path}")
    print(f"Snapshot bytes: {len(data):,}")
    print(f"SHA-256       : {digest}")
    print(f"Content-Type  : {content_type or 'unknown'}")

    return data, snapshot_path, digest


def parse_csv(data):
    print("\n[3/7] Parsing FIRMS CSV...")

    text = data.decode(
        "utf-8-sig",
        errors="replace",
    )

    reader = csv.DictReader(
        io.StringIO(text)
    )

    actual_columns = reader.fieldnames or []

    missing = [
        column
        for column in EXPECTED_COLUMNS
        if column not in actual_columns
    ]

    if missing:
        raise RuntimeError(
            "FIRMS CSV CONTRACT ERROR.\n"
            "Missing expected columns:\n"
            + "\n".join(
                f"  - {column}"
                for column in missing
            )
        )

    rows = []

    for row in reader:
        rows.append(
            {
                column: (
                    None
                    if row.get(column) in (None, "")
                    else row.get(column).strip()
                )
                for column in actual_columns
            }
        )

    print(f"Columns found : {len(actual_columns)}")
    print(f"Rows received : {len(rows)}")

    if not rows:
        print(
            "NASA FIRMS returned zero observations for this snapshot."
        )

    return rows, actual_columns


def to_float(value):
    if value is None or str(value).strip() == "":
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def stable_source_record_id(row):
    """
    FIRMS CSV uses observation attributes rather than a project-level
    universal ID. Build a deterministic SHA-256 ID from the complete
    expected observation fields so repeated ingestion of the same
    observation maps to the same source_record_id.
    """

    material = "|".join(
        "" if row.get(column) is None
        else str(row.get(column))
        for column in EXPECTED_COLUMNS
    )

    return hashlib.sha256(
        material.encode("utf-8")
    ).hexdigest()


def validate_and_enrich_rows(rows):
    print("\n[4/7] Validating FIRMS observations...")

    validated = []
    invalid = 0
    duplicate_ids = 0

    seen = set()

    for row in rows:
        source_record_id = stable_source_record_id(row)

        if source_record_id in seen:
            duplicate_ids += 1
            continue

        seen.add(source_record_id)

        latitude = to_float(row.get("latitude"))
        longitude = to_float(row.get("longitude"))
        frp = to_float(row.get("frp"))

        if latitude is None or longitude is None:
            invalid += 1
            continue

        if not (
            -90.0 <= latitude <= 90.0
            and -180.0 <= longitude <= 180.0
        ):
            invalid += 1
            continue

        if frp is not None and frp < 0:
            invalid += 1
            continue

        payload = dict(row)

        payload["_source_record_id_rule"] = (
            "SHA256(all expected FIRMS observation fields)"
        )

        payload["_dataset"] = DATASET_NAME

        validated.append(
            (
                source_record_id,
                payload,
            )
        )

    print(f"Validated rows     : {len(validated)}")
    print(f"Invalid rows       : {invalid}")
    print(f"Duplicate IDs      : {duplicate_ids}")

    if invalid:
        print(
            "Invalid observations were excluded from RAW insertion."
        )

    return validated, invalid, duplicate_ids


def register_source_file(
    conn,
    snapshot_path,
    sha256_hash,
    run_pk,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_file_id
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s;
            """,
            (
                SOURCE_NAME,
                sha256_hash,
            ),
        )

        existing = cur.fetchone()

        if existing:
            print(
                "\nExact FIRMS snapshot already registered."
            )
            print(
                f"Source File ID: {existing[0]}"
            )

            return existing[0], True

        cur.execute(
            """
            INSERT INTO raw.source_files (
                source_name,
                dataset_name,
                original_filename,
                file_type,
                source_url,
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
                %s,
                %s,
                %s,
                'csv',
                %s,
                'NASA FIRMS',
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
                snapshot_path.name,
                build_url("<REDACTED>"),
                FIRMS_PRODUCT,
                snapshot_path.stat().st_size,
                sha256_hash,
                str(snapshot_path),
                run_pk,
                (
                    "Three-day FIRMS India screening-bbox snapshot. "
                    "Initial project dataset is VIIRS NOAA-21 NRT. "
                    "MAP_KEY is intentionally not stored in provenance."
                ),
            ),
        )

        source_file_id = cur.fetchone()[0]

    conn.commit()

    return source_file_id, False


def load_existing_ids(conn, source_record_ids):
    if not source_record_ids:
        return set()

    existing = set()

    with conn.cursor() as cur:
        for start in range(
            0,
            len(source_record_ids),
            1000,
        ):
            chunk = source_record_ids[
                start:start + 1000
            ]

            cur.execute(
                """
                SELECT source_record_id
                FROM raw.firms_records
                WHERE source = %s
                  AND source_record_id = ANY(%s);
                """,
                (
                    SOURCE_NAME,
                    chunk,
                ),
            )

            existing.update(
                row[0]
                for row in cur.fetchall()
            )

    return existing


def insert_raw_records(
    conn,
    source_file_id,
    validated_rows,
):
    print("\n[5/7] Writing records into raw.firms_records...")

    ids = [
        source_record_id
        for source_record_id, _ in validated_rows
    ]

    existing_ids = load_existing_ids(
        conn,
        ids,
    )

    new_rows = [
        (source_record_id, payload)
        for source_record_id, payload in validated_rows
        if source_record_id not in existing_ids
    ]

    sql = """
        INSERT INTO raw.firms_records (
            source_file_id,
            source,
            source_record_id,
            payload
        )
        VALUES (
            %s,
            %s,
            %s,
            %s
        );
    """

    if new_rows:
        with conn.cursor() as cur:
            execute_batch(
                cur,
                sql,
                [
                    (
                        source_file_id,
                        SOURCE_NAME,
                        source_record_id,
                        Json(payload),
                    )
                    for source_record_id, payload in new_rows
                ],
                page_size=1000,
            )

    conn.commit()

    print(f"New RAW records inserted : {len(new_rows)}")
    print(
        f"Existing records skipped  : "
        f"{len(validated_rows) - len(new_rows)}"
    )

    return len(new_rows)


def finish_success(
    conn,
    run_pk,
    stage_pk,
    records_read,
    records_written,
    records_rejected,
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
                records_rejected = %s,
                message = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                (
                    f"FIRMS raw snapshot; "
                    f"source={SOURCE_NAME}; "
                    f"dataset={DATASET_NAME}"
                ),
                stage_pk,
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
                records_rejected = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                run_pk,
            ),
        )

    conn.commit()


def finish_failure(
    conn,
    run_pk,
    stage_pk,
    message,
):
    conn.rollback()

    with conn.cursor() as cur:
        if stage_pk is not None:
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
                    str(message)[:4000],
                    stage_pk,
                ),
            )

        if run_pk is not None:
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
                    str(message)[:4000],
                    run_pk,
                ),
            )

    conn.commit()


def main():
    print("=" * 72)
    print("SIH 2026 — NASA FIRMS RAW INGESTION")
    print("=" * 72)

    conn = connect_db()

    run_pk = None
    stage_pk = None

    try:
        print("\n[2/7] Creating ETL audit records...")

        run_pk, stage_pk, run_id = create_pipeline_run(
            conn
        )

        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID            : {run_id}")

        map_key = get_map_key()

        data, snapshot_path, sha256_hash = (
            download_snapshot(map_key)
        )

        rows, actual_columns = parse_csv(
            data
        )

        validated_rows, invalid, duplicate_ids = (
            validate_and_enrich_rows(rows)
        )

        print("\n[5/7] Registering source snapshot...")

        source_file_id, already_registered = (
            register_source_file(
                conn,
                snapshot_path,
                sha256_hash,
                run_pk,
            )
        )

        if already_registered:
            # The exact downloaded snapshot already exists in the RAW
            # file registry. Do not create duplicate file metadata.
            # We still proceed with record-level idempotency.
            pass

        inserted = insert_raw_records(
            conn,
            source_file_id,
            validated_rows,
        )

        print("\n[6/7] Writing audit completion...")

        finish_success(
            conn,
            run_pk,
            stage_pk,
            len(rows),
            inserted,
            invalid,
        )

        print("\n[7/7] FIRMS RAW ingestion completed.")

        print("\nFIRMS RAW SUMMARY")
        print("-" * 50)
        print(f"Dataset                 : {DATASET_NAME}")
        print(f"Product                 : {FIRMS_PRODUCT}")
        print(f"Rows downloaded         : {len(rows)}")
        print(
            f"Validated observations  : "
            f"{len(validated_rows)}"
        )
        print(
            f"Invalid observations   : "
            f"{invalid}"
        )
        print(
            f"Duplicate IDs in file  : "
            f"{duplicate_ids}"
        )
        print(
            f"New RAW records inserted: "
            f"{inserted}"
        )
        print(f"Source File ID          : {source_file_id}")
        print(f"Pipeline Run            : {run_pk}")
        print(f"Pipeline Stage          : {stage_pk}")

        print("\n" + "=" * 72)
        print("NASA FIRMS RAW INGESTION SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nNASA FIRMS RAW INGESTION FAILED")
        print(exc)

        try:
            finish_failure(
                conn,
                run_pk,
                stage_pk,
                exc,
            )
        except Exception:
            conn.rollback()

        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
