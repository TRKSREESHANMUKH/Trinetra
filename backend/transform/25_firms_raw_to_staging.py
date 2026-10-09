import os
import sys
import json
from datetime import datetime, timezone

import psycopg2
from psycopg2.extras import execute_values


# ============================================================
# STEP 25
# NASA FIRMS RAW -> STAGING
#
# Database: industrial_thermal_intelligence
# Scope: INDIA ONLY
#
# Architecture:
#   RAW
#     ↓
#   Python field/value validation
#     ↓
#   Temporary PostgreSQL table
#     ↓
#   ONE set-based PostGIS India boundary operation
#     ↓
#   STAGING
#
# India boundary is stored once in:
#   reference.india_boundary
# ============================================================


DB_NAME = "industrial_thermal_intelligence"

SOURCE_NAME = "NASA_FIRMS"
EXPECTED_SOURCE_FILE_ID = 10

PIPELINE_NAME = "FIRMS_RAW_TO_STAGING"
PIPELINE_VERSION = "1.1.0"

BOUNDARY_SCHEMA = "reference"
BOUNDARY_TABLE = "india_boundary"

REQUIRED_FIRMS_FIELDS = {
    "latitude",
    "longitude",
    "frp",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "daynight",
    "version",
    "bright_ti4",
    "bright_ti5",
    "scan",
    "track",
}


def fail(message):
    print(f"ERROR: {message}")
    sys.exit(1)


def get_connection():
    password = os.environ.get("POSTGRES_PASSWORD")

    if not password:
        fail("POSTGRES_PASSWORD environment variable is not configured.")

    return psycopg2.connect(
        host="localhost",
        port=5432,
        dbname=DB_NAME,
        user="postgres",
        password=password,
    )


