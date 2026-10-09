from __future__ import annotations

import hashlib
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

import psycopg2
from psycopg2.extras import Json


# ============================================================
# 09_thermal_power_staging_to_core.py
# SIH 2026 — Thermal Power STAGING → CORE
#
# PURPOSE
#   Promote VALID CHETNA thermal-power staging records into the
#   canonical CORE model:
#
#       core.facilities
#             ↓
#       core.facility_units
#             ↓
#       core.power_unit_metrics
#
#   Also creates category, provenance, identifier, coordinate and
#   point-geometry records.
#
# IMPORTANT
#   - REVIEW / INVALID staging rows are NOT promoted.
#   - CHETNA does not provide a dedicated company/owner field in
#     this source, so company_id remains NULL rather than being
#     invented.
#   - Annual unit rows remain annual metrics; they are NOT turned
#     into separate facilities.
#   - A point geometry is derived directly from supplied
#     coordinates. No polygon is invented.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

EXPECTED_DATABASE = "industrial_thermal_intelligence"

SOURCE_NAME = "CHETNA_POWER_PLANTS"
DATASET_NAME = "CHETNA_THERMAL_POWER_UNIT_YEAR"

PIPELINE_NAME = "THERMAL_POWER_STAGING_TO_CORE"
PIPELINE_VERSION = "1.0.0"
STAGE_NAME = "THERMAL_POWER_STAGING_TO_CORE"

CATEGORY_CODE = "THERMAL_POWER"

FACILITY_SOURCE_CONFIDENCE = "MEDIUM"
COORDINATE_CONFIDENCE = "MEDIUM"

# Source-status normalization inherited from Step 08.
VALID_FACILITY_STATUSES = {
    "ACTIVE",
    "HISTORICAL",
    "UNDER_CONSTRUCTION",
}

PROMOTABLE_STAGING_STATUS = "VALID"


# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def clean_text(value):
    if value is None:
        return None

    text = str(value).strip()

    if not text:
        return None

    return text


def normalize_name(value):
    text = clean_text(value)

    if not text:
        return None

    text = text.casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    return text or None


def to_float(value):
    text = clean_text(value)

    if text is None:
        return None

    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def to_int(value):
    text = clean_text(value)

    if text is None:
        return None

    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def fiscal_start_year(value):
    text = clean_text(value)

    if not text:
        return -1

    match = re.search(r"\b(19|20)\d{2}\b", text)

    if not match:
        return -1

    return int(match.group(0))


def deterministic_facility_code(zone_name, plant_name, state):
    key = "|".join(
        [
            clean_text(zone_name) or "",
            clean_text(plant_name) or "",
            clean_text(state) or "",
        ]
    )

    digest = hashlib.sha1(
        key.casefold().encode("utf-8")
    ).hexdigest()[:12].upper()

    return f"TP-CHETNA-{digest}"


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


# ------------------------------------------------------------
# AUDIT
# ------------------------------------------------------------

def create_pipeline_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{hashlib.sha1(os.urandom(16)).hexdigest()[:8]}"
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit.pipeline_runs (
                run_id,
                pipeline_name,
                pipeline_version,
                started_at,
                status,
                metadata
            )
            VALUES (
                %s,
                %s,
                %s,
                CURRENT_TIMESTAMP,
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
                        "category_code": CATEGORY_CODE,
                        "source_granularity": "unit_year",
                        "promotion_rule": "VALID staging rows only",
                        "company_strategy": (
                            "company_id remains NULL because the "
                            "CHETNA source has no dedicated company field"
                        ),
                        "geometry_strategy": (
                            "point geometry only from supplied coordinates; "
                            "no polygon fabrication"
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


# ------------------------------------------------------------
# LOAD VALID STAGING + RAW PAYLOAD
# ------------------------------------------------------------

def load_valid_records(conn):
    print("\n[2/7] Loading VALID thermal-power staging records...")

    sql = """
        SELECT
            s.staging_industrial_id,
            s.source_record_id,
            s.site_name_raw,
            s.unit_name_raw,
            s.state_raw,
            s.site_normalized,
            s.unit_normalized,
            s.latitude_raw,
            s.longitude_raw,
            s.operational_status_raw,
            r.payload
        FROM staging.industrial_records s
        JOIN raw.official_records r
          ON r.source_name = s.source_name
         AND r.source_record_id = s.source_record_id
        WHERE s.source_name = %s
          AND s.validation_status = %s
          AND r.dataset_name = %s
        ORDER BY
            s.site_normalized,
            s.unit_normalized,
            r.raw_official_id;
    """

    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                SOURCE_NAME,
                PROMOTABLE_STAGING_STATUS,
                DATASET_NAME,
            ),
        )

        rows = cur.fetchall()

    if not rows:
        raise RuntimeError(
            "No VALID thermal-power staging rows were found."
        )

    print(f"VALID staging records found: {len(rows)}")

    return rows


