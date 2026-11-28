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
from psycopg2.extras import Json, execute_batch


# ============================================================
# 18_mining_raw_ingest.py
#
# PURPOSE
#   Load the Mining source snapshots into RAW.
#
# SOURCES
#   1. india_mining_facilities.csv              -> 2460 rows
#   2. india_mining_lease_boundaries.geojson    -> 2495 features
#   3. coal_mines_india_operating.csv           -> 366 rows
#   4. iron_ore_mines_india_operating.csv       -> 225 rows
#
# IMPORTANT
#   - RAW only. No STAGING or CORE writes.
#   - Original source attributes are preserved in JSONB payload.
#   - Lease geometry is preserved exactly as GeoJSON in RAW.
#   - No geometry is created/transformed here.
#   - Facility <-> lease linkage uses the source's exact
#     facility_id = mine_code relationship.
#   - No entity resolution is performed here.
# ============================================================


DATASET_DIR = Path(r"C:\datasets")

INPUTS = [
    {
        "source_name": "NGDR_MINING_FACILITIES",
        "dataset_name": "INDIA_MINING_FACILITIES",
        "path": DATASET_DIR / "india_mining_facilities.csv",
        "file_type": "csv",
        "source_agency": "NGDR / Major Lease dataset",
        "expected_rows": 2460,
    },
    {
        "source_name": "NGDR_MINING_LEASE_BOUNDARIES",
        "dataset_name": "INDIA_MINING_LEASE_BOUNDARIES",
        "path": DATASET_DIR / "india_mining_lease_boundaries.geojson",
        "file_type": "geojson",
        "source_agency": "NGDR / Major Lease dataset",
        "expected_rows": 2495,
    },
    {
        "source_name": "GEM_COAL_MINE_TRACKER",
        "dataset_name": "INDIA_OPERATING_COAL_MINES",
        "path": DATASET_DIR / "coal_mines_india_operating.csv",
        "file_type": "csv",
        "source_agency": "Global Energy Monitor - Coal Mine Tracker",
        "expected_rows": 366,
    },
    {
        "source_name": "GEM_IRON_ORE_MINE_TRACKER",
        "dataset_name": "INDIA_OPERATING_IRON_ORE_MINES",
        "path": DATASET_DIR / "iron_ore_mines_india_operating.csv",
        "file_type": "csv",
        "source_agency": "Global Energy Monitor - Global Iron Ore Mines Tracker",
        "expected_rows": 225,
    },
]

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

PIPELINE_NAME = "MINING_RAW_INGEST"
PIPELINE_VERSION = "1.0.0"


REQUIRED_CSV_COLUMNS = {
    "NGDR_MINING_FACILITIES": [
        "facility_id",
        "name",
        "mineral_type",
        "category",
        "latitude",
        "longitude",
        "state",
        "district",
        "lease_area_ha",
        "owner",
        "ownership_type",
        "mining_method",
        "mineral_class",
        "source",
        "location_precision",
    ],
    "GEM_COAL_MINE_TRACKER": [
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
    ],
    "GEM_IRON_ORE_MINE_TRACKER": [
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
    ],
}


def calculate_sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def clean_value(value):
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


