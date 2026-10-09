from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2 import extras


# ============================================================================
# CONFIGURATION
# ============================================================================

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

DATABASE_NAME = "industrial_thermal_intelligence"

INPUT_FILE = Path(r"C:\datasets\CHETNA_Power_Plants_inventory.csv")

PIPELINE_NAME = "THERMAL_POWER_RAW_INGEST"
PIPELINE_VERSION = "1.0.0"

SOURCE_NAME = "CHETNA_POWER_PLANTS"
DATASET_NAME = "CHETNA_THERMAL_POWER_UNIT_YEAR"

REQUIRED_COLUMNS = [
    "zone_name",
    "type",
    "state_id",
    "fiscal_year",
    "plant_name",
    "unit",
    "possible_names",
    "latitude",
    "longitude",
    "unit_status",
    "start_year",
    "retired_year",
    "fuel_gem",
    "technology",
    "fuel1",
    "fuel2",
    "installed_capacity_mw",
    "monitored_capacity_mw",
    "net_generation_mu",
    "fuel_1_consumption_if_coal_only_national_coal",
    "fuel_1_consumption_only_for_imported_coal",
    "fuel_2_consumption",
    "gcvkcal_kg_fuel_1_if_coal_only_national_coal",
    "gcvkcal_kg_fuel_1_only_for_imported_coal",
    "gcvkcal_kg_fuel_2",
    "co2ton_fuel_1",
    "co2ton_fuel_2",
    "co2_fuel2_pct",
    "total_co2ton",
    "emission_factor_ton_mwh",
    "auxilary_cons_pct_cal",
    "is_emission_factor_predicted",
    "daily_agg_gross_GWh",
    "lower_95_prediction_emission_factor_ton_mwh",
    "upper_95_prediction_emission_factor_ton_mwh",
    "emission_factor_ton_mwh_knn_q05",
    "emission_factor_ton_mwh_knn_q25",
    "emission_factor_ton_mwh_knn_q75",
    "emission_factor_ton_mwh_knn_q95",
    "emission_factor_ton_mwh_knn_mean",
]

THERMAL_TYPES = {
    "THERMAL",
    "THER",
    "THER (GT)",
    "THER (DG)",
}

# The CHETNA file contains a small number of rows with trailing spaces in
# the type value. We normalize before filtering.
NORMALIZED_THERMAL_TYPES = {
    value.strip().upper() for value in THERMAL_TYPES
}


# ============================================================================
# HELPERS
# ============================================================================

def clean_text(value):
    if value is None:
        return None

    if pd.isna(value):
        return None

    value = str(value).strip()
    return value if value else None


def to_float(value):
    value = clean_text(value)
    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_int(value):
    value = clean_text(value)
    if value is None:
        return None

    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def connect_db():
    if DB_CONFIG["password"] == "":
        raise RuntimeError(
            "POSTGRES_PASSWORD is not set in this PowerShell session."
        )

    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

    if conn.info.dbname != DATABASE_NAME:
        actual = conn.info.dbname
        conn.close()
        raise RuntimeError(
            f"SAFETY CHECK FAILED: connected to '{actual}', "
            f"expected '{DATABASE_NAME}'."
        )

    print(f"Connected database: {conn.info.dbname}")
    return conn


# ============================================================================
# AUDIT
# ============================================================================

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
                status
            )
            VALUES (%s, %s, %s, 'RUNNING')
            RETURNING pipeline_run_id;
            """,
            (run_id, PIPELINE_NAME, PIPELINE_VERSION),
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
            (run_pk, PIPELINE_NAME),
        )
        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk, run_id


def finish_run(conn, run_pk, stage_pk, records_in, records_out, rejected):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (records_in, records_out, rejected, stage_pk),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET completed_at = CURRENT_TIMESTAMP,
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = %s
            WHERE pipeline_run_id = %s;
            """,
            (records_in, records_out, rejected, run_pk),
        )

    conn.commit()