# ------------------------------------------------------------
# CATEGORY
# ------------------------------------------------------------

def get_category_id(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT category_id
            FROM core.facility_categories
            WHERE category_code = %s;
            """,
            (CATEGORY_CODE,),
        )

        row = cur.fetchone()

    if not row:
        raise RuntimeError(
            f"Category {CATEGORY_CODE!r} does not exist in "
            "core.facility_categories."
        )

    return row[0]


# ------------------------------------------------------------
# GROUP SOURCE ROWS
# ------------------------------------------------------------

def group_records(rows):
    grouped = defaultdict(list)

    for row in rows:
        (
            staging_id,
            source_record_id,
            site_name,
            unit_name,
            state,
            site_normalized,
            unit_normalized,
            latitude,
            longitude,
            operational_status,
            payload,
        ) = row

        key = (
            site_normalized,
            normalize_name(state),
        )

        grouped[key].append(
            {
                "staging_id": staging_id,
                "source_record_id": source_record_id,
                "site_name": clean_text(site_name),
                "unit_name": clean_text(unit_name),
                "state": clean_text(state),
                "site_normalized": site_normalized,
                "unit_normalized": unit_normalized,
                "latitude": to_float(latitude),
                "longitude": to_float(longitude),
                "operational_status": clean_text(
                    operational_status
                ) or "UNKNOWN",
                "payload": payload if isinstance(payload, dict) else {},
            }
        )

    return grouped


# ------------------------------------------------------------
# FACILITY STATUS
# ------------------------------------------------------------

def choose_facility_status(records):
    statuses = {
        clean_text(r["operational_status"]) or "UNKNOWN"
        for r in records
    }

    if "ACTIVE" in statuses:
        return "ACTIVE"

    if "UNDER_CONSTRUCTION" in statuses:
        return "UNDER_CONSTRUCTION"

    if statuses and statuses.issubset({"HISTORICAL"}):
        return "HISTORICAL"

    if "REQUIRES_VERIFICATION" in statuses:
        return "REQUIRES_VERIFICATION"

    return "UNKNOWN"


def latest_records_by_unit(records):
    latest = {}

    for record in records:
        key = record["unit_normalized"]

        if not key:
            continue

        payload = record["payload"]
        year = fiscal_start_year(payload.get("fiscal_year"))

        previous = latest.get(key)

        if previous is None:
            latest[key] = (year, record)
            continue

        if year >= previous[0]:
            latest[key] = (year, record)

    return [
        item[1]
        for item in latest.values()
    ]


# ------------------------------------------------------------
# FACILITY UPSERT / FIND
# ------------------------------------------------------------

def find_or_create_facility(conn, facility_code, facility_name,
                            normalized_name, state):
    """
    Reuse an existing THERMAL_POWER facility only when the
    normalized name + state match a facility already classified
    as THERMAL_POWER.

    Otherwise create a new canonical facility.
    """

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT f.facility_id
            FROM core.facilities f
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = f.facility_id
            JOIN core.facility_categories fc
              ON fc.category_id = fcm.category_id
            WHERE f.normalized_name = %s
              AND f.state = %s
              AND fc.category_code = %s
            ORDER BY f.facility_id
            LIMIT 1;
            """,
            (
                normalized_name,
                state,
                CATEGORY_CODE,
            ),
        )

        existing = cur.fetchone()

        if existing:
            facility_id = existing[0]

            cur.execute(
                """
                UPDATE core.facilities
                SET
                    facility_name = %s,
                    facility_code = COALESCE(facility_code, %s),
                    source_confidence = COALESCE(
                        source_confidence,
                        %s
                    ),
                    updated_at = CURRENT_TIMESTAMP
                WHERE facility_id = %s;
                """,
                (
                    facility_name,
                    facility_code,
                    FACILITY_SOURCE_CONFIDENCE,
                    facility_id,
                ),
            )

            return facility_id, False

        cur.execute(
            """
            INSERT INTO core.facilities (
                facility_code,
                company_id,
                facility_name,
                normalized_name,
                facility_level,
                state,
                operational_status,
                source_confidence
            )
            VALUES (
                %s,
                NULL,
                %s,
                %s,
                'PLANT',
                %s,
                'UNKNOWN',
                %s
            )
            RETURNING facility_id;
            """,
            (
                facility_code,
                facility_name,
                normalized_name,
                state,
                FACILITY_SOURCE_CONFIDENCE,
            ),
        )

        return cur.fetchone()[0], True


