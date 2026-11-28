from __future__ import annotations

import math
import os
import re
import sys
import uuid
from datetime import datetime
from difflib import SequenceMatcher

import psycopg2
from psycopg2.extras import execute_batch


# ============================================================
# 21_mining_entity_resolution.py
#
# PURPOSE
#   Match supplementary GEM coal / iron-ore mining records
#   against the canonical NGDR mining facility master.
#
# CANONICAL MASTER
#   NGDR_MINING_FACILITIES
#   2460 records
#
# SUPPLEMENTARY SOURCES
#   GEM_COAL_MINE_TRACKER       366
#   GEM_IRON_ORE_MINE_TRACKER   225
#
# IMPORTANT
#   - Does NOT create CORE facilities.
#   - Does NOT modify staging records.
#   - Writes only to staging.entity_matches + audit tables.
#   - Uses name + spatial evidence.
#   - One best NGDR candidate is recorded for every
#     supplementary record.
#   - REVIEW is used when evidence is ambiguous.
#   - REJECT is used when evidence is weak.
#   - No OSM lookup is performed here.
#
# MATCHING LOGIC
#   Name score:
#       normalized SequenceMatcher ratio
#
#   Spatial score:
#       <= 0.10 km  -> 1.00
#       <= 0.50 km  -> 0.98
#       <= 1 km     -> 0.95
#       <= 2 km     -> 0.90
#       <= 5 km     -> 0.80
#       <= 10 km    -> 0.65
#       <= 25 km    -> 0.40
#       <= 50 km    -> 0.20
#       > 50 km     -> 0.00
#
#   Overall:
#       0.65 * name_score + 0.35 * spatial_score
#
# AUTO_ACCEPT:
#       overall >= 0.88
#       AND name_score >= 0.75
#       AND distance <= 10 km
#
# REVIEW:
#       overall >= 0.65
#       OR name_score >= 0.55
#       OR distance <= 5 km
#
# Otherwise:
#       REJECT
#
# NOTE:
#   These thresholds are conservative because a false merge can
#   corrupt canonical facility identity. Unmatched/rejected
#   supplementary records are retained as source evidence.
# ============================================================


DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


PIPELINE_NAME = "MINING_ENTITY_RESOLUTION"
PIPELINE_VERSION = "1.0.0"
STAGE_ORDER = 21


NGDR_SOURCE = "NGDR_MINING_FACILITIES"
COAL_SOURCE = "GEM_COAL_MINE_TRACKER"
IRON_SOURCE = "GEM_IRON_ORE_MINE_TRACKER"

SUPPLEMENTARY_SOURCES = (
    COAL_SOURCE,
    IRON_SOURCE,
)


# ============================================================
# Text normalization
# ============================================================

def normalize_name(value):
    if value is None:
        return ""

    value = str(value).upper().strip()

    if not value:
        return ""

    # Common punctuation -> spaces
    value = re.sub(r"[^A-Z0-9]+", " ", value)

    # Normalize common mining wording.
    replacements = {
        "COLLIERY": "MINE",
        "COLLIERIES": "MINE",
        "MINES": "MINE",
        "MINING": "",
        "PROJECT": "",
        "PROJECTS": "",
        "LIMITED": "",
        "LTD": "",
        "PRIVATE": "",
        "PVT": "",
        "PLC": "",
        "COMPANY": "",
        "CO": "",
    }

    tokens = value.split()

    cleaned = []

    for token in tokens:
        replacement = replacements.get(token, token)

        if replacement:
            cleaned.append(replacement)

    # Preserve token information but make spacing deterministic.
    value = " ".join(cleaned)

    return value.strip()


def token_similarity(a, b):
    a = normalize_name(a)
    b = normalize_name(b)

    if not a or not b:
        return 0.0

    if a == b:
        return 1.0

    ratio = SequenceMatcher(None, a, b).ratio()

    a_tokens = set(a.split())
    b_tokens = set(b.split())

    if a_tokens and b_tokens:
        intersection = len(a_tokens & b_tokens)
        union = len(a_tokens | b_tokens)

        jaccard = intersection / union

        # Give token overlap useful weight while retaining
        # character-level evidence.
        return min(
            1.0,
            0.60 * ratio + 0.40 * jaccard,
        )

    return ratio