def verify_database(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT current_database();")
        current_db = cur.fetchone()[0]

    if current_db != DB_NAME:
        fail(
            f"Database safety check failed. "
            f"Expected '{DB_NAME}', got '{current_db}'."
        )


def verify_boundary(conn):
    """
    Verify the reusable India ADM0 reference layer before
    processing FIRMS records.
    """

    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT
                COUNT(*),
                COUNT(*) FILTER (
                    WHERE country_code = 'IND'
                      AND boundary_level = 'ADM0'
                ),
                COUNT(*) FILTER (
                    WHERE ST_GeometryType(geom) = 'ST_MultiPolygon'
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
            FROM {BOUNDARY_SCHEMA}.{BOUNDARY_TABLE};
            """
        )

        (
            total,
            india_adm0,
            multipolygon_count,
            srid_4326_count,
            valid_count,
            nonempty_count,
        ) = cur.fetchone()

    if total != 1:
        fail(
            f"Expected exactly 1 India boundary row, found {total}."
        )

    if india_adm0 != 1:
        fail("India ADM0 boundary validation failed.")

    if multipolygon_count != 1:
        fail("India boundary must be a MultiPolygon.")

    if srid_4326_count != 1:
        fail("India boundary SRID must be 4326.")

    if valid_count != 1:
        fail("India boundary geometry is invalid.")

    if nonempty_count != 1:
        fail("India boundary geometry is empty.")

    return True


def parse_float(value):
    if value is None:
        return None

    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return None


def parse_time(acq_time):
    """
    NASA FIRMS acquisition time is represented as HHMM/HMM.
    FIRMS acquisition timestamps are UTC.
    """

    if acq_time is None:
        return None

    value = str(acq_time).strip()

    if not value:
        return None

    try:
        value = value.zfill(4)

        hour = int(value[:2])
        minute = int(value[2:])

        if hour > 23 or minute > 59:
            return None

        return f"{hour:02d}:{minute:02d}:00"

    except (ValueError, TypeError):
        return None


def validate_payload(payload):
    errors = []

    if not isinstance(payload, dict):
        return (
            None,
            None,
            None,
            None,
            "PAYLOAD_NOT_OBJECT",
        )

    missing = REQUIRED_FIRMS_FIELDS - set(payload.keys())

    if missing:
        errors.append(
            "MISSING_FIELDS:" + ",".join(sorted(missing))
        )

    latitude = parse_float(payload.get("latitude"))
    longitude = parse_float(payload.get("longitude"))
    frp = parse_float(payload.get("frp"))

    if latitude is None:
        errors.append("INVALID_LATITUDE")
    elif not (-90 <= latitude <= 90):
        errors.append("LATITUDE_OUT_OF_RANGE")

    if longitude is None:
        errors.append("INVALID_LONGITUDE")
    elif not (-180 <= longitude <= 180):
        errors.append("LONGITUDE_OUT_OF_RANGE")

    if frp is None:
        errors.append("INVALID_FRP")
    elif frp < 0:
        errors.append("FRP_NEGATIVE")

    acquisition_date = payload.get("acq_date")

    if not acquisition_date:
        errors.append("MISSING_ACQUISITION_DATE")

    acquisition_time = parse_time(payload.get("acq_time"))

    if payload.get("acq_time") is not None and acquisition_time is None:
        errors.append("INVALID_ACQUISITION_TIME")

    return (
        latitude,
        longitude,
        frp,
        acquisition_time,
        " | ".join(errors) if errors else None,
    )


def create_audit_run(conn):
    with conn.cursor() as cur:
        run_id = (
            f"FIRMS_STAGING_"
            f"{datetime.now(timezone.utc):%Y%m%d_%H%M%S_%f}"
        )

        cur.execute(
            """
            INSERT INTO audit.pipeline_runs (
                run_id,
                pipeline_name,
                pipeline_version,
                source_snapshot,
                status,
                records_read,
                records_written,
                records_rejected,
                metadata
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                'RUNNING',
                0,
                0,
                0,
                %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                f"source_file_id={EXPECTED_SOURCE_FILE_ID}",
                json.dumps(
                    {
                        "source": SOURCE_NAME,
                        "source_file_id": EXPECTED_SOURCE_FILE_ID,
                        "boundary_schema": BOUNDARY_SCHEMA,
                        "boundary_table": BOUNDARY_TABLE,
                        "spatial_method": "ST_Covers",
                        "scope": "INDIA_ADM0",
                        "implementation": "SET_BASED_POSTGIS",
                    }
                ),
            ),
        )

        pipeline_run_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id


def create_audit_stage(conn, pipeline_run_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit.pipeline_stages (
                pipeline_run_id,
                stage_name,
                stage_order,
                status,
                records_in,
                records_out,
                records_rejected
            )
            VALUES (
                %s,
                'RAW_TO_STAGING',
                1,
                'RUNNING',
                0,
                0,
                0
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_stage_id


def update_audit_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
    records_rejected,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                status = 'SUCCESS',
                records_in = %s,
                records_out = %s,
                records_rejected = %s
            WHERE pipeline_stage_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                pipeline_stage_id,
            ),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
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
                pipeline_run_id,
            ),
        )

    conn.commit()