def fail_run(conn, run_pk, stage_pk, message):
    conn.rollback()

    with conn.cursor() as cur:
        if stage_pk is not None:
            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    message = %s
                WHERE pipeline_stage_id = %s;
                """,
                (str(message)[:4000], stage_pk),
            )

        if run_pk is not None:
            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET completed_at = CURRENT_TIMESTAMP,
                    status = 'FAILED',
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (str(message)[:4000], run_pk),
            )

    conn.commit()


# ============================================================================
# SOURCE FILE REGISTRATION
# ============================================================================

def register_source_file(conn, run_pk, file_hash, file_size):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_file_id
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s
            LIMIT 1;
            """,
            (SOURCE_NAME, file_hash),
        )
        existing = cur.fetchone()

        if existing:
            source_file_id = existing[0]

            cur.execute(
                """
                SELECT COUNT(*)
                FROM raw.official_records
                WHERE source_file_id = %s;
                """,
                (source_file_id,),
            )
            existing_rows = cur.fetchone()[0]

            print(
                f"Exact same source file already registered: "
                f"source_file_id={source_file_id}, "
                f"existing_raw_rows={existing_rows}"
            )
            return source_file_id, True

        cur.execute(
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
                "CHETNA / Centre for Holistic Energy Transition and National Analysis",
                file_size,
                file_hash,
                str(INPUT_FILE),
                run_pk,
                (
                    "Supplementary thermal-power unit/year inventory. "
                    "Primary project source remains the ISRO-NITI "
                    "Geospatial Energy Map; this dataset is retained "
                    "with explicit CHETNA provenance."
                ),
            ),
        )

        source_file_id = cur.fetchone()[0]

    conn.commit()
    return source_file_id, False


# ============================================================================
# MAIN
# ============================================================================

