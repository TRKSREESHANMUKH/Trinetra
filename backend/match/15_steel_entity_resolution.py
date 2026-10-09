from __future__ import annotations

import math
import os
import re
import sys
from difflib import SequenceMatcher
from datetime import datetime

import psycopg2


# ============================================================
# STEP 15 — STEEL ENTITY RESOLUTION
#
# PURPOSE
#   Resolve supplementary Steel source records against the
#   primary GEM Steel facility records.
#
# SOURCE A:
#   STEEL_PLANTS_SUPPLEMENTARY
#   30 India records
#
# SOURCE B:
#   GEM_GLOBAL_IRON_STEEL_TRACKER
#   77 India primary records
#
# MATCH SIGNALS:
#   1. Name similarity
#   2. Spatial proximity
#   3. Address/region similarity where usable
#
# IMPORTANT:
#   - This stage writes ONLY staging.entity_matches
#   - It does NOT modify RAW, STAGING, or CORE
#   - It does NOT create facilities
#   - It does NOT invent names
#   - It does NOT automatically merge source records
#   - It operates only on Steel source names
#
# DECISION LOGIC
#   AUTO_ACCEPT:
#       strong name + strong spatial agreement
#
#   REVIEW:
#       plausible candidate but insufficient confidence
#
#   REJECT:
#       no credible cross-source match
#
#   Every supplementary record gets its best GEM candidate
#   recorded, including REJECT decisions. This gives us an
#   auditable reason for why a source record was not merged.
# ============================================================


# ============================================================
# DATABASE
# ============================================================

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "STEEL_ENTITY_RESOLUTION"
PIPELINE_VERSION = "1.0.0"


SUPPLEMENTARY_SOURCE = "STEEL_PLANTS_SUPPLEMENTARY"
PRIMARY_SOURCE = "GEM_GLOBAL_IRON_STEEL_TRACKER"


# Candidate / decision thresholds.
#
# Distances are deliberately conservative because a steel
# facility can be represented differently by different sources.
AUTO_ACCEPT_MAX_DISTANCE_M = 5000.0
REVIEW_MAX_DISTANCE_M = 50000.0

AUTO_ACCEPT_NAME_SCORE = 0.90
REVIEW_NAME_SCORE = 0.60

AUTO_ACCEPT_OVERALL_SCORE = 0.85
REVIEW_OVERALL_SCORE = 0.55


# ============================================================
# DATABASE CONNECTION
# ============================================================

def connect_database():
    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual_db = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual_db}\n"
            "Expected database: industrial_thermal_intelligence"
        )

    return conn


# ============================================================
# AUDIT
# ============================================================

def create_pipeline_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}"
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
                'STEEL_ENTITY_RESOLUTION',
                1,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return pipeline_run_id, pipeline_stage_id, run_id


# ============================================================
# NORMALIZATION
# ============================================================

def normalize_text(value):
    if value is None:
        return ""

    value = str(value).strip().casefold()

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        value,
    )

    value = re.sub(
        r"\s+",
        " ",
        value,
    ).strip()

    return value


def token_set(value):
    normalized = normalize_text(value)

    if not normalized:
        return set()

    return set(normalized.split())


def name_similarity(name_a, name_b):
    """
    Calculate a conservative name similarity.

    Combines:
      - full-string SequenceMatcher
      - token Jaccard similarity
    """

    a = normalize_text(name_a)
    b = normalize_text(name_b)

    if not a or not b:
        return 0.0

    sequence_score = SequenceMatcher(
        None,
        a,
        b,
    ).ratio()

    tokens_a = token_set(a)
    tokens_b = token_set(b)

    if tokens_a and tokens_b:
        token_score = (
            len(tokens_a & tokens_b)
            / len(tokens_a | tokens_b)
        )
    else:
        token_score = 0.0

    return (
        0.65 * sequence_score
        + 0.35 * token_score
    )


# ============================================================
# GEO
# ============================================================