# ------------------------------------------------------------
# FACILITY DETAILS
# ------------------------------------------------------------

def upsert_power_plant_details(conn, facility_id, latest_records):
    primary_fuel_counts = Counter()
    secondary_fuel_counts = Counter()
    technology_counts = Counter()

    installed_capacity_total = 0.0
    monitored_capacity_total = 0.0
    has_installed = False
    has_monitored = False

    commissioning_years = []
    retirement_years = []

    latest_statuses = []

    for record in latest_records:
        payload = record["payload"]

        fuel1 = clean_text(payload.get("fuel1"))
        fuel2 = clean_text(payload.get("fuel2"))
        technology = clean_text(payload.get("technology"))

        if fuel1:
            primary_fuel_counts[fuel1] += 1

        if fuel2:
            secondary_fuel_counts[fuel2] += 1

        if technology:
            technology_counts[technology] += 1

        installed = to_float(
            payload.get("installed_capacity_mw")
        )

        monitored = to_float(
            payload.get("monitored_capacity_mw")
        )

        if installed is not None and installed >= 0:
            installed_capacity_total += installed
            has_installed = True

        if monitored is not None and monitored >= 0:
            monitored_capacity_total += monitored
            has_monitored = True

        start_year = to_int(payload.get("start_year"))

        if start_year is not None:
            commissioning_years.append(start_year)

        retired_year = to_int(payload.get("retired_year"))

        if retired_year is not None:
            retirement_years.append(retired_year)

        latest_statuses.append(
            clean_text(record["operational_status"]) or "UNKNOWN"
        )

    primary_fuel = (
        primary_fuel_counts.most_common(1)[0][0]
        if primary_fuel_counts
        else None
    )

    secondary_fuel = (
        secondary_fuel_counts.most_common(1)[0][0]
        if secondary_fuel_counts
        else None
    )

    technology = (
        technology_counts.most_common(1)[0][0]
        if technology_counts
        else None
    )

    commissioning_year = (
        min(commissioning_years)
        if commissioning_years
        else None
    )

    # Only declare a plant-level retirement year when all
    # latest unit statuses are historical.
    if latest_statuses and all(
        status == "HISTORICAL"
        for status in latest_statuses
    ):
        retirement_year = (
            max(retirement_years)
            if retirement_years
            else None
        )
    else:
        retirement_year = None

    installed_value = (
        installed_capacity_total
        if has_installed
        else None
    )

    monitored_value = (
        monitored_capacity_total
        if has_monitored
        else None
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.power_plant_details (
                facility_id,
                primary_fuel,
                secondary_fuel,
                technology,
                installed_capacity_mw,
                monitored_capacity_mw,
                commissioning_year,
                retirement_year,
                source_dataset
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            ON CONFLICT (facility_id)
            DO UPDATE SET
                primary_fuel = EXCLUDED.primary_fuel,
                secondary_fuel = EXCLUDED.secondary_fuel,
                technology = EXCLUDED.technology,
                installed_capacity_mw = EXCLUDED.installed_capacity_mw,
                monitored_capacity_mw = EXCLUDED.monitored_capacity_mw,
                commissioning_year = EXCLUDED.commissioning_year,
                retirement_year = EXCLUDED.retirement_year,
                source_dataset = EXCLUDED.source_dataset;
            """,
            (
                facility_id,
                primary_fuel,
                secondary_fuel,
                technology,
                installed_value,
                monitored_value,
                commissioning_year,
                retirement_year,
                DATASET_NAME,
            ),
        )


# ------------------------------------------------------------
# FACILITY CATEGORY
# ------------------------------------------------------------

def ensure_category_map(conn, facility_id, category_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.facility_category_map (
                facility_id,
                category_id,
                is_primary,
                source_name
            )
            VALUES (%s, %s, TRUE, %s)
            ON CONFLICT (facility_id, category_id)
            DO UPDATE SET
                is_primary = TRUE,
                source_name = EXCLUDED.source_name;
            """,
            (
                facility_id,
                category_id,
                SOURCE_NAME,
            ),
        )


# ------------------------------------------------------------
# FACILITY IDENTIFIER
# ------------------------------------------------------------

def ensure_facility_identifier(
    conn,
    facility_id,
    zone_name,
    plant_name,
):
    identifier_value = "|".join(
        [
            clean_text(zone_name) or "",
            clean_text(plant_name) or "",
        ]
    )

    if not identifier_value:
        return

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.facility_identifiers (
                facility_id,
                identifier_type,
                identifier_value,
                source_name,
                is_primary
            )
            VALUES (
                %s,
                'CHETNA_PLANT',
                %s,
                %s,
                TRUE
            )
            ON CONFLICT (
                identifier_type,
                identifier_value,
                source_name
            )
            DO UPDATE SET
                facility_id = EXCLUDED.facility_id,
                is_primary = TRUE;
            """,
            (
                facility_id,
                identifier_value,
                SOURCE_NAME,
            ),
        )


# ------------------------------------------------------------
# SOURCE PROVENANCE
# ------------------------------------------------------------

def ensure_facility_source(
    conn,
    facility_id,
    source_record_id,
    raw_name,
    state,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT facility_source_id
            FROM core.facility_sources
            WHERE facility_id = %s
              AND source_name = %s
              AND source_record_id = %s
            LIMIT 1;
            """,
            (
                facility_id,
                SOURCE_NAME,
                source_record_id,
            ),
        )

        if cur.fetchone():
            return False

        cur.execute(
            """
            INSERT INTO core.facility_sources (
                facility_id,
                source_name,
                dataset_name,
                source_record_id,
                source_document,
                raw_name,
                raw_address,
                is_primary_source,
                verification_status
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                FALSE,
                'UNVERIFIED'
            );
            """,
            (
                facility_id,
                SOURCE_NAME,
                DATASET_NAME,
                source_record_id,
                "CHETNA_Power_Plants_inventory.csv",
                raw_name,
                state,
            ),
        )

    return True