def main():
    print("=" * 72)
    print("SIH 2026 — THERMAL POWER RAW INGESTION")
    print("=" * 72)

    print("\n[1/6] Reading CHETNA thermal-power CSV...")
    print(f"Input file: {INPUT_FILE}")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input file not found: {INPUT_FILE}")

    df = pd.read_csv(INPUT_FILE, low_memory=False)

    print(f"Rows read     : {len(df)}")
    print(f"Columns found : {len(df.columns)}")
    print(f"Expected cols : {len(REQUIRED_COLUMNS)}")

    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise RuntimeError(
            "Input schema mismatch. Missing columns:\n"
            + "\n".join(f" - {col}" for col in missing)
        )

    df.columns = [str(col).strip() for col in df.columns]

    df["_normalized_type"] = (
        df["type"]
        .astype("string")
        .fillna("")
        .str.strip()
        .str.upper()
    )

    type_counts = df["_normalized_type"].value_counts(dropna=False).to_dict()

    print("\nCHETNA type distribution:")
    for key, value in type_counts.items():
        display_key = key if key else "<NULL>"
        print(f"  {display_key}: {value}")

    thermal_df = df[
        df["_normalized_type"].isin(NORMALIZED_THERMAL_TYPES)
    ].copy()

    print(f"\nThermal rows retained: {len(thermal_df)}")

    if thermal_df.empty:
        raise RuntimeError("No thermal rows found after type filtering.")

    source_hash = sha256_file(INPUT_FILE)
    file_size = INPUT_FILE.stat().st_size

    print("\n[2/6] Connecting to PostgreSQL...")
    conn = connect_db()

    run_pk = None
    stage_pk = None

    try:
        print("\n[3/6] Creating ETL audit records...")
        run_pk, stage_pk, run_id = create_pipeline_run(conn)

        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID            : {run_id}")

        print("\n[3/6] Registering source file...")
        source_file_id, was_existing = register_source_file(
            conn,
            run_pk,
            source_hash,
            file_size,
        )

        print(f"Source File ID: {source_file_id}")
        print(f"SHA-256       : {source_hash}")

        # Idempotency guard for the exact source file.
        if was_existing:
            print("\n[4/6] Source file already exists.")
            print("No duplicate RAW rows will be inserted.")
            finish_run(
                conn,
                run_pk,
                stage_pk,
                len(thermal_df),
                0,
                0,
            )

            print("\nRAW INGESTION SKIPPED — EXACT SOURCE ALREADY REGISTERED")
            print("=" * 72)
            return

        print("\n[5/6] Writing thermal rows into raw.official_records...")

        inserted = 0

        with conn.cursor() as cur:
            for _, row in thermal_df.iterrows():
                payload = {}

                for column in REQUIRED_COLUMNS:
                    value = row[column]

                    if pd.isna(value):
                        payload[column] = None
                    else:
                        # Preserve the original source value as represented
                        # in the CSV. Numeric fields are kept as numbers where
                        # possible; complex/text fields remain strings.
                        if column in {
                            "latitude",
                            "longitude",
                            "installed_capacity_mw",
                            "monitored_capacity_mw",
                            "net_generation_mu",
                            "fuel_1_consumption_if_coal_only_national_coal",
                            "fuel_1_consumption_only_for_imported_coal",
                            "fuel_2_consumption",
                            "gcvkcal_kg_fuel_1_if_coal_only_national_coal",
                            "gcvkcal_kg_fuel_1_only_for_imported_coal",
                            "gcvkcal_kg_fuel_2",
                            "co2ton_fuel_1",
                            "co2ton_fuel_2",
                            "co2_fuel2_pct",
                            "total_co2ton",
                            "emission_factor_ton_mwh",
                            "auxilary_cons_pct_cal",
                            "daily_agg_gross_GWh",
                            "lower_95_prediction_emission_factor_ton_mwh",
                            "upper_95_prediction_emission_factor_ton_mwh",
                            "emission_factor_ton_mwh_knn_q05",
                            "emission_factor_ton_mwh_knn_q25",
                            "emission_factor_ton_mwh_knn_q75",
                            "emission_factor_ton_mwh_knn_q95",
                            "emission_factor_ton_mwh_knn_mean",
                        }:
                            numeric_value = to_float(value)
                            payload[column] = numeric_value
                        elif column in {
                            "start_year",
                            "retired_year",
                        }:
                            payload[column] = to_int(value)
                        elif column == "is_emission_factor_predicted":
                            payload[column] = str(value).strip().lower() in {
                                "true",
                                "1",
                                "yes",
                            }
                        else:
                            payload[column] = clean_text(value)

                # Stable source record ID for a unit-year record.
                zone = clean_text(row["zone_name"]) or ""
                plant = clean_text(row["plant_name"]) or ""
                unit = clean_text(row["unit"]) or ""
                fiscal_year = clean_text(row["fiscal_year"]) or ""
                source_record_id = "|".join(
                    [zone, plant, unit, fiscal_year]
                )

                payload["_source_type_normalized"] = (
                    clean_text(row["type"])
                )
                payload["_source_record_id_rule"] = (
                    "zone_name|plant_name|unit|fiscal_year"
                )

                cur.execute(
                    """
                    INSERT INTO raw.official_records (
                        source_file_id,
                        source_name,
                        dataset_name,
                        source_record_id,
                        payload
                    )
                    VALUES (%s, %s, %s, %s, %s);
                    """,
                    (
                        source_file_id,
                        SOURCE_NAME,
                        DATASET_NAME,
                        source_record_id,
                        extras.Json(payload),
                    ),
                )

                inserted += 1

        conn.commit()

        print(f"RAW records inserted: {inserted}")

        print("\n[6/6] Writing audit completion...")
        finish_run(
            conn,
            run_pk,
            stage_pk,
            len(thermal_df),
            inserted,
            0,
        )

        print("\nTHERMAL POWER RAW INGESTION SUMMARY")
        print("-" * 50)
        print(f"Input rows (all CHETNA)       : {len(df)}")
        print(f"Thermal rows retained         : {len(thermal_df)}")
        print(f"RAW rows inserted             : {inserted}")
        print(f"Source file ID                : {source_file_id}")
        print(f"Dataset                       : {DATASET_NAME}")
        print(f"Pipeline run                  : {run_pk}")
        print(f"Thermal types retained        : {', '.join(sorted(NORMALIZED_THERMAL_TYPES))}")

        print("\n" + "=" * 72)
        print("THERMAL POWER RAW INGESTION SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nTHERMAL POWER RAW INGESTION FAILED")
        print(exc)

        if conn is not None:
            try:
                fail_run(conn, run_pk, stage_pk, str(exc))
            except Exception:
                conn.rollback()

        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