def haversine_meters(
    latitude_1,
    longitude_1,
    latitude_2,
    longitude_2,
):
    """
    Haversine distance between two WGS84 coordinate points.
    """

    if None in (
        latitude_1,
        longitude_1,
        latitude_2,
        longitude_2,
    ):
        return None

    radius_m = 6371008.8

    phi1 = math.radians(latitude_1)
    phi2 = math.radians(latitude_2)

    delta_phi = math.radians(
        latitude_2 - latitude_1
    )

    delta_lambda = math.radians(
        longitude_2 - longitude_1
    )

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1)
        * math.cos(phi2)
        * math.sin(delta_lambda / 2) ** 2
    )

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a),
    )

    return radius_m * c


def spatial_score(distance_m):
    """
    Convert distance to a 0..1 score.

    0 m      -> 1.0
    5 km     -> 0.90
    10 km    -> 0.80
    25 km    -> 0.50
    50 km+   -> 0.00

    This is a matching score, not a claim about true
    facility boundary accuracy.
    """

    if distance_m is None:
        return 0.0

    if distance_m <= 0:
        return 1.0

    if distance_m <= 5000:
        return 1.0 - (
            0.10 * distance_m / 5000.0
        )

    if distance_m <= 10000:
        return 0.90 - (
            0.10 * (distance_m - 5000.0) / 5000.0
        )

    if distance_m <= 25000:
        return 0.80 - (
            0.30 * (distance_m - 10000.0) / 15000.0
        )

    if distance_m <= 50000:
        return 0.50 - (
            0.50 * (distance_m - 25000.0) / 25000.0
        )

    return 0.0


# ============================================================
# ADDRESS / REGION SCORE
# ============================================================

def address_score(
    supplementary_region,
    gem_address_fields,
):
    """
    Supplementary Steel source only exposes 'region'.
    GEM currently has no dedicated state/address fields in
    staging, so we do NOT manufacture an address match.

    Return:
      0.0 when no comparable address evidence exists.
    """

    region = normalize_text(
        supplementary_region
    )

    if not region:
        return 0.0

    comparable_values = [
        normalize_text(value)
        for value in gem_address_fields
        if normalize_text(value)
    ]

    if not comparable_values:
        return 0.0

    for value in comparable_values:
        if region == value:
            return 1.0

        if region in value or value in region:
            return 0.75

    return 0.0


# ============================================================
# RAW/STAGING READ
# ============================================================

def fetch_supplementary_records(conn):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_record_id,
                site_name_raw,
                latitude_raw,
                longitude_raw,
                factory_address_raw,
                category_raw,
                operational_status_raw
            FROM staging.industrial_records
            WHERE source_name = %s
            ORDER BY staging_industrial_id;
            """,
            (SUPPLEMENTARY_SOURCE,),
        )

        return cur.fetchall()


def fetch_primary_records(conn):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                source_record_id,
                site_name_raw,
                latitude_raw,
                longitude_raw,
                corporate_address_raw,
                factory_address_raw,
                state_raw,
                district_raw,
                city_raw,
                locality_raw,
                category_raw,
                operational_status_raw
            FROM staging.industrial_records
            WHERE source_name = %s
            ORDER BY staging_industrial_id;
            """,
            (PRIMARY_SOURCE,),
        )

        return cur.fetchall()


