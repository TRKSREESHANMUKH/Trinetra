import os
import sys
import math
from datetime import datetime, timezone

import psycopg2


DB_NAME = "industrial_thermal_intelligence"

PIPELINE_NAME = "THERMAL_EVENT_CONTEXT_ENRICHMENT"
PIPELINE_VERSION = "1.0.2"

# MVP spatial candidate search radius.
# This is an operational search radius, not a causality threshold.
CANDIDATE_RADIUS_M = 5000.0

# Prototype ambiguity scale. Keep configurable and do not treat as scientifically
# validated until evaluated with project data.
AMBIGUITY_SIGMA_M = 200.0

# Existing WorldCover coordinate lookup function.
LANDCOVER_FUNCTION = "core.get_landcover_at_coordinate"

CATEGORY_CODES = {
    "refinery": "OIL_REFINERY",
    "petrochemical": "PETROCHEMICAL",
    "power": "THERMAL_POWER",
    "steel": "STEEL",
    "mining": "MINING",
    "lng": "LNG_TERMINAL",
}


def fail(message: str) -> None:
    print(f"ERROR: {message}")
    sys.exit(1)


def get_connection():
    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        fail("POSTGRES_PASSWORD is not set in this PowerShell session.")

    conn = psycopg2.connect(
        host="localhost",
        port=5432,
        dbname=DB_NAME,
        user="postgres",
        password=password,
    )

    if conn.info.dbname != DB_NAME:
        actual = conn.info.dbname
        conn.close()
        fail(
            f"Database safety check failed. Expected '{DB_NAME}', got '{actual}'."
        )

    return conn


def create_audit_run(conn):
    run_id = (
        f"{PIPELINE_NAME}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"
    )

    with conn.cursor() as cur:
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
                %s, %s, %s, %s, 'RUNNING', 0, 0, 0, %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                "thermal.thermal_events",
                '{"candidate_radius_m": 5000, '
                '"ambiguity_sigma_m": 200}',
            ),
        )
        return cur.fetchone()[0]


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
            VALUES (%s, %s, %s, 'RUNNING', 0, 0, 0)
            RETURNING pipeline_stage_id;
            """,
            (
                pipeline_run_id,
                "THERMAL_EVENT_CONTEXT",
                1,
            ),
        )
        return cur.fetchone()[0]


def update_audit_success(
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
                records_in = %s,
                records_out = %s,
                records_rejected = 0
            WHERE pipeline_stage_id = %s;
            """,
            (records_read, records_written, pipeline_stage_id),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status = 'SUCCESS',
                records_read = %s,
                records_written = %s,
                records_rejected = 0
            WHERE pipeline_run_id = %s;
            """,
            (records_read, records_written, pipeline_run_id),
        )

    conn.commit()


def update_audit_failure(
    conn,
    pipeline_run_id,
    pipeline_stage_id,
    error_message,
):
    try:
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
    except Exception:
        conn.rollback()


def verify_required_objects(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = 'thermal'
                  AND table_name = 'thermal_events'
            );
            """
        )
        if not cur.fetchone()[0]:
            raise RuntimeError("thermal.thermal_events does not exist.")

        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema = 'thermal'
                  AND table_name = 'event_context'
            );
            """
        )
        if not cur.fetchone()[0]:
            raise RuntimeError("thermal.event_context does not exist.")

        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'core'
                  AND p.proname = 'get_landcover_at_coordinate'
                  AND p.pronargs = 2
            );
            """
        )
        if not cur.fetchone()[0]:
            raise RuntimeError(
                "core.get_landcover_at_coordinate(latitude, longitude) "
                "was not found."
            )