# ============================================================
# Spatial calculations
# ============================================================

def haversine_km(lat1, lon1, lat2, lon2):
    if (
        lat1 is None
        or lon1 is None
        or lat2 is None
        or lon2 is None
    ):
        return None

    radius_km = 6371.0088

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)

    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1)
        * math.cos(phi2)
        * math.sin(delta_lambda / 2) ** 2
    )

    return (
        2
        * radius_km
        * math.asin(math.sqrt(a))
    )


def spatial_score(distance_km):
    if distance_km is None:
        return 0.0

    if distance_km <= 0.10:
        return 1.00

    if distance_km <= 0.50:
        return 0.98

    if distance_km <= 1.00:
        return 0.95

    if distance_km <= 2.00:
        return 0.90

    if distance_km <= 5.00:
        return 0.80

    if distance_km <= 10.00:
        return 0.65

    if distance_km <= 25.00:
        return 0.40

    if distance_km <= 50.00:
        return 0.20

    return 0.00


# ============================================================
# Database
# ============================================================

def connect_database():
    print("\n[1/7] Connecting to PostgreSQL...")

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "POSTGRES_PASSWORD environment variable is not set."
        )

    conn = psycopg2.connect(**DB_CONFIG)

    if conn.info.dbname != "industrial_thermal_intelligence":
        actual = conn.info.dbname
        conn.close()

        raise RuntimeError(
            "SAFETY CHECK FAILED.\n"
            f"Connected database: {actual}\n"
            "Expected database: industrial_thermal_intelligence"
        )

    print(
        f"Connected database: {conn.info.dbname}"
    )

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
                %s,
                %s,
                'RUNNING'
            )
            RETURNING pipeline_stage_id;
            """,
            (
                pipeline_run_id,
                "MINING_ENTITY_RESOLUTION",
                STAGE_ORDER,
            ),
        )

        pipeline_stage_id = cur.fetchone()[0]

    conn.commit()

    return (
        pipeline_run_id,
        pipeline_stage_id,
        run_id,
    )


# ============================================================
# Read staging data
# ============================================================

def fetch_staging_records(conn):
    print("\n[2/7] Reading Mining staging records...")

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT
                staging_industrial_id,
                source_name,
                source_record_id,
                site_name_raw,
                site_normalized,
                latitude_raw,
                longitude_raw,
                state_raw,
                district_raw,
                operational_status_raw
            FROM staging.industrial_records
            WHERE source_name IN (
                %s,
                %s,
                %s
            )
            ORDER BY source_name, staging_industrial_id;
            """,
            (
                NGDR_SOURCE,
                COAL_SOURCE,
                IRON_SOURCE,
            ),
        )

        rows = cur.fetchall()

    ngdr = []
    supplementary = []

    for row in rows:

        record = {
            "staging_industrial_id": row[0],
            "source_name": row[1],
            "source_record_id": row[2],
            "site_name_raw": row[3],
            "site_normalized": row[4],
            "latitude": row[5],
            "longitude": row[6],
            "state_raw": row[7],
            "district_raw": row[8],
            "status": row[9],
        }

        if row[1] == NGDR_SOURCE:
            ngdr.append(record)

        else:
            supplementary.append(record)

    print(
        f"  NGDR canonical records : {len(ngdr)}"
    )

    print(
        f"  GEM supplementary      : {len(supplementary)}"
    )

    expected_supplementary = 366 + 225

    if len(ngdr) != 2460:
        raise RuntimeError(
            f"Expected 2460 NGDR records, found {len(ngdr)}"
        )

    if len(supplementary) != expected_supplementary:
        raise RuntimeError(
            f"Expected {expected_supplementary} GEM records, "
            f"found {len(supplementary)}"
        )

    return ngdr, supplementary


# ============================================================
# Candidate search
# ============================================================