def connect_database():
    print("\n[1/7] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.Error as exc:
        print("\nDATABASE CONNECTION FAILED")
        print(exc)
        sys.exit(1)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            "Expected database: industrial_thermal_intelligence"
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
                started_at,
                status
            )
            VALUES (
                %s, %s, %s,
                CURRENT_TIMESTAMP,
                'RUNNING'
            )
            RETURNING pipeline_run_id;
            """,
            (run_id, PIPELINE_NAME, PIPELINE_VERSION),
        )

        pipeline_run_id = cur.fetchone()[0]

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
                'MINING_RAW_INGEST',
                18,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


def validate_file_presence():
    print("\n[2/7] Checking Mining source files...")

    for item in INPUTS:
        path = item["path"]

        if not path.exists():
            raise FileNotFoundError(
                f"\nMining source file not found:\n{path}"
            )

        print(
            f"OK  {item['file_type'].upper():7} "
            f"{path.name}"
        )


def load_csv(path: Path, source_name: str) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        encoding="utf-8-sig",
    )

    required = REQUIRED_CSV_COLUMNS[source_name]

    missing = [column for column in required if column not in df.columns]

    if missing:
        raise ValueError(
            f"\nMissing required columns in {path.name}:\n"
            + "\n".join(f" - {column}" for column in missing)
        )

    return df


def validate_coordinates(df: pd.DataFrame, source_name: str):
    lat = pd.to_numeric(df["latitude"], errors="coerce")
    lon = pd.to_numeric(df["longitude"], errors="coerce")

    invalid_lat = int(lat.isna().sum() + ((lat < -90) | (lat > 90)).sum())
    invalid_lon = int(lon.isna().sum() + ((lon < -180) | (lon > 180)).sum())

    if invalid_lat or invalid_lon:
        raise ValueError(
            f"Invalid coordinates in {source_name}: "
            f"latitude={invalid_lat}, longitude={invalid_lon}"
        )

    print(
        f"  Coordinate validation: "
        f"latitude invalid={invalid_lat}, "
        f"longitude invalid={invalid_lon}"
    )


def validate_csv_sources():
    print("\n[3/7] Reading and validating CSV sources...")

    loaded = {}

    for item in INPUTS:
        if item["file_type"] != "csv":
            continue

        source_name = item["source_name"]
        path = item["path"]

        print(f"\nSource: {source_name}")
        print(f"File  : {path.name}")

        df = load_csv(path, source_name)

        validate_coordinates(df, source_name)

        if source_name == "NGDR_MINING_FACILITIES":
            facility_ids = (
                df["facility_id"]
                .astype(str)
                .str.strip()
            )

            if facility_ids.eq("").any():
                raise ValueError(
                    "NGDR mining master contains empty facility_id values."
                )

            duplicate_ids = int(facility_ids.duplicated().sum())

            if duplicate_ids:
                raise ValueError(
                    f"NGDR mining master contains {duplicate_ids} "
                    "duplicate facility_id values."
                )

            print(f"  Rows               : {len(df)}")
            print(f"  Unique facility_id : {facility_ids.nunique()}")

        else:
            print(f"  Rows: {len(df)}")

        expected = item["expected_rows"]

        if len(df) != expected:
            print(
                f"  WARNING: expected {expected} rows, "
                f"found {len(df)}."
            )

        loaded[source_name] = df

    return loaded


def load_geojson():
    print("\n[4/7] Reading and validating lease GeoJSON...")

    item = next(
        x for x in INPUTS
        if x["source_name"] == "NGDR_MINING_LEASE_BOUNDARIES"
    )

    path = item["path"]

    with path.open("r", encoding="utf-8-sig") as f:
        geojson = json.load(f)

    if geojson.get("type") != "FeatureCollection":
        raise ValueError(
            "Lease GeoJSON must be a FeatureCollection."
        )

    features = geojson.get("features")

    if not isinstance(features, list):
        raise ValueError(
            "Lease GeoJSON does not contain a valid features array."
        )

    mine_codes = []
    missing_mine_code = 0
    missing_geometry = 0
    geometry_type_counts = {}

    for feature_index, feature in enumerate(features):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry")

        mine_code = clean_value(properties.get("mine_code"))

        if mine_code is None:
            missing_mine_code += 1
        else:
            mine_codes.append(str(mine_code))

        if geometry is None:
            missing_geometry += 1
        else:
            geometry_type = geometry.get("type")

            if geometry_type is None:
                geometry_type = "UNKNOWN"

            geometry_type_counts[geometry_type] = (
                geometry_type_counts.get(geometry_type, 0) + 1
            )

        if feature.get("type") != "Feature":
            raise ValueError(
                f"Invalid GeoJSON feature type at index {feature_index}."
            )

    if missing_mine_code:
        raise ValueError(
            f"Lease GeoJSON contains {missing_mine_code} "
            "features without mine_code."
        )

    if missing_geometry:
        raise ValueError(
            f"Lease GeoJSON contains {missing_geometry} "
            "features without geometry."
        )

    duplicate_feature_codes = len(mine_codes) - len(set(mine_codes))

    print(f"  Features                : {len(features)}")
    print(f"  Unique mine_code values : {len(set(mine_codes))}")
    print(f"  Repeated mine_code refs : {duplicate_feature_codes}")
    print(f"  Geometry types          : {geometry_type_counts}")

    if len(features) != item["expected_rows"]:
        print(
            f"  WARNING: expected {item['expected_rows']} features, "
            f"found {len(features)}."
        )

    if len(set(mine_codes)) != 2460:
        print(
            "  WARNING: expected 2460 unique mine_code values."
        )

    return geojson


def register_source_file(
    conn,
    pipeline_run_id,
    item,
):
    path = item["path"]

    sha256 = calculate_sha256(path)
    file_size = path.stat().st_size

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_file_id
            FROM raw.source_files
            WHERE source_name = %s
              AND sha256_hash = %s
            LIMIT 1;
            """,
            (item["source_name"], sha256),
        )

        existing = cur.fetchone()

        if existing:
            source_file_id = existing[0]

            print(
                f"  Existing source_file_id={source_file_id}"
            )

            return source_file_id, False, sha256

        notes = (
            "Mining RAW source. "
            "Original source payload is preserved. "
            "Project geographic scope is India only. "
            "No geometry transformation performed at RAW stage."
        )

        if item["source_name"] == "NGDR_MINING_LEASE_BOUNDARIES":
            notes += (
                " Lease features are related to mining facilities "
                "through exact source key facility_id = mine_code. "
                "Multiple lease polygons per mine_code are preserved."
            )

        if item["source_name"] in {
            "GEM_COAL_MINE_TRACKER",
            "GEM_IRON_ORE_MINE_TRACKER",
        }:
            notes += (
                " Supplementary mineral-specific inventory; "
                "not treated as an independent canonical facility universe."
            )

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
                %s, %s, %s, %s,
                %s,
                CURRENT_TIMESTAMP,
                %s, %s, %s, %s, %s
            )
            RETURNING source_file_id;
            """,
            (
                item["source_name"],
                item["dataset_name"],
                path.name,
                item["file_type"],
                item["source_agency"],
                file_size,
                sha256,
                str(path),
                pipeline_run_id,
                notes,
            ),
        )

        source_file_id = cur.fetchone()[0]

    conn.commit()

    print(
        f"  Registered source_file_id={source_file_id} "
        f"SHA-256={sha256}"
    )

    return source_file_id, True, sha256


def raw_count_for_source_file(conn, source_file_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM raw.official_records
            WHERE source_file_id = %s;
            """,
            (source_file_id,),
        )

        return int(cur.fetchone()[0])