def count_existing_matches(conn):
    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.entity_matches
            WHERE
                (
                    source_a = %s
                    AND source_b = %s
                )
                OR
                (
                    source_a = %s
                    AND source_b = %s
                );
            """,
            (
                SUPPLEMENTARY_SOURCE,
                PRIMARY_SOURCE,
                PRIMARY_SOURCE,
                SUPPLEMENTARY_SOURCE,
            ),
        )

        return int(cur.fetchone()[0])


# ============================================================
# MATCH DECISION
# ============================================================

def calculate_overall_score(
    name_score,
    address_score_value,
    spatial_score_value,
):
    """
    Since the supplementary source has no company/address
    fields comparable with GEM, spatial + name are the main
    evidence signals.

    We do not pretend address_score is informative when it is 0
    because the source lacks comparable address fields.

    Weighted score:
      name     60%
      spatial  40%
    """

    return (
        0.60 * name_score
        + 0.40 * spatial_score_value
    )


def decide_match(
    name_score,
    distance_m,
    overall_score,
):
    if (
        distance_m is not None
        and distance_m <= AUTO_ACCEPT_MAX_DISTANCE_M
        and name_score >= AUTO_ACCEPT_NAME_SCORE
        and overall_score >= AUTO_ACCEPT_OVERALL_SCORE
    ):
        return (
            "AUTO_ACCEPT",
            "CONFIRMED",
            (
                "Strong name and spatial agreement; "
                "automatic match."
            ),
        )

    if (
        distance_m is not None
        and distance_m <= REVIEW_MAX_DISTANCE_M
        and (
            name_score >= REVIEW_NAME_SCORE
            or overall_score >= REVIEW_OVERALL_SCORE
        )
    ):
        return (
            "REVIEW",
            "PENDING",
            (
                "Plausible cross-source candidate; "
                "manual entity review recommended."
            ),
        )

    return (
        "REJECT",
        "REJECTED",
        (
            "No sufficiently strong cross-source "
            "identity evidence."
        ),
    )


# ============================================================
# INSERT
# ============================================================

def insert_matches(
    conn,
    matches,
):
    if not matches:
        return 0

    sql = """
        INSERT INTO staging.entity_matches (
            source_a,
            source_a_record_id,
            source_b,
            source_b_record_id,
            match_type,
            name_score,
            address_score,
            spatial_score,
            overall_score,
            decision,
            review_status,
            reviewer_note,
            pipeline_stage_id
        )
        VALUES (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s
        );
    """

    with conn.cursor() as cur:
        cur.executemany(
            sql,
            matches,
        )

    conn.commit()

    return len(matches)


# ============================================================
# AUDIT FINISH
# ============================================================

def finish_success(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    records_read,
    records_written,
    records_rejected,
    message=None,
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
                completed_at = CURRENT_TIMESTAMP,
                records_read = %s,
                records_written = %s,
                records_rejected = %s,
                error_message = %s
            WHERE pipeline_run_id = %s;
            """,
            (
                records_read,
                records_written,
                records_rejected,
                message,
                pipeline_run_id,
            ),
        )

    conn.commit()