def ensure_context_schema(conn):
    """
    Extend the existing event_context table with the common spatial
    association fields required by the operational architecture.

    Existing per-category fields remain intact. These additional fields
    provide nearest/second-nearest cross-category evidence and ambiguity.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            ALTER TABLE thermal.event_context
                ADD COLUMN IF NOT EXISTS nearest_facility_id
                    BIGINT REFERENCES core.facilities(facility_id),
                ADD COLUMN IF NOT EXISTS nearest_category_id
                    SMALLINT REFERENCES core.facility_categories(category_id),
                ADD COLUMN IF NOT EXISTS distance_to_nearest_m
                    DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS second_nearest_facility_id
                    BIGINT REFERENCES core.facilities(facility_id),
                ADD COLUMN IF NOT EXISTS second_nearest_category_id
                    SMALLINT REFERENCES core.facility_categories(category_id),
                ADD COLUMN IF NOT EXISTS distance_to_second_nearest_m
                    DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS spatial_ambiguity_score
                    DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS spatial_relation
                    TEXT;
            """

        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_event_context_nearest_facility
            ON thermal.event_context(nearest_facility_id);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_event_context_nearest_category
            ON thermal.event_context(nearest_category_id);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_event_context_ambiguity
            ON thermal.event_context(spatial_ambiguity_score);
            """
        )

    conn.commit()


def get_category_ids(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT category_code, category_id
            FROM core.facility_categories
            WHERE category_code = ANY(%s);
            """,
            (list(CATEGORY_CODES.values()),),
        )

        rows = dict(cur.fetchall())

    missing = [
        code for code in CATEGORY_CODES.values()
        if code not in rows
    ]
    if missing:
        raise RuntimeError(
            "Missing required facility categories: "
            + ", ".join(sorted(missing))
        )

    return rows