# ------------------------------------------------------------
# COORDINATES + POINT GEOMETRY
# ------------------------------------------------------------

def ensure_current_coordinate(
    conn,
    facility_id,
    latitude,
    longitude,
    source_record_id,
):
    if (
        latitude is None
        or longitude is None
        or not (-90 <= latitude <= 90)
        or not (-180 <= longitude <= 180)
    ):
        return False, False

    coordinate_created = False
    geometry_created = False

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                coordinate_id,
                latitude,
                longitude
            FROM core.facility_coordinates
            WHERE facility_id = %s
              AND is_current = TRUE
            LIMIT 1;
            """,
            (facility_id,),
        )

        existing = cur.fetchone()

        if existing:
            coordinate_id, old_lat, old_lon = existing

            if (
                old_lat is not None
                and old_lon is not None
                and abs(float(old_lat) - latitude) < 1e-9
                and abs(float(old_lon) - longitude) < 1e-9
            ):
                cur.execute(
                    """
                    UPDATE core.facility_coordinates
                    SET
                        coordinate_source = %s,
                        coordinate_method = 'SOURCE_CSV',
                        confidence = %s,
                        verification_status = 'UNVERIFIED',
                        source_record_id = COALESCE(
                            source_record_id,
                            %s
                        )
                    WHERE coordinate_id = %s;
                    """,
                    (
                        SOURCE_NAME,
                        COORDINATE_CONFIDENCE,
                        source_record_id,
                        coordinate_id,
                    ),
                )

            else:
                cur.execute(
                    """
                    UPDATE core.facility_coordinates
                    SET is_current = FALSE
                    WHERE coordinate_id = %s;
                    """,
                    (coordinate_id,),
                )

        if not existing or (
            existing
            and (
                existing[1] is None
                or existing[2] is None
                or abs(float(existing[1]) - latitude) >= 1e-9
                or abs(float(existing[2]) - longitude) >= 1e-9
            )
        ):
            cur.execute(
                """
                INSERT INTO core.facility_coordinates (
                    facility_id,
                    latitude,
                    longitude,
                    coordinate_source,
                    coordinate_method,
                    confidence,
                    verification_status,
                    is_current,
                    notes
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    'SOURCE_CSV',
                    %s,
                    'UNVERIFIED',
                    TRUE,
                    %s
                );
                """,
                (
                    facility_id,
                    latitude,
                    longitude,
                    SOURCE_NAME,
                    COORDINATE_CONFIDENCE,
                    f"Source record: {source_record_id}",
                ),
            )

            coordinate_created = True

    return coordinate_created, geometry_created


# ------------------------------------------------------------
# UNIT UPSERT
# ------------------------------------------------------------

def ensure_unit(
    conn,
    facility_id,
    record,
):
    payload = record["payload"]

    unit_name = record["unit_name"] or "UNKNOWN UNIT"
    normalized_unit = (
        record["unit_normalized"]
        or normalize_name(unit_name)
        or "unknown unit"
    )

    # Use the normalized CHETNA source type as broad unit class.
    unit_type = clean_text(
        payload.get("_source_type_normalized")
    )

    operational_status = (
        record["operational_status"]
        or "UNKNOWN"
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT unit_id
            FROM core.facility_units
            WHERE facility_id = %s
              AND normalized_name = %s
            LIMIT 1;
            """,
            (
                facility_id,
                normalized_unit,
            ),
        )

        existing = cur.fetchone()

        if existing:
            unit_id = existing[0]

            cur.execute(
                """
                UPDATE core.facility_units
                SET
                    unit_name = %s,
                    unit_type = COALESCE(%s, unit_type),
                    operational_status = %s,
                    source_name = %s,
                    source_record_id = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE unit_id = %s;
                """,
                (
                    unit_name,
                    unit_type,
                    operational_status,
                    SOURCE_NAME,
                    record["source_record_id"],
                    unit_id,
                ),
            )

            return unit_id, False

        cur.execute(
            """
            INSERT INTO core.facility_units (
                facility_id,
                unit_code,
                unit_name,
                normalized_name,
                unit_type,
                operational_status,
                source_name,
                source_record_id
            )
            VALUES (
                %s,
                NULL,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            RETURNING unit_id;
            """,
            (
                facility_id,
                unit_name,
                normalized_unit,
                unit_type,
                operational_status,
                SOURCE_NAME,
                record["source_record_id"],
            ),
        )

        return cur.fetchone()[0], True