def finish_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    message,
):
    try:

        conn.rollback()

        with conn.cursor() as cur:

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

            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP,
                    error_message = %s
                WHERE pipeline_run_id = %s;
                """,
                (
                    message[:4000],
                    pipeline_run_id,
                ),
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
        print("STEP 15 — STEEL ENTITY RESOLUTION")
        print("=" * 72)

        # ----------------------------------------------------
        # 1. CONNECT
        # ----------------------------------------------------

        print(
            "\n[1/7] Connecting to PostgreSQL..."
        )

        conn = connect_database()

        print(
            "Connected database: "
            f"{conn.info.dbname}"
        )

        existing_matches = (
            count_existing_matches(conn)
        )

        if existing_matches > 0:

            raise RuntimeError(
                "Steel entity matches already exist: "
                f"{existing_matches}. "
                "Stopping to prevent duplicate matching."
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
        # 2. READ STAGING SOURCES
        # ----------------------------------------------------

        print(
            "\n[2/7] Reading Steel staging records..."
        )

        supplementary_records = (
            fetch_supplementary_records(
                conn
            )
        )

        primary_records = (
            fetch_primary_records(
                conn
            )
        )

        print(
            "Supplementary records: "
            f"{len(supplementary_records)}"
        )

        print(
            "GEM primary records  : "
            f"{len(primary_records)}"
        )

        if len(supplementary_records) != 30:

            raise RuntimeError(
                "Expected 30 supplementary India records, "
                f"found {len(supplementary_records)}."
            )

        if len(primary_records) != 77:

            raise RuntimeError(
                "Expected 77 GEM primary records, "
                f"found {len(primary_records)}."
            )

        # ----------------------------------------------------
        # 3. PREPARE
        # ----------------------------------------------------

        print(
            "\n[3/7] Preparing candidate matching..."
        )

        prepared_primary = []

        for (
            source_record_id,
            site_name,
            latitude,
            longitude,
            corporate_address,
            factory_address,
            state,
            district,
            city,
            locality,
            category,
            status,
        ) in primary_records:

            prepared_primary.append(
                {
                    "source_record_id": source_record_id,
                    "site_name": site_name,
                    "latitude": latitude,
                    "longitude": longitude,
                    "address_fields": [
                        corporate_address,
                        factory_address,
                        state,
                        district,
                        city,
                        locality,
                    ],
                    "category": category,
                    "status": status,
                }
            )

        print(
            "Candidate universe: "
            f"{len(supplementary_records)} × "
            f"{len(prepared_primary)} = "
            f"{len(supplementary_records) * len(prepared_primary)} "
            "possible pairs"
        )

        # ----------------------------------------------------
        # 4. FIND BEST GEM CANDIDATE
        # ----------------------------------------------------

        print(
            "\n[4/7] Finding best primary candidate per "
            "supplementary record..."
        )

        matches = []

        auto_accept_count = 0
        review_count = 0
        reject_count = 0

        unresolved_records = 0

        for (
            supp_record_id,
            supp_name,
            supp_latitude,
            supp_longitude,
            supp_region,
            supp_category,
            supp_status,
        ) in supplementary_records:

            best_candidate = None

            best_sort_key = (
                -1.0,
                float("inf"),
            )

            for primary in prepared_primary:

                distance_m = haversine_meters(
                    supp_latitude,
                    supp_longitude,
                    primary["latitude"],
                    primary["longitude"],
                )

                name_score = name_similarity(
                    supp_name,
                    primary["site_name"],
                )

                spatial_score_value = spatial_score(
                    distance_m
                )

                address_score_value = address_score(
                    supp_region,
                    primary["address_fields"],
                )

                overall_score = (
                    calculate_overall_score(
                        name_score,
                        address_score_value,
                        spatial_score_value,
                    )
                )

                # Prefer high overall score, then shorter
                # distance as tie-breaker.
                sort_key = (
                    overall_score,
                    -(
                        distance_m
                        if distance_m is not None
                        else float("inf")
                    ),
                )

                if sort_key > best_sort_key:

                    best_sort_key = sort_key

                    best_candidate = {
                        "source_record_id": (
                            primary["source_record_id"]
                        ),
                        "site_name": (
                            primary["site_name"]
                        ),
                        "distance_m": distance_m,
                        "name_score": name_score,
                        "address_score": (
                            address_score_value
                        ),
                        "spatial_score": (
                            spatial_score_value
                        ),
                        "overall_score": (
                            overall_score
                        ),
                    }

            if best_candidate is None:

                unresolved_records += 1
                continue

            (
                decision,
                review_status,
                reviewer_note,
            ) = decide_match(
                name_score=best_candidate["name_score"],
                distance_m=best_candidate["distance_m"],
                overall_score=best_candidate["overall_score"],
            )

            match_type = (
                "NAME_SPATIAL"
            )

            # ------------------------------------------------
            # IMPORTANT:
            # source_a = supplementary
            # source_b = primary GEM
            # ------------------------------------------------

            matches.append(
                (
                    SUPPLEMENTARY_SOURCE,
                    supp_record_id,
                    PRIMARY_SOURCE,
                    best_candidate[
                        "source_record_id"
                    ],
                    match_type,
                    best_candidate["name_score"],
                    best_candidate["address_score"],
                    best_candidate["spatial_score"],
                    best_candidate["overall_score"],
                    decision,
                    review_status,
                    (
                        reviewer_note
                        + " "
                        + (
                            "Supplementary source name: "
                            f"{supp_name!r}; "
                            "best GEM candidate: "
                            f"{best_candidate['site_name']!r}; "
                            f"distance_m="
                            f"{best_candidate['distance_m']:.2f}."
                            if (
                                supp_name
                                and best_candidate[
                                    "site_name"
                                ]
                            )
                            else
                            (
                                "Supplementary record "
                                f"{supp_record_id} has no "
                                "reliable cross-source "
                                "name match."
                            )
                        )
                    ),
                    pipeline_stage_id,
                )
            )

            if decision == "AUTO_ACCEPT":
                auto_accept_count += 1

            elif decision == "REVIEW":
                review_count += 1

            elif decision == "REJECT":
                reject_count += 1

        # ----------------------------------------------------
        # 5. INSERT
        # ----------------------------------------------------

        print(
            "\n[5/7] Writing entity-match decisions..."
        )

        written = insert_matches(
            conn,
            matches,
        )

        print(
            f"Match decisions written: {written}"
        )

        print(
            f"AUTO_ACCEPT: {auto_accept_count}"
        )

        print(
            f"REVIEW     : {review_count}"
        )

        print(
            f"REJECT     : {reject_count}"
        )

        print(
            f"Unresolved without candidate: "
            f"{unresolved_records}"
        )

        # ----------------------------------------------------
        # 6. IMPORTANT diagnostics
        # ----------------------------------------------------

        print(
            "\n[6/7] Entity-resolution diagnostics..."
        )

        # Print decisions in a compact form by querying the rows
        # just written for this pipeline stage.
        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    source_a_record_id,
                    source_b_record_id,
                    decision,
                    review_status,
                    ROUND(name_score::numeric, 4),
                    ROUND(spatial_score::numeric, 4),
                    ROUND(overall_score::numeric, 4)
                FROM staging.entity_matches
                WHERE
                    pipeline_stage_id = %s
                ORDER BY
                    decision,
                    source_a_record_id;
                """,
                (
                    pipeline_stage_id,
                ),
            )

            diagnostic_rows = cur.fetchall()

        for row in diagnostic_rows:

            print(
                "  "
                f"{row[0]} -> {row[1]} | "
                f"{row[2]} | "
                f"{row[3]} | "
                f"name={row[4]} | "
                f"spatial={row[5]} | "
                f"overall={row[6]}"
            )

        # ----------------------------------------------------
        # 7. FINALIZE
        # ----------------------------------------------------

        print(
            "\n[7/7] Finalizing Steel entity resolution..."
        )

        message = (
            f"AUTO_ACCEPT={auto_accept_count}; "
            f"REVIEW={review_count}; "
            f"REJECT={reject_count}; "
            f"unresolved_without_candidate="
            f"{unresolved_records}"
        )

        finish_success(
            conn=conn,
            pipeline_run_id=pipeline_run_id,
            pipeline_stage_id=pipeline_stage_id,
            records_read=(
                len(supplementary_records)
                + len(primary_records)
            ),
            records_written=written,
            records_rejected=(
                reject_count
                + unresolved_records
            ),
            message=message,
        )

        print(
            "\nSTEEL ENTITY RESOLUTION: SUCCESS"
        )

        print("-" * 72)

        print(
            f"Supplementary records processed: "
            f"{len(supplementary_records)}"
        )

        print(
            f"GEM primary records available  : "
            f"{len(primary_records)}"
        )

        print(
            f"Entity-match rows written       : "
            f"{written}"
        )

        print(
            f"AUTO_ACCEPT                    : "
            f"{auto_accept_count}"
        )

        print(
            f"REVIEW                         : "
            f"{review_count}"
        )

        print(
            f"REJECT                         : "
            f"{reject_count}"
        )

        print(
            f"Unresolved without candidate   : "
            f"{unresolved_records}"
        )

        print(
            f"Pipeline Run ID                : "
            f"{pipeline_run_id}"
        )

    except Exception as exc:

        print(
            "\nSTEEL ENTITY RESOLUTION FAILED"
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