def deterministic_hash_id(prefix: str, raw_value: str) -> str:
    digest = hashlib.sha1(
        raw_value.encode("utf-8")
    ).hexdigest()[:16]

    return f"{prefix}_{digest}"


def ingest_csv_records(
    conn,
    item,
    df,
    source_file_id,
):
    existing = raw_count_for_source_file(conn, source_file_id)

    if existing > 0:
        raise RuntimeError(
            f"RAW records already exist for source_file_id={source_file_id}: "
            f"{existing} records. "
            "Stopping to prevent duplicate ingestion."
        )

    records = []
    source_ids = set()

    for row_index, row in df.iterrows():
        payload = {
            column: clean_value(row[column])
            for column in df.columns
        }

        payload["_project_category"] = "MINING"

        if item["source_name"] == "NGDR_MINING_FACILITIES":
            facility_id = clean_value(payload.get("facility_id"))

            source_record_id = f"MINE_{facility_id}"
            payload["_record_role"] = "CANONICAL_MINING_FACILITY"

        else:
            name = clean_value(payload.get("name")) or "UNKNOWN_NAME"
            owner = clean_value(payload.get("owner")) or "UNKNOWN_OWNER"
            lat = clean_value(payload.get("latitude")) or "NA"
            lon = clean_value(payload.get("longitude")) or "NA"

            base = f"{name}|{owner}|{lat}|{lon}"

            source_record_id = deterministic_hash_id(
                "MINERAL",
                base,
            )

            payload["_record_role"] = (
                "SUPPLEMENTARY_MINERAL_INVENTORY"
            )

        payload["_source_record_id_rule"] = (
            "facility_id for NGDR master; "
            "SHA1(name|owner|latitude|longitude) for GEM supplementary"
        )

        if source_record_id in source_ids:
            raise ValueError(
                f"Duplicate source_record_id generated: "
                f"{source_record_id}"
            )

        source_ids.add(source_record_id)

        records.append(
            (
                source_file_id,
                item["source_name"],
                item["dataset_name"],
                source_record_id,
                Json(payload),
            )
        )

    with conn.cursor() as cur:
        execute_batch(
            cur,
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
            records,
            page_size=500,
        )

    conn.commit()

    return len(records)


def ingest_geojson_records(
    conn,
    item,
    geojson,
    source_file_id,
):
    existing = raw_count_for_source_file(conn, source_file_id)

    if existing > 0:
        raise RuntimeError(
            f"RAW records already exist for source_file_id={source_file_id}: "
            f"{existing} records. "
            "Stopping to prevent duplicate ingestion."
        )

    records = []
    source_ids = set()

    features = geojson["features"]

    for feature_index, feature in enumerate(features):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry")

        mine_code = clean_value(properties.get("mine_code"))

        source_record_id = (
            f"LEASE_{mine_code}_FEATURE_{feature_index + 1}"
        )

        if source_record_id in source_ids:
            raise ValueError(
                f"Duplicate lease source_record_id: "
                f"{source_record_id}"
            )

        source_ids.add(source_record_id)

        payload = {
            "feature_index": feature_index,
            "feature_type": feature.get("type"),
            "properties": properties,
            "geometry": geometry,
        }

        payload["_project_category"] = "MINING"
        payload["_record_role"] = "MINING_LEASE_GEOMETRY"
        payload["_facility_link_rule"] = (
            "facility_id = mine_code"
        )
        payload["_multiple_polygons_allowed"] = True

        records.append(
            (
                source_file_id,
                item["source_name"],
                item["dataset_name"],
                source_record_id,
                Json(payload),
            )
        )

    with conn.cursor() as cur:
        execute_batch(
            cur,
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
            records,
            page_size=250,
        )

    conn.commit()

    return len(records)