def choose_best_candidate(supp_record, ngdr_records):
    best = None
    second_best = None

    supp_name = (
        supp_record["site_name_raw"]
        or supp_record["site_normalized"]
        or ""
    )

    supp_lat = supp_record["latitude"]
    supp_lon = supp_record["longitude"]

    for master in ngdr_records:

        distance = haversine_km(
            supp_lat,
            supp_lon,
            master["latitude"],
            master["longitude"],
        )

        name_score = token_similarity(
            supp_name,
            master["site_name_raw"]
            or master["site_normalized"]
            or "",
        )

        spatial = spatial_score(
            distance
        )

        overall = (
            0.65 * name_score
            + 0.35 * spatial
        )

        candidate = {
            "master": master,
            "distance_km": distance,
            "name_score": name_score,
            "spatial_score": spatial,
            "overall_score": overall,
        }

        if (
            best is None
            or candidate["overall_score"]
            > best["overall_score"]
        ):
            second_best = best
            best = candidate

        elif (
            second_best is None
            or candidate["overall_score"]
            > second_best["overall_score"]
        ):
            second_best = candidate

    return best, second_best


# ============================================================
# Decision logic
# ============================================================

def make_decision(
    name_score,
    distance_km,
    overall_score,
):
    # Strong evidence:
    # high name similarity + reasonably close location.
    if (
        overall_score >= 0.88
        and name_score >= 0.75
        and distance_km is not None
        and distance_km <= 10.0
    ):
        return "AUTO_ACCEPT"

    # Ambiguous evidence goes to review.
    if (
        overall_score >= 0.65
        or name_score >= 0.55
        or (
            distance_km is not None
            and distance_km <= 5.0
        )
    ):
        return "REVIEW"

    return "REJECT"


# ============================================================
# Existing match protection
# ============================================================