# ------------------------------------------------------------
# POWER METRICS
# ------------------------------------------------------------

def ensure_power_metric(conn, unit_id, record):
    payload = record["payload"]

    fiscal_year = clean_text(
        payload.get("fiscal_year")
    )

    if not fiscal_year:
        return False

    values = {
        "net_generation_mu": to_float(
            payload.get("net_generation_mu")
        ),

        # The schema has one generic fuel-consumption field.
        # Store CHETNA's national-coal/fuel-1 measure here and
        # keep imported coal in the dedicated imported field.
        "fuel_consumption": to_float(
            payload.get(
                "fuel_1_consumption_if_coal_only_national_coal"
            )
        ),

        "imported_coal_consumption": to_float(
            payload.get(
                "fuel_1_consumption_only_for_imported_coal"
            )
        ),

        "gcv": to_float(
            payload.get(
                "gcvkcal_kg_fuel_1_if_coal_only_national_coal"
            )
        ),

        "co2_tons": to_float(
            payload.get("total_co2ton")
        ),

        "emission_factor": to_float(
            payload.get("emission_factor_ton_mwh")
        ),

        "auxiliary_consumption_pct": to_float(
            payload.get("auxilary_cons_pct_cal")
        ),

        # CHETNA contains a boolean telling whether the emission
        # factor is predicted, but not a separate numeric predicted
        # emission-factor value. Keep numeric predicted EF NULL.
        "emission_factor_predicted": None,

        "daily_aggregate_gwh": to_float(
            payload.get("daily_agg_gross_GWh")
        ),

        "prediction_lower": to_float(
            payload.get(
                "lower_95_prediction_emission_factor_ton_mwh"
            )
        ),

        "prediction_upper": to_float(
            payload.get(
                "upper_95_prediction_emission_factor_ton_mwh"
            )
        ),

        "knn_q05": to_float(
            payload.get(
                "emission_factor_ton_mwh_knn_q05"
            )
        ),

        "knn_q25": to_float(
            payload.get(
                "emission_factor_ton_mwh_knn_q25"
            )
        ),

        "knn_q75": to_float(
            payload.get(
                "emission_factor_ton_mwh_knn_q75"
            )
        ),

        "knn_q95": to_float(
            payload.get(
                "emission_factor_ton_mwh_knn_q95"
            )
        ),

        "knn_mean": to_float(
            payload.get(
                "emission_factor_ton_mwh_knn_mean"
            )
        ),
    }

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO core.power_unit_metrics (
                unit_id,
                fiscal_year,
                net_generation_mu,
                fuel_consumption,
                imported_coal_consumption,
                gcv,
                co2_tons,
                emission_factor,
                auxiliary_consumption_pct,
                emission_factor_predicted,
                daily_aggregate_gwh,
                prediction_lower,
                prediction_upper,
                knn_q05,
                knn_q25,
                knn_q75,
                knn_q95,
                knn_mean,
                source_name,
                source_record_id
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            ON CONFLICT (
                unit_id,
                fiscal_year,
                source_name,
                source_record_id
            )
            DO UPDATE SET
                net_generation_mu = EXCLUDED.net_generation_mu,
                fuel_consumption = EXCLUDED.fuel_consumption,
                imported_coal_consumption = EXCLUDED.imported_coal_consumption,
                gcv = EXCLUDED.gcv,
                co2_tons = EXCLUDED.co2_tons,
                emission_factor = EXCLUDED.emission_factor,
                auxiliary_consumption_pct = EXCLUDED.auxiliary_consumption_pct,
                emission_factor_predicted = EXCLUDED.emission_factor_predicted,
                daily_aggregate_gwh = EXCLUDED.daily_aggregate_gwh,
                prediction_lower = EXCLUDED.prediction_lower,
                prediction_upper = EXCLUDED.prediction_upper,
                knn_q05 = EXCLUDED.knn_q05,
                knn_q25 = EXCLUDED.knn_q25,
                knn_q75 = EXCLUDED.knn_q75,
                knn_q95 = EXCLUDED.knn_q95,
                knn_mean = EXCLUDED.knn_mean;
            """,
            (
                unit_id,
                fiscal_year,
                values["net_generation_mu"],
                values["fuel_consumption"],
                values["imported_coal_consumption"],
                values["gcv"],
                values["co2_tons"],
                values["emission_factor"],
                values["auxiliary_consumption_pct"],
                values["emission_factor_predicted"],
                values["daily_aggregate_gwh"],
                values["prediction_lower"],
                values["prediction_upper"],
                values["knn_q05"],
                values["knn_q25"],
                values["knn_q75"],
                values["knn_q95"],
                values["knn_mean"],
                SOURCE_NAME,
                record["source_record_id"],
            ),
        )

    return True


# ------------------------------------------------------------
# FACILITY LOCATION
# ------------------------------------------------------------

def set_facility_status(conn, facility_id, records):
    facility_status = choose_facility_status(records)

    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE core.facilities
            SET
                operational_status = %s,
                source_confidence = COALESCE(
                    source_confidence,
                    %s
                ),
                updated_at = CURRENT_TIMESTAMP
            WHERE facility_id = %s;
            """,
            (
                facility_status,
                FACILITY_SOURCE_CONFIDENCE,
                facility_id,
            ),
        )