def finish_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
):
    with conn.cursor() as cur:
        cur.execute(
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

        cur.execute(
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


def fail_pipeline(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):
    try:
        with conn.cursor() as cur:
            if pipeline_stage_id is not None:
                cur.execute(
                    """
                    UPDATE audit.pipeline_stages
                    SET
                        status = 'FAILED',
                        completed_at = CURRENT_TIMESTAMP
                    WHERE pipeline_stage_id = %s;
                    """,
                    (pipeline_stage_id,),
                )

            if pipeline_run_id is not None:
                cur.execute(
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


def main():
    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:
        validate_file_presence()

        conn = connect_database()

        (
            pipeline_run_id,
            pipeline_stage_id,
            run_id,
        ) = create_pipeline_run(conn)

        print(f"\nPipeline Run ID: {pipeline_run_id}")
        print(f"Run ID         : {run_id}")

        csv_data = validate_csv_sources()
        geojson = load_geojson()

        print("\n[5/7] Registering Mining source snapshots...")

        registered = {}

        for item in INPUTS:
            (
                source_file_id,
                is_new,
                sha256,
            ) = register_source_file(
                conn,
                pipeline_run_id,
                item,
            )

            registered[item["source_name"]] = {
                "source_file_id": source_file_id,
                "is_new": is_new,
                "sha256": sha256,
            }

        print("\n[6/7] Writing Mining records to raw.official_records...")

        total_read = 0
        total_written = 0

        # ----------------------------------------------------
        # 1. Canonical NGDR mining facilities
        # ----------------------------------------------------
        item = next(
            x for x in INPUTS
            if x["source_name"] == "NGDR_MINING_FACILITIES"
        )

        written = ingest_csv_records(
            conn,
            item,
            csv_data[item["source_name"]],
            registered[item["source_name"]]["source_file_id"],
        )

        total_read += len(csv_data[item["source_name"]])
        total_written += written

        print(
            f"  {item['source_name']}: "
            f"{written} RAW records"
        )

        # ----------------------------------------------------
        # 2. Lease GeoJSON
        # ----------------------------------------------------
        item = next(
            x for x in INPUTS
            if x["source_name"] == "NGDR_MINING_LEASE_BOUNDARIES"
        )

        written = ingest_geojson_records(
            conn,
            item,
            geojson,
            registered[item["source_name"]]["source_file_id"],
        )

        total_read += len(geojson["features"])
        total_written += written

        print(
            f"  {item['source_name']}: "
            f"{written} RAW records"
        )

        # ----------------------------------------------------
        # 3. Coal supplementary inventory
        # ----------------------------------------------------
        item = next(
            x for x in INPUTS
            if x["source_name"] == "GEM_COAL_MINE_TRACKER"
        )

        written = ingest_csv_records(
            conn,
            item,
            csv_data[item["source_name"]],
            registered[item["source_name"]]["source_file_id"],
        )

        total_read += len(csv_data[item["source_name"]])
        total_written += written

        print(
            f"  {item['source_name']}: "
            f"{written} RAW records"
        )

        # ----------------------------------------------------
        # 4. Iron ore supplementary inventory
        # ----------------------------------------------------
        item = next(
            x for x in INPUTS
            if x["source_name"] == "GEM_IRON_ORE_MINE_TRACKER"
        )

        written = ingest_csv_records(
            conn,
            item,
            csv_data[item["source_name"]],
            registered[item["source_name"]]["source_file_id"],
        )

        total_read += len(csv_data[item["source_name"]])
        total_written += written

        print(
            f"  {item['source_name']}: "
            f"{written} RAW records"
        )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read=total_read,
            records_written=total_written,
        )

        print("\n[7/7] MINING RAW INGEST SUCCESS")
        print("--------------------------------")
        print(f"Total source records read   : {total_read}")
        print(f"Total RAW records written   : {total_written}")
        print(f"Expected total              : 5546")
        print(f"Pipeline Run ID             : {pipeline_run_id}")

        print("\nSource breakdown:")
        print("  NGDR mining facilities    : 2460")
        print("  Lease GeoJSON features    : 2495")
        print("  GEM coal                  :  366")
        print("  GEM iron ore              :  225")
        print("  --------------------------------")
        print("  Total                     : 5546")

        if total_written != 5546:
            print(
                "\nWARNING: total RAW count differs from "
                "the expected 5546."
            )

    except Exception as exc:
        print("\nMINING RAW INGEST FAILED")
        print("--------------------------------")
        print(type(exc).__name__)
        print(exc)

        if conn is not None and pipeline_run_id is not None:
            fail_pipeline(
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