def verify_no_existing_mining_matches(conn):
    print("\n[3/7] Checking existing Mining entity matches...")

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COUNT(*)
            FROM staging.entity_matches
            WHERE (
                source_a IN (%s, %s)
                AND source_b = %s
            )
            OR (
                source_a = %s
                AND source_b IN (%s, %s)
            );
            """,
            (
                COAL_SOURCE,
                IRON_SOURCE,
                NGDR_SOURCE,
                NGDR_SOURCE,
                COAL_SOURCE,
                IRON_SOURCE,
            ),
        )

        existing = int(
            cur.fetchone()[0]
        )

    print(
        f"  Existing Mining entity matches: {existing}"
    )

    if existing:
        raise RuntimeError(
            "Mining entity matches already exist. "
            "Stopping to prevent duplicate match records."
        )


# ============================================================
# Build matches
# ============================================================

def build_matches(ngdr_records, supplementary_records):
    print(
        "\n[4/7] Resolving supplementary Mining records..."
    )

    matches = []

    category_counts = {
        "AUTO_ACCEPT": 0,
        "REVIEW": 0,
        "REJECT": 0,
    }

    source_counts = {}

    for index, supp in enumerate(supplementary_records, start=1):

        best, second_best = choose_best_candidate(
            supp,
            ngdr_records,
        )

        if best is None:
            raise RuntimeError(
                "No NGDR candidate could be generated."
            )

        master = best["master"]

        decision = make_decision(
            best["name_score"],
            best["distance_km"],
            best["overall_score"],
        )

        # If the best and second-best candidates are nearly tied,
        # downgrade AUTO_ACCEPT to REVIEW.
        if (
            decision == "AUTO_ACCEPT"
            and second_best is not None
            and (
                best["overall_score"]
                - second_best["overall_score"]
            ) < 0.05
        ):
            decision = "REVIEW"

        category_counts[decision] += 1

        source_counts.setdefault(
            supp["source_name"],
            {
                "total": 0,
                "AUTO_ACCEPT": 0,
                "REVIEW": 0,
                "REJECT": 0,
            },
        )

        source_counts[
            supp["source_name"]
        ]["total"] += 1

        source_counts[
            supp["source_name"]
        ][decision] += 1

        reviewer_note = (
            f"Best candidate from NGDR mining master. "
            f"distance_km="
            f"{best['distance_km']:.3f}; "
            f"second_best_overall="
            f"{second_best['overall_score']:.4f}"
            if (
                best["distance_km"] is not None
                and second_best is not None
            )
            else (
                "Best candidate from NGDR mining master."
            )
        )

        if decision == "REVIEW":
            reviewer_note += (
                " Manual confirmation required before "
                "supplementary record enriches canonical facility."
            )

        if decision == "REJECT":
            reviewer_note += (
                " Evidence too weak for canonical facility merge."
            )

        matches.append(
            {
                "source_a": supp["source_name"],
                "source_a_record_id": supp["source_record_id"],
                "source_b": NGDR_SOURCE,
                "source_b_record_id": master["source_record_id"],
                "match_type": "MINING_SUPPLEMENTARY_TO_NGDR",
                "name_score": best["name_score"],
                "address_score": 0.0,
                "spatial_score": best["spatial_score"],
                "overall_score": best["overall_score"],
                "decision": decision,
                "review_status": (
                    "CONFIRMED"
                    if decision == "AUTO_ACCEPT"
                    else "PENDING"
                ),
                "reviewer_note": reviewer_note,
            }
        )

        if index % 100 == 0:
            print(
                f"  Processed {index}/"
                f"{len(supplementary_records)} supplementary records..."
            )

    print(
        "\n  Resolution totals:"
    )

    for decision in (
        "AUTO_ACCEPT",
        "REVIEW",
        "REJECT",
    ):
        print(
            f"    {decision:12}: "
            f"{category_counts[decision]}"
        )

    print(
        "\n  Source breakdown:"
    )

    for source_name in (
        COAL_SOURCE,
        IRON_SOURCE,
    ):
        data = source_counts[source_name]

        print(
            f"    {source_name}: "
            f"{data['total']} total | "
            f"AUTO_ACCEPT={data['AUTO_ACCEPT']} | "
            f"REVIEW={data['REVIEW']} | "
            f"REJECT={data['REJECT']}"
        )

    return matches, category_counts


# ============================================================
# Insert entity matches
# ============================================================

def insert_matches(
    conn,
    matches,
    pipeline_stage_id,
):
    print(
        "\n[5/7] Writing entity matches..."
    )

    insert_sql = """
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
            pipeline_stage_id,
            created_at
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
            %s,
            CURRENT_TIMESTAMP
        );
    """

    values = []

    for match in matches:
        values.append(
            (
                match["source_a"],
                match["source_a_record_id"],
                match["source_b"],
                match["source_b_record_id"],
                match["match_type"],
                match["name_score"],
                match["address_score"],
                match["spatial_score"],
                match["overall_score"],
                match["decision"],
                match["review_status"],
                match["reviewer_note"],
                pipeline_stage_id,
            )
        )

    with conn.cursor() as cur:
        execute_batch(
            cur,
            insert_sql,
            values,
            page_size=250,
        )

    conn.commit()

    return len(values)


# ============================================================
# Audit finish
# ============================================================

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
                    (
                        str(error_message)[:4000],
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

        conn = connect_database()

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

        ngdr_records, supplementary_records = (
            fetch_staging_records(conn)
        )

        verify_no_existing_mining_matches(
            conn
        )

        matches, category_counts = build_matches(
            ngdr_records,
            supplementary_records,
        )

        written = insert_matches(
            conn,
            matches,
            pipeline_stage_id,
        )

        finish_pipeline(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read=len(supplementary_records),
            records_written=written,
        )

        print(
            "\n[7/7] MINING ENTITY RESOLUTION SUCCESS"
        )

        print(
            "------------------------------------------"
        )

        print(
            f"Supplementary records : "
            f"{len(supplementary_records)}"
        )

        print(
            f"Entity matches written : "
            f"{written}"
        )

        print(
            f"AUTO_ACCEPT            : "
            f"{category_counts['AUTO_ACCEPT']}"
        )

        print(
            f"REVIEW                 : "
            f"{category_counts['REVIEW']}"
        )

        print(
            f"REJECT                 : "
            f"{category_counts['REJECT']}"
        )

        print(
            f"Pipeline Run ID        : "
            f"{pipeline_run_id}"
        )

        print(
            "\nOnly AUTO_ACCEPT matches are eligible "
            "for automatic supplementary enrichment."
        )

        print(
            "REVIEW and REJECT remain source evidence "
            "and do not create duplicate CORE facilities."
        )

    except Exception as exc:

        print(
            "\nMINING ENTITY RESOLUTION FAILED"
        )

        print(
            "------------------------------------------"
        )

        print(
            type(exc).__name__
        )

        print(
            exc
        )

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