# ------------------------------------------------------------
# AUDIT COMPLETION
# ------------------------------------------------------------

def mark_success(
    conn,
    run_pk,
    stage_pk,
    records_in,
    facilities_created,
    facilities_reused,
    units_created,
    metrics_written,
    coordinates_created,
    source_links_created,
    invalid_promotions,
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
                records_in,
                metrics_written,
                invalid_promotions,
                (
                    f"facilities_created={facilities_created}; "
                    f"facilities_reused={facilities_reused}; "
                    f"units_created={units_created}; "
                    f"metrics_written={metrics_written}; "
                    f"coordinates_created={coordinates_created}; "
                    f"source_links_created={source_links_created}"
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
                records_in,
                metrics_written,
                invalid_promotions,
                run_pk,
            ),
        )

    conn.commit()


def mark_failure(conn, run_pk, stage_pk, message):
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
                (str(message)[:4000], stage_pk),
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


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------

def main():
    print("=" * 72)
    print("SIH 2026 — THERMAL POWER STAGING → CORE")
    print("=" * 72)

    conn = connect_db()

    run_pk = None
    stage_pk = None

    try:
        print("\n[2/7] Creating ETL audit records...")

        run_pk, stage_pk, run_id = create_pipeline_run(conn)

        print(f"Pipeline Run ID   : {run_pk}")
        print(f"Pipeline Stage ID : {stage_pk}")
        print(f"Run ID            : {run_id}")

        valid_rows = load_valid_records(conn)

        print("\n[3/7] Preparing facility + unit groups...")

        category_id = get_category_id(conn)
        grouped = group_records(valid_rows)

        print(
            f"VALID source rows       : {len(valid_rows)}"
        )
        print(
            f"Canonical facility groups: {len(grouped)}"
        )

        facilities_created = 0
        facilities_reused = 0
        units_created = 0
        metrics_written = 0
        coordinates_created = 0
        source_links_created = 0

        print("\n[4/7] Promoting VALID records into CORE...")

        for (site_normalized, state_normalized), records in grouped.items():
            if not site_normalized:
                continue

            # Use the most common source display name.
            site_names = Counter(
                r["site_name"]
                for r in records
                if r["site_name"]
            )

            facility_name = (
                site_names.most_common(1)[0][0]
                if site_names
                else site_normalized
            )

            state_names = Counter(
                r["state"]
                for r in records
                if r["state"]
            )

            state = (
                state_names.most_common(1)[0][0]
                if state_names
                else None
            )

            zone_names = Counter(
                clean_text(
                    r["payload"].get("zone_name")
                )
                for r in records
                if clean_text(
                    r["payload"].get("zone_name")
                )
            )

            zone_name = (
                zone_names.most_common(1)[0][0]
                if zone_names
                else None
            )

            facility_code = deterministic_facility_code(
                zone_name,
                facility_name,
                state,
            )

            facility_id, created = find_or_create_facility(
                conn,
                facility_code,
                facility_name,
                site_normalized,
                state,
            )

            if created:
                facilities_created += 1
            else:
                facilities_reused += 1

            ensure_category_map(
                conn,
                facility_id,
                category_id,
            )

            ensure_facility_identifier(
                conn,
                facility_id,
                zone_name,
                facility_name,
            )

            # Link every valid annual unit/year source record to the
            # canonical facility for complete source lineage.
            for record in records:
                if ensure_facility_source(
                    conn,
                    facility_id,
                    record["source_record_id"],
                    record["site_name"],
                    record["state"],
                ):
                    source_links_created += 1

            # Facility status is derived from all valid promoted rows.
            set_facility_status(
                conn,
                facility_id,
                records,
            )

            latest = latest_records_by_unit(records)

            upsert_power_plant_details(
                conn,
                facility_id,
                latest,
            )

            # Coordinate: use the latest source coordinate by unit,
            # then choose the first deterministic coordinate.
            coordinate_candidates = sorted(
                [
                    r
                    for r in latest
                    if r["latitude"] is not None
                    and r["longitude"] is not None
                ],
                key=lambda r: (
                    fiscal_start_year(
                        r["payload"].get("fiscal_year")
                    ),
                    r["unit_normalized"] or "",
                    r["source_record_id"] or "",
                ),
                reverse=True,
            )

            if coordinate_candidates:
                chosen = coordinate_candidates[0]

                coord_created, _ = ensure_current_coordinate(
                    conn,
                    facility_id,
                    chosen["latitude"],
                    chosen["longitude"],
                    chosen["source_record_id"],
                )

                if coord_created:
                    coordinates_created += 1

            # Units are distinct from yearly metrics.
            unit_cache = {}

            for record in records:
                unit_key = record["unit_normalized"]

                if unit_key not in unit_cache:
                    unit_id, created_unit = ensure_unit(
                        conn,
                        facility_id,
                        record,
                    )

                    unit_cache[unit_key] = unit_id

                    if created_unit:
                        units_created += 1

                unit_id = unit_cache[unit_key]

                if ensure_power_metric(
                    conn,
                    unit_id,
                    record,
                ):
                    metrics_written += 1

        print("\n[5/7] Committing CORE changes...")

        conn.commit()

        print("\n[6/7] Writing audit completion...")

        mark_success(
            conn,
            run_pk,
            stage_pk,
            len(valid_rows),
            facilities_created,
            facilities_reused,
            units_created,
            metrics_written,
            coordinates_created,
            source_links_created,
            0,
        )

        print("\n[7/7] STAGING → CORE completed successfully.")

        print("\nTHERMAL POWER CORE SUMMARY")
        print("-" * 50)
        print(f"VALID staging rows       : {len(valid_rows)}")
        print(
            f"Facilities created       : "
            f"{facilities_created}"
        )
        print(
            f"Facilities reused        : "
            f"{facilities_reused}"
        )
        print(
            f"Units created            : "
            f"{units_created}"
        )
        print(
            f"Power metrics written    : "
            f"{metrics_written}"
        )
        print(
            f"Coordinates created      : "
            f"{coordinates_created}"
        )
        print(
            f"Source links created     : "
            f"{source_links_created}"
        )
        print(
            "Company records created  : 0 "
            "(CHETNA source has no dedicated company field)"
        )
        print(f"Pipeline run             : {run_pk}")
        print(f"Pipeline stage           : {stage_pk}")

        print("\n" + "=" * 72)
        print("THERMAL POWER STAGING → CORE SUCCESS")
        print("=" * 72)

    except Exception as exc:
        print("\nTHERMAL POWER STAGING → CORE FAILED")
        print(exc)

        try:
            mark_failure(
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