def update_audit_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):
    with conn.cursor() as cur:

        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET status = 'FAILED'
            WHERE pipeline_stage_id = %s;
            """,
            (pipeline_stage_id,),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status = 'FAILED',
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (str(error_message)[:4000], pipeline_run_id),
        )

    conn.commit()


def main():

    print("=" * 72)
    print("STEP 25 - NASA FIRMS RAW -> STAGING")
    print("=" * 72)
    print("Implementation : SET-BASED POSTGIS")
    print("India scope    : ADM0 boundary")
    print()

    conn = None
    pipeline_run_id = None
    pipeline_stage_id = None

    try:

        # --------------------------------------------------------
        # Database
        # --------------------------------------------------------

        conn = get_connection()
        verify_database(conn)

        # --------------------------------------------------------
        # Verify reusable India boundary
        # --------------------------------------------------------

        verify_boundary(conn)

        print("India boundary : VERIFIED")

        # --------------------------------------------------------
        # Audit
        # --------------------------------------------------------

        pipeline_run_id = create_audit_run(conn)

        pipeline_stage_id = create_audit_stage(
            conn,
            pipeline_run_id,
        )

        print(f"Pipeline Run ID   : {pipeline_run_id}")
        print(f"Pipeline Stage ID : {pipeline_stage_id}")
        print()

        # --------------------------------------------------------
        # Read RAW
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    raw_firms_id,
                    source_file_id,
                    source,
                    source_record_id,
                    payload,
                    ingested_at
                FROM raw.firms_records
                WHERE source_file_id = %s
                  AND source = %s
                ORDER BY raw_firms_id;
                """,
                (
                    EXPECTED_SOURCE_FILE_ID,
                    SOURCE_NAME,
                ),
            )

            raw_rows = cur.fetchall()

        records_read = len(raw_rows)

        print(f"RAW records        : {records_read}")

        if records_read == 0:
            raise RuntimeError(
                "No NASA FIRMS RAW records found for the expected source file."
            )

        # --------------------------------------------------------
        # Duplicate RAW IDs
        # --------------------------------------------------------

        source_ids = [
            row[3]
            for row in raw_rows
            if row[3] is not None
        ]

        duplicate_ids = (
            len(source_ids) - len(set(source_ids))
        )

        print(f"Duplicate RAW IDs  : {duplicate_ids}")

        if duplicate_ids != 0:
            raise RuntimeError(
                "Duplicate source_record_id values detected in RAW."
            )

        # --------------------------------------------------------
        # Normalize / validate in Python
        # --------------------------------------------------------

        normalized_rows = []

        for (
            raw_firms_id,
            source_file_id,
            source,
            source_record_id,
            payload,
            ingested_at,
        ) in raw_rows:

            (
                latitude,
                longitude,
                frp,
                acquisition_time,
                validation_reason,
            ) = validate_payload(payload)

            acquisition_date = (
                payload.get("acq_date")
                if isinstance(payload, dict)
                else None
            )

            if validation_reason:
                normalized_rows.append(
                    (
                        raw_firms_id,
                        source_file_id,
                        source,
                        source_record_id,
                        latitude,
                        longitude,
                        parse_float(
                            payload.get("bright_ti4")
                        ) if isinstance(payload, dict) else None,
                        parse_float(
                            payload.get("bright_ti5")
                        ) if isinstance(payload, dict) else None,
                        parse_float(
                            payload.get("scan")
                        ) if isinstance(payload, dict) else None,
                        parse_float(
                            payload.get("track")
                        ) if isinstance(payload, dict) else None,
                        frp,
                        acquisition_date,
                        acquisition_time,
                        payload.get("satellite")
                        if isinstance(payload, dict) else None,
                        payload.get("instrument")
                        if isinstance(payload, dict) else None,
                        payload.get("confidence")
                        if isinstance(payload, dict) else None,
                        payload.get("daynight")
                        if isinstance(payload, dict) else None,
                        payload.get("version")
                        if isinstance(payload, dict) else None,
                        "INVALID",
                        validation_reason,
                    )
                )

                continue

            normalized_rows.append(
                (
                    raw_firms_id,
                    source_file_id,
                    source,
                    source_record_id,
                    latitude,
                    longitude,
                    parse_float(payload.get("bright_ti4")),
                    parse_float(payload.get("bright_ti5")),
                    parse_float(payload.get("scan")),
                    parse_float(payload.get("track")),
                    frp,
                    acquisition_date,
                    acquisition_time,
                    payload.get("satellite"),
                    payload.get("instrument"),
                    payload.get("confidence"),
                    payload.get("daynight"),
                    payload.get("version"),
                    "PENDING",
                    None,
                )
            )

        schema_invalid_count = sum(
            1
            for row in normalized_rows
            if row[18] == "INVALID"
        )

        print(f"Schema/value VALID : {records_read - schema_invalid_count}")
        print(f"Schema/value INVALID: {schema_invalid_count}")

        # --------------------------------------------------------
        # Rebuild this source snapshot in STAGING.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                DELETE FROM staging.firms_records
                WHERE source = %s
                  AND source_record_id IN (
                      SELECT source_record_id
                      FROM raw.firms_records
                      WHERE source_file_id = %s
                        AND source = %s
                  );
                """,
                (
                    SOURCE_NAME,
                    EXPECTED_SOURCE_FILE_ID,
                    SOURCE_NAME,
                ),
            )

        conn.commit()

        # --------------------------------------------------------
        # Temporary normalized dataset.
        #
        # Geometry is created once in PostgreSQL.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                CREATE TEMP TABLE tmp_firms_normalized (
                    raw_firms_id BIGINT,
                    source_file_id BIGINT,
                    source TEXT,
                    source_record_id TEXT PRIMARY KEY,
                    latitude DOUBLE PRECISION,
                    longitude DOUBLE PRECISION,
                    bright_ti4 DOUBLE PRECISION,
                    bright_ti5 DOUBLE PRECISION,
                    scan DOUBLE PRECISION,
                    track DOUBLE PRECISION,
                    frp DOUBLE PRECISION,
                    acquisition_date DATE,
                    acquisition_time TIME,
                    satellite TEXT,
                    instrument TEXT,
                    confidence TEXT,
                    daynight TEXT,
                    version TEXT,
                    validation_status TEXT,
                    rejection_reason TEXT
                ) ON COMMIT DROP;
                """
            )

            execute_values(
                cur,
                """
                INSERT INTO tmp_firms_normalized (
                    raw_firms_id,
                    source_file_id,
                    source,
                    source_record_id,
                    latitude,
                    longitude,
                    bright_ti4,
                    bright_ti5,
                    scan,
                    track,
                    frp,
                    acquisition_date,
                    acquisition_time,
                    satellite,
                    instrument,
                    confidence,
                    daynight,
                    version,
                    validation_status,
                    rejection_reason
                )
                VALUES %s
                """,
                normalized_rows,
                page_size=1000,
            )

        # --------------------------------------------------------
        # ONE set-based spatial operation.
        #
        # Every geometrically valid FIRMS point is tested against
        # the single validated India ADM0 boundary.
        #
        # ST_Covers includes points on the boundary.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                f"""
                UPDATE tmp_firms_normalized AS f
                SET
                    validation_status =
                        CASE
                            WHEN ST_Covers(
                                b.geom,
                                ST_SetSRID(
                                    ST_MakePoint(
                                        f.longitude,
                                        f.latitude
                                    ),
                                    4326
                                )
                            )
                            THEN 'VALID'
                            ELSE 'INVALID'
                        END,
                    rejection_reason =
                        CASE
                            WHEN ST_Covers(
                                b.geom,
                                ST_SetSRID(
                                    ST_MakePoint(
                                        f.longitude,
                                        f.latitude
                                    ),
                                    4326
                                )
                            )
                            THEN NULL
                            ELSE 'OUTSIDE_INDIA_BOUNDARY'
                        END
                FROM {BOUNDARY_SCHEMA}.{BOUNDARY_TABLE} AS b
                WHERE f.validation_status = 'PENDING';
                """
            )

        # --------------------------------------------------------
        # Bulk insert into staging.
        #
        # INVALID rows are retained with the rejection reason,
        # preserving one staging record per RAW source record.
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                INSERT INTO staging.firms_records (
                    source,
                    source_record_id,
                    latitude,
                    longitude,
                    geometry,
                    bright_ti4,
                    bright_ti5,
                    scan,
                    track,
                    frp,
                    acquisition_date,
                    acquisition_time,
                    acquisition_timestamp,
                    satellite,
                    instrument,
                    confidence,
                    daynight,
                    version,
                    validation_status,
                    duplicate_flag,
                    rejection_reason,
                    pipeline_stage_id
                )
                SELECT
                    source,
                    source_record_id,
                    latitude,
                    longitude,
                    CASE
                        WHEN latitude IS NOT NULL
                         AND longitude IS NOT NULL
                         AND validation_status = 'VALID'
                        THEN ST_SetSRID(
                            ST_MakePoint(
                                longitude,
                                latitude
                            ),
                            4326
                        )::geography
                        ELSE NULL
                    END,
                    bright_ti4,
                    bright_ti5,
                    scan,
                    track,
                    frp,
                    acquisition_date,
                    acquisition_time,
                    CASE
                        WHEN acquisition_date IS NOT NULL
                         AND acquisition_time IS NOT NULL
                        THEN (
                            acquisition_date
                            + acquisition_time
                        ) AT TIME ZONE 'UTC'
                        ELSE NULL
                    END,
                    satellite,
                    instrument,
                    confidence,
                    daynight,
                    version,
                    validation_status,
                    FALSE,
                    rejection_reason,
                    %s
                FROM tmp_firms_normalized
                ON CONFLICT (source_record_id)
                DO UPDATE SET
                    latitude =
                        EXCLUDED.latitude,
                    longitude =
                        EXCLUDED.longitude,
                    geometry =
                        EXCLUDED.geometry,
                    bright_ti4 =
                        EXCLUDED.bright_ti4,
                    bright_ti5 =
                        EXCLUDED.bright_ti5,
                    scan =
                        EXCLUDED.scan,
                    track =
                        EXCLUDED.track,
                    frp =
                        EXCLUDED.frp,
                    acquisition_date =
                        EXCLUDED.acquisition_date,
                    acquisition_time =
                        EXCLUDED.acquisition_time,
                    acquisition_timestamp =
                        EXCLUDED.acquisition_timestamp,
                    satellite =
                        EXCLUDED.satellite,
                    instrument =
                        EXCLUDED.instrument,
                    confidence =
                        EXCLUDED.confidence,
                    daynight =
                        EXCLUDED.daynight,
                    version =
                        EXCLUDED.version,
                    validation_status =
                        EXCLUDED.validation_status,
                    duplicate_flag =
                        EXCLUDED.duplicate_flag,
                    rejection_reason =
                        EXCLUDED.rejection_reason,
                    pipeline_stage_id =
                        EXCLUDED.pipeline_stage_id;
                """,
                (pipeline_stage_id,),
            )

        # --------------------------------------------------------
        # Final QA
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'VALID'
                    ),
                    COUNT(*) FILTER (
                        WHERE validation_status = 'INVALID'
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NULL
                          AND validation_status = 'VALID'
                    ),
                    COUNT(*) FILTER (
                        WHERE latitude IS NULL
                           OR longitude IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE rejection_reason =
                              'OUTSIDE_INDIA_BOUNDARY'
                    )
                FROM staging.firms_records
                WHERE pipeline_stage_id = %s;
                """,
                (pipeline_stage_id,),
            )

            (
                total,
                valid_count,
                invalid_count,
                geometry_count,
                valid_without_geometry,
                null_coordinates,
                outside_india_count,
            ) = cur.fetchone()

            cur.execute(
                """
                SELECT
                    COUNT(*)
                FROM (
                    SELECT source_record_id
                    FROM staging.firms_records
                    WHERE pipeline_stage_id = %s
                    GROUP BY source_record_id
                    HAVING COUNT(*) > 1
                ) AS duplicate_groups;
                """,
                (pipeline_stage_id,),
            )

            staging_duplicate_groups = cur.fetchone()[0]

        records_rejected = invalid_count

        print()
        print("=" * 72)
        print("STEP 25 RESULT")
        print("=" * 72)
        print(f"RAW records read        : {records_read}")
        print(f"STAGING records total   : {total}")
        print(f"VALID                   : {valid_count}")
        print(f"INVALID                 : {invalid_count}")
        print(f"Outside India           : {outside_india_count}")
        print(f"Geometries populated    : {geometry_count}")
        print(f"VALID without geometry  : {valid_without_geometry}")
        print(f"NULL coordinates        : {null_coordinates}")
        print(
            f"Duplicate staging groups: "
            f"{staging_duplicate_groups}"
        )

        # --------------------------------------------------------
        # Hard QA gates
        # --------------------------------------------------------

        if total != records_read:
            raise RuntimeError(
                "STAGING total does not equal RAW record count."
            )

        if valid_without_geometry != 0:
            raise RuntimeError(
                "VALID FIRMS records exist without geometry."
            )

        if null_coordinates != 0 and invalid_count == 0:
            raise RuntimeError(
                "NULL coordinates detected without corresponding INVALID records."
            )

        if staging_duplicate_groups != 0:
            raise RuntimeError(
                "Duplicate source_record_id groups detected in STAGING."
            )

        # --------------------------------------------------------
        # Audit success
        # --------------------------------------------------------

        update_audit_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read,
            valid_count,
            records_rejected,
        )

        print()
        print("STEP 25 COMPLETED SUCCESSFULLY.")

    except Exception as exc:

        print()
        print("=" * 72)
        print("STEP 25 FAILED")
        print("=" * 72)
        print(str(exc))

        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass

            if (
                pipeline_run_id is not None
                and pipeline_stage_id is not None
            ):
                try:
                    update_audit_failure(
                        conn,
                        pipeline_run_id,
                        pipeline_stage_id,
                        str(exc),
                    )
                except Exception:
                    pass

        sys.exit(1)

    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()