def build_context(conn, category_ids):
    """
    Populate thermal.event_context from existing event centroids.

    Notes:
    - Uses current verified/current facility coordinates for nearest-facility
      distances.
    - Uses actual facility geometries where available for inside checks.
    - Uses core.mining_leases separately for mining lease containment.
    - Uses the existing strict WorldCover lookup function.
    - Does not write ML predictions or anomaly outputs.
    """

    sql = """
    INSERT INTO thermal.event_context (
        thermal_event_id,

        nearest_facility_id,
        nearest_category_id,
        distance_to_nearest_m,
        second_nearest_facility_id,
        second_nearest_category_id,
        distance_to_second_nearest_m,
        spatial_ambiguity_score,
        spatial_relation,

        nearest_refinery_id,
        distance_to_refinery_m,
        nearest_petrochemical_id,
        distance_to_petrochemical_m,
        nearest_power_id,
        distance_to_power_m,
        nearest_steel_id,
        distance_to_steel_m,
        nearest_mining_id,
        distance_to_mining_m,
        nearest_lng_id,
        distance_to_lng_m,

        inside_refinery,
        inside_petrochemical,
        inside_power_plant,
        inside_steel_plant,
        inside_mining_lease,
        inside_lng_terminal,

        landcover_class,
        industrial_area_indicator,

        generated_at,
        enrichment_version
    )
    WITH event_points AS (
        SELECT
            e.thermal_event_id,
            e.centroid
        FROM thermal.thermal_events e
        WHERE e.centroid IS NOT NULL
    ),
    nearest AS (
        SELECT
            ep.thermal_event_id,

            c1.nearest_facility_id,
            c1.nearest_category_id,
            c1.distance_to_nearest_m,
            c1.second_nearest_facility_id,
            c1.second_nearest_category_id,
            c1.distance_to_second_nearest_m,
            c1.spatial_ambiguity_score,
            c1.spatial_relation,

            r.nearest_refinery_id,
            r.distance_to_refinery_m,

            p.nearest_petrochemical_id,
            p.distance_to_petrochemical_m,

            pw.nearest_power_id,
            pw.distance_to_power_m,

            s.nearest_steel_id,
            s.distance_to_steel_m,

            m.nearest_mining_id,
            m.distance_to_mining_m,

            l.nearest_lng_id,
            l.distance_to_lng_m

        FROM event_points ep

        LEFT JOIN LATERAL (
            WITH candidates AS (
                SELECT DISTINCT ON (fc.facility_id)
                    fc.facility_id,
                    fcm.category_id,
                    ST_Distance(fc.geometry, ep.centroid) AS distance_m
                FROM core.facility_coordinates fc
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fc.facility_id
                WHERE fc.is_current = TRUE
                  AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
                ORDER BY fc.facility_id, distance_m
            ),
            ranked AS (
                SELECT
                    facility_id,
                    category_id,
                    distance_m,
                    ROW_NUMBER() OVER (
                        ORDER BY distance_m, facility_id
                    ) AS rn
                FROM candidates
            )
            SELECT
                MAX(facility_id) FILTER (WHERE rn = 1) AS nearest_facility_id,
                MAX(category_id) FILTER (WHERE rn = 1) AS nearest_category_id,
                MAX(distance_m) FILTER (WHERE rn = 1) AS distance_to_nearest_m,
                MAX(facility_id) FILTER (WHERE rn = 2) AS second_nearest_facility_id,
                MAX(category_id) FILTER (WHERE rn = 2) AS second_nearest_category_id,
                MAX(distance_m) FILTER (WHERE rn = 2) AS distance_to_second_nearest_m,
                CASE
                    WHEN MAX(distance_m) FILTER (WHERE rn = 2) IS NULL
                        THEN 0.0
                    ELSE EXP(
                        -ABS(
                            MAX(distance_m) FILTER (WHERE rn = 2)
                            - MAX(distance_m) FILTER (WHERE rn = 1)
                        ) / %(ambiguity_sigma)s
                    )
                END AS spatial_ambiguity_score,
                CASE
                    WHEN MAX(distance_m) FILTER (WHERE rn = 1) IS NULL
                        THEN 'NO_NEARBY_FACILITY'
                    WHEN MAX(distance_m) FILTER (WHERE rn = 1) = 0
                        THEN 'ON_FACILITY_POINT'
                    ELSE 'NEAR_FACILITY'
                END AS spatial_relation
            FROM ranked
        ) c1 ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_refinery_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_refinery_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(refinery_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) r ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_petrochemical_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_petrochemical_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(petrochemical_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) p ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_power_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_power_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(power_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) pw ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_steel_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_steel_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(steel_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) s ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_mining_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_mining_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(mining_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) m ON TRUE

        LEFT JOIN LATERAL (
            SELECT
                fc.facility_id AS nearest_lng_id,
                ST_Distance(fc.geometry, ep.centroid) AS distance_to_lng_m
            FROM core.facility_coordinates fc
            JOIN core.facility_category_map fcm
              ON fcm.facility_id = fc.facility_id
            WHERE fc.is_current = TRUE
              AND fcm.category_id = %(lng_id)s
              AND ST_DWithin(fc.geometry, ep.centroid, %(radius)s)
            ORDER BY fc.geometry <-> ep.centroid
            LIMIT 1
        ) l ON TRUE
    ),
    inside AS (
        SELECT
            ep.thermal_event_id,

            EXISTS (
                SELECT 1
                FROM core.facility_geometries fg
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fg.facility_id
                WHERE fg.is_current = TRUE
                  AND fg.geometry_type IN ('POLYGON', 'MULTIPOLYGON')
                  AND fcm.category_id = %(refinery_id)s
                  AND ST_Covers(fg.geom, ep.centroid::geometry)
            ) AS inside_refinery,

            EXISTS (
                SELECT 1
                FROM core.facility_geometries fg
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fg.facility_id
                WHERE fg.is_current = TRUE
                  AND fg.geometry_type IN ('POLYGON', 'MULTIPOLYGON')
                  AND fcm.category_id = %(petrochemical_id)s
                  AND ST_Covers(fg.geom, ep.centroid::geometry)
            ) AS inside_petrochemical,

            EXISTS (
                SELECT 1
                FROM core.facility_geometries fg
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fg.facility_id
                WHERE fg.is_current = TRUE
                  AND fg.geometry_type IN ('POLYGON', 'MULTIPOLYGON')
                  AND fcm.category_id = %(power_id)s
                  AND ST_Covers(fg.geom, ep.centroid::geometry)
            ) AS inside_power_plant,

            EXISTS (
                SELECT 1
                FROM core.facility_geometries fg
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fg.facility_id
                WHERE fg.is_current = TRUE
                  AND fg.geometry_type IN ('POLYGON', 'MULTIPOLYGON')
                  AND fcm.category_id = %(steel_id)s
                  AND ST_Covers(fg.geom, ep.centroid::geometry)
            ) AS inside_steel_plant,

            EXISTS (
                SELECT 1
                FROM core.mining_leases ml
                WHERE ml.geom IS NOT NULL
                  AND ST_Covers(ml.geom, ep.centroid::geometry)
            ) AS inside_mining_lease,

            EXISTS (
                SELECT 1
                FROM core.facility_geometries fg
                JOIN core.facility_category_map fcm
                  ON fcm.facility_id = fg.facility_id
                WHERE fg.is_current = TRUE
                  AND fg.geometry_type IN ('POLYGON', 'MULTIPOLYGON')
                  AND fcm.category_id = %(lng_id)s
                  AND ST_Covers(fg.geom, ep.centroid::geometry)
            ) AS inside_lng_terminal

        FROM event_points ep
    ),
    landcover AS (
        SELECT
            ep.thermal_event_id,
            lc.class_name AS landcover_class
        FROM event_points ep
        LEFT JOIN LATERAL core.get_landcover_at_coordinate(
            ST_Y(ep.centroid::geometry),
            ST_X(ep.centroid::geometry)
        ) lc ON TRUE
    ),
    final_rows AS (
        SELECT
            n.thermal_event_id,

            n.nearest_facility_id,
            n.nearest_category_id,
            n.distance_to_nearest_m,
            n.second_nearest_facility_id,
            n.second_nearest_category_id,
            n.distance_to_second_nearest_m,
            n.spatial_ambiguity_score,
            n.spatial_relation,

            n.nearest_refinery_id,
            n.distance_to_refinery_m,
            n.nearest_petrochemical_id,
            n.distance_to_petrochemical_m,
            n.nearest_power_id,
            n.distance_to_power_m,
            n.nearest_steel_id,
            n.distance_to_steel_m,
            n.nearest_mining_id,
            n.distance_to_mining_m,
            n.nearest_lng_id,
            n.distance_to_lng_m,

            i.inside_refinery,
            i.inside_petrochemical,
            i.inside_power_plant,
            i.inside_steel_plant,
            i.inside_mining_lease,
            i.inside_lng_terminal,

            lc.landcover_class,

            (
                n.nearest_refinery_id IS NOT NULL
                OR n.nearest_petrochemical_id IS NOT NULL
                OR n.nearest_power_id IS NOT NULL
                OR n.nearest_steel_id IS NOT NULL
                OR n.nearest_mining_id IS NOT NULL
                OR n.nearest_lng_id IS NOT NULL
                OR i.inside_refinery
                OR i.inside_petrochemical
                OR i.inside_power_plant
                OR i.inside_steel_plant
                OR i.inside_mining_lease
                OR i.inside_lng_terminal
            ) AS industrial_area_indicator

        FROM nearest n
        JOIN inside i
          ON i.thermal_event_id = n.thermal_event_id
        LEFT JOIN landcover lc
          ON lc.thermal_event_id = n.thermal_event_id
    )
    SELECT
        thermal_event_id,

        nearest_facility_id,
        nearest_category_id,
        distance_to_nearest_m,
        second_nearest_facility_id,
        second_nearest_category_id,
        distance_to_second_nearest_m,
        spatial_ambiguity_score,
        spatial_relation,

        nearest_refinery_id,
        distance_to_refinery_m,
        nearest_petrochemical_id,
        distance_to_petrochemical_m,
        nearest_power_id,
        distance_to_power_m,
        nearest_steel_id,
        distance_to_steel_m,
        nearest_mining_id,
        distance_to_mining_m,
        nearest_lng_id,
        distance_to_lng_m,

        inside_refinery,
        inside_petrochemical,
        inside_power_plant,
        inside_steel_plant,
        inside_mining_lease,
        inside_lng_terminal,

        landcover_class,
        industrial_area_indicator,

        CURRENT_TIMESTAMP,
        %(version)s
    FROM final_rows
    ON CONFLICT (thermal_event_id)
    DO UPDATE SET
        nearest_facility_id = EXCLUDED.nearest_facility_id,
        nearest_category_id = EXCLUDED.nearest_category_id,
        distance_to_nearest_m = EXCLUDED.distance_to_nearest_m,
        second_nearest_facility_id = EXCLUDED.second_nearest_facility_id,
        second_nearest_category_id = EXCLUDED.second_nearest_category_id,
        distance_to_second_nearest_m = EXCLUDED.distance_to_second_nearest_m,
        spatial_ambiguity_score = EXCLUDED.spatial_ambiguity_score,
        spatial_relation = EXCLUDED.spatial_relation,

        nearest_refinery_id = EXCLUDED.nearest_refinery_id,
        distance_to_refinery_m = EXCLUDED.distance_to_refinery_m,
        nearest_petrochemical_id = EXCLUDED.nearest_petrochemical_id,
        distance_to_petrochemical_m = EXCLUDED.distance_to_petrochemical_m,
        nearest_power_id = EXCLUDED.nearest_power_id,
        distance_to_power_m = EXCLUDED.distance_to_power_m,
        nearest_steel_id = EXCLUDED.nearest_steel_id,
        distance_to_steel_m = EXCLUDED.distance_to_steel_m,
        nearest_mining_id = EXCLUDED.nearest_mining_id,
        distance_to_mining_m = EXCLUDED.distance_to_mining_m,
        nearest_lng_id = EXCLUDED.nearest_lng_id,
        distance_to_lng_m = EXCLUDED.distance_to_lng_m,
        inside_refinery = EXCLUDED.inside_refinery,
        inside_petrochemical = EXCLUDED.inside_petrochemical,
        inside_power_plant = EXCLUDED.inside_power_plant,
        inside_steel_plant = EXCLUDED.inside_steel_plant,
        inside_mining_lease = EXCLUDED.inside_mining_lease,
        inside_lng_terminal = EXCLUDED.inside_lng_terminal,
        landcover_class = EXCLUDED.landcover_class,
        industrial_area_indicator = EXCLUDED.industrial_area_indicator,
        generated_at = EXCLUDED.generated_at,
        enrichment_version = EXCLUDED.enrichment_version;
    """

    params = {
        "refinery_id": category_ids[CATEGORY_CODES["refinery"]],
        "petrochemical_id": category_ids[CATEGORY_CODES["petrochemical"]],
        "power_id": category_ids[CATEGORY_CODES["power"]],
        "steel_id": category_ids[CATEGORY_CODES["steel"]],
        "mining_id": category_ids[CATEGORY_CODES["mining"]],
        "lng_id": category_ids[CATEGORY_CODES["lng"]],
        "radius": CANDIDATE_RADIUS_M,
        "ambiguity_sigma": AMBIGUITY_SIGMA_M,
        "version": PIPELINE_VERSION,
    }

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.thermal_events
            WHERE centroid IS NOT NULL;
            """
        )
        records_read = cur.fetchone()[0]

        cur.execute(sql, params)

        cur.execute(
            "SELECT COUNT(*) FROM thermal.event_context;"
        )
        records_written = cur.fetchone()[0]

    conn.commit()
    return records_read, records_written


def run_qa(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_context,
                COUNT(*) FILTER (
                    WHERE thermal_event_id IS NOT NULL
                ) AS event_ids,
                COUNT(*) FILTER (
                    WHERE spatial_ambiguity_score IS NOT NULL
                      AND (
                          spatial_ambiguity_score < 0
                          OR spatial_ambiguity_score > 1
                      )
                ) AS invalid_ambiguity_scores,
                COUNT(*) FILTER (
                    WHERE distance_to_nearest_m < 0
                       OR distance_to_second_nearest_m < 0
                       OR distance_to_refinery_m < 0
                       OR distance_to_petrochemical_m < 0
                       OR distance_to_power_m < 0
                       OR distance_to_steel_m < 0
                       OR distance_to_mining_m < 0
                       OR distance_to_lng_m < 0
                ) AS negative_distances,
                COUNT(*) FILTER (
                    WHERE NOT (
                        distance_to_refinery_m IS NULL
                        OR distance_to_petrochemical_m IS NULL
                        OR distance_to_power_m IS NULL
                        OR distance_to_steel_m IS NULL
                        OR distance_to_mining_m IS NULL
                        OR distance_to_lng_m IS NULL
                        OR (
                            distance_to_refinery_m >= 0
                            AND distance_to_refinery_m <= %(radius)s
                            AND nearest_refinery_id IS NOT NULL
                        )
                        OR (
                            distance_to_petrochemical_m >= 0
                            AND distance_to_petrochemical_m <= %(radius)s
                            AND nearest_petrochemical_id IS NOT NULL
                        )
                        OR (
                            distance_to_power_m >= 0
                            AND distance_to_power_m <= %(radius)s
                            AND nearest_power_id IS NOT NULL
                        )
                        OR (
                            distance_to_steel_m >= 0
                            AND distance_to_steel_m <= %(radius)s
                            AND nearest_steel_id IS NOT NULL
                        )
                        OR (
                            distance_to_mining_m >= 0
                            AND distance_to_mining_m <= %(radius)s
                            AND nearest_mining_id IS NOT NULL
                        )
                        OR (
                            distance_to_lng_m >= 0
                            AND distance_to_lng_m <= %(radius)s
                            AND nearest_lng_id IS NOT NULL
                        )
                    )
                ) AS invalid_radius_rows
            FROM thermal.event_context;
            """,
            {"radius": CANDIDATE_RADIUS_M},
        )
        qa = cur.fetchone()

        cur.execute(
            """
            SELECT
                COUNT(*) AS event_count,
                COUNT(*) FILTER (
                    WHERE ec.thermal_event_id IS NOT NULL
                ) AS context_count,
                COUNT(*) FILTER (
                    WHERE ec.thermal_event_id IS NULL
                ) AS missing_context
            FROM thermal.thermal_events te
            LEFT JOIN thermal.event_context ec
              ON ec.thermal_event_id = te.thermal_event_id
            WHERE te.centroid IS NOT NULL;
            """
        )
        reconciliation = cur.fetchone()

        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.event_context ec
            LEFT JOIN thermal.thermal_events te
              ON te.thermal_event_id = ec.thermal_event_id
            WHERE te.thermal_event_id IS NULL;
            """
        )
        orphan_context = cur.fetchone()[0]

    return qa, reconciliation, orphan_context


def main():
    print("=" * 72)
    print("THERMAL EVENT SPATIAL CONTEXT ENRICHMENT")
    print("=" * 72)
    print(f"Database              : {DB_NAME}")
    print(f"Candidate radius (m)  : {CANDIDATE_RADIUS_M}")
    print(f"Ambiguity sigma (m)   : {AMBIGUITY_SIGMA_M}")
    print(f"Version               : {PIPELINE_VERSION}")

    conn = get_connection()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:
        print("\n[1/6] Verifying required database objects...")
        verify_required_objects(conn)
        ensure_context_schema(conn)
        print("Required objects/schema: OK")

        print("\n[2/6] Resolving facility categories...")
        category_ids = get_category_ids(conn)
        for label, code in CATEGORY_CODES.items():
            print(f"{label:14s}: {code} -> {category_ids[code]}")

        print("\n[3/6] Creating audit run/stage...")
        pipeline_run_id = create_audit_run(conn)
        pipeline_stage_id = create_audit_stage(conn, pipeline_run_id)
        print(f"Pipeline run ID   : {pipeline_run_id}")
        print(f"Pipeline stage ID : {pipeline_stage_id}")

        print("\n[4/6] Enriching thermal events...")
        records_read, records_written = build_context(
            conn,
            category_ids,
        )
        print(f"Events with centroid : {records_read}")
        print(f"Context rows         : {records_written}")

        print("\n[5/6] Running QA...")
        qa, reconciliation, orphan_context = run_qa(conn)

        (
            total_context,
            event_ids,
            negative_distances,
            invalid_radius_rows,
            invalid_ambiguity_scores,
        ) = qa

        (
            event_count,
            context_count,
            missing_context,
        ) = reconciliation

        print(f"Context rows                    : {total_context}")
        print(f"Context rows with event ID      : {event_ids}")
        print(f"Negative distances              : {negative_distances}")
        print(f"Invalid-radius rows             : {invalid_radius_rows}")
        print(f"Invalid ambiguity scores        : {invalid_ambiguity_scores}")
        print(f"Events with centroid            : {event_count}")
        print(f"Events with context             : {context_count}")
        print(f"Events missing context          : {missing_context}")
        print(f"Orphan context rows             : {orphan_context}")

        if total_context != event_count:
            raise RuntimeError(
                "Context/event count reconciliation failed."
            )
        if missing_context != 0:
            raise RuntimeError(
                "One or more centroid-bearing thermal events lack context."
            )
        if orphan_context != 0:
            raise RuntimeError(
                "Orphan event_context rows detected."
            )
        if negative_distances != 0:
            raise RuntimeError(
                "Negative spatial distances detected."
            )
        if invalid_radius_rows != 0:
            raise RuntimeError(
                "Spatial-context QA found invalid candidate-distance rows."
            )
        if invalid_ambiguity_scores != 0:
            raise RuntimeError(
                "Spatial-context QA found invalid ambiguity scores."
            )

        update_audit_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            records_read,
            records_written,
        )

        print("\n[6/6] SUCCESS")
        print("Thermal event spatial context completed successfully.")

    except Exception as exc:
        conn.rollback()
        print("\n" + "=" * 72)
        print("THERMAL EVENT SPATIAL CONTEXT FAILED")
        print("=" * 72)
        print(str(exc))

        if pipeline_run_id is not None and pipeline_stage_id is not None:
            update_audit_failure(
                conn,
                pipeline_run_id,
                pipeline_stage_id,
                str(exc),
            )

        sys.exit(1)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
