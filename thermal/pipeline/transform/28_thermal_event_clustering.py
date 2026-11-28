import os
import sys
import json
from datetime import datetime, timezone

import psycopg2


# ============================================================
# STEP 28
# THERMAL EVENT CLUSTERING
#
# Database: industrial_thermal_intelligence
# Source: NASA_FIRMS
#
# Input:
#   thermal.firms_observations
#
# Output:
#   thermal.thermal_events
#   thermal.thermal_event_observations
#
# Clustering rule:
#   spatial radius = 1000 metres
#   temporal gap   = 24 hours
#
# Method:
#   spatiotemporal connected components
#
# IMPORTANT:
#   - No facility matching
#   - No ML
#   - No anomaly detection
#   - No risk scoring
#
# Those are later pipeline stages.
# ============================================================


DB_NAME = "industrial_thermal_intelligence"

SOURCE_NAME = "NASA_FIRMS"

PIPELINE_NAME = "THERMAL_EVENT_CLUSTERING"
PIPELINE_VERSION = "1.0.0"

SPATIAL_RADIUS_M = 1000
TEMPORAL_GAP_HOURS = 24


def fail(message):
    print(f"ERROR: {message}")
    sys.exit(1)


def get_connection():
    password = os.environ.get("POSTGRES_PASSWORD")

    if not password:
        fail(
            "POSTGRES_PASSWORD environment variable is not configured."
        )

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


def verify_required_tables(conn):
    required_tables = [
        "thermal.firms_observations",
        "thermal.thermal_events",
        "thermal.thermal_event_observations",
    ]

    with conn.cursor() as cur:

        for table_name in required_tables:

            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_name = %s
                );
                """,
                (
                    table_name.split(".")[0],
                    table_name.split(".")[1],
                ),
            )

            exists = cur.fetchone()[0]

            if not exists:
                raise RuntimeError(
                    f"Required table does not exist: {table_name}"
                )


def create_audit_run(conn):

    with conn.cursor() as cur:

        run_id = (
            f"THERMAL_CLUSTER_"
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
                "thermal.firms_observations",
                json.dumps(
                    {
                        "source": SOURCE_NAME,
                        "spatial_radius_m": SPATIAL_RADIUS_M,
                        "temporal_gap_hours": TEMPORAL_GAP_HOURS,
                        "method": "CONNECTED_COMPONENTS",
                        "destination": [
                            "thermal.thermal_events",
                            "thermal.thermal_event_observations",
                        ],
                        "facility_matching": False,
                        "ml": False,
                        "anomaly_detection": False,
                        "risk_scoring": False,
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
                'THERMAL_EVENT_CLUSTERING',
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
            SET
                status = 'FAILED'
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
            (
                str(error_message)[:4000],
                pipeline_run_id,
            ),
        )

    conn.commit()


def clear_previous_cluster_result(conn):
    """
    Rebuild the clustering result deterministically.

    Bridge rows must be deleted before events because the bridge
    has a foreign key to thermal.thermal_events.
    """

    with conn.cursor() as cur:

        cur.execute(
            """
            DELETE FROM thermal.thermal_event_observations;
            """
        )

        cur.execute(
            """
            DELETE FROM thermal.thermal_events;
            """
        )

    conn.commit()


def main():

    print("=" * 72)
    print("STEP 28 - THERMAL EVENT CLUSTERING")
    print("=" * 72)
    print(
        f"Spatial radius : {SPATIAL_RADIUS_M} m"
    )
    print(
        f"Temporal gap   : {TEMPORAL_GAP_HOURS} h"
    )
    print(
        "Method         : CONNECTED COMPONENTS"
    )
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

        verify_required_tables(conn)

        # --------------------------------------------------------
        # Audit
        # --------------------------------------------------------

        pipeline_run_id = create_audit_run(conn)

        pipeline_stage_id = create_audit_stage(
            conn,
            pipeline_run_id,
        )

        print(
            f"Pipeline Run ID   : "
            f"{pipeline_run_id}"
        )

        print(
            f"Pipeline Stage ID : "
            f"{pipeline_stage_id}"
        )

        print()

        # --------------------------------------------------------
        # Input count
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT COUNT(*)
                FROM thermal.firms_observations
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            observation_count = cur.fetchone()[0]

        print(
            f"THERMAL observations : "
            f"{observation_count}"
        )

        if observation_count == 0:
            raise RuntimeError(
                "No NASA FIRMS thermal observations available."
            )

        # --------------------------------------------------------
        # Input geometry / timestamp validation
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE geometry IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND NOT ST_IsValid(
                              geometry::geometry
                          )
                    ),
                    COUNT(*) FILTER (
                        WHERE geometry IS NOT NULL
                          AND ST_SRID(
                              geometry::geometry
                          ) <> 4326
                    ),
                    COUNT(*) FILTER (
                        WHERE acquisition_timestamp IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE latitude IS NULL
                           OR longitude IS NULL
                    )
                FROM thermal.firms_observations
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            (
                null_geometry,
                invalid_geometry,
                wrong_srid,
                null_timestamp,
                null_coordinates,
            ) = cur.fetchone()

        print(
            f"NULL geometry          : "
            f"{null_geometry}"
        )

        print(
            f"Invalid geometry       : "
            f"{invalid_geometry}"
        )

        print(
            f"Wrong SRID             : "
            f"{wrong_srid}"
        )

        print(
            f"NULL acquisition time  : "
            f"{null_timestamp}"
        )

        print(
            f"NULL coordinates       : "
            f"{null_coordinates}"
        )

        if null_geometry != 0:
            raise RuntimeError(
                "Thermal observations contain NULL geometry."
            )

        if invalid_geometry != 0:
            raise RuntimeError(
                "Thermal observations contain invalid geometry."
            )

        if wrong_srid != 0:
            raise RuntimeError(
                "Thermal observations contain wrong SRID."
            )

        if null_timestamp != 0:
            raise RuntimeError(
                "Thermal observations contain NULL acquisition timestamp."
            )

        if null_coordinates != 0:
            raise RuntimeError(
                "Thermal observations contain NULL coordinates."
            )

        # --------------------------------------------------------
        # Clean previous clustering result
        # --------------------------------------------------------

        print()
        print("Clearing previous clustering result...")

        clear_previous_cluster_result(conn)

        # --------------------------------------------------------
        # Build observations temp table
        # --------------------------------------------------------

        print(
            "Building spatiotemporal graph..."
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                CREATE TEMP TABLE tmp_cluster_observations
                ON COMMIT DROP
                AS
                SELECT
                    observation_id,
                    acquisition_timestamp,
                    geometry
                FROM thermal.firms_observations
                WHERE source = %s;
                """,
                (SOURCE_NAME,),
            )

            cur.execute(
                """
                CREATE INDEX tmp_cluster_observations_geom_idx
                ON tmp_cluster_observations
                USING GIST (geometry);
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_cluster_observations_id_idx
                ON tmp_cluster_observations(observation_id);
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_cluster_observations_time_idx
                ON tmp_cluster_observations(acquisition_timestamp);
                """
            )

            cur.execute(
                """
                ANALYZE tmp_cluster_observations;
                """
            )

        # --------------------------------------------------------
        # Build undirected spatiotemporal edges.
        #
        # The spatial condition is evaluated using ST_DWithin
        # against geography(Point,4326).
        #
        # The temporal condition is <= 24 hours.
        # --------------------------------------------------------

        print(
            "Creating spatiotemporal edges..."
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                CREATE TEMP TABLE tmp_cluster_edges
                ON COMMIT DROP
                AS
                SELECT
                    a.observation_id AS obs_a,
                    b.observation_id AS obs_b
                FROM tmp_cluster_observations a
                JOIN tmp_cluster_observations b
                  ON a.observation_id < b.observation_id
                 AND ST_DWithin(
                        a.geometry,
                        b.geometry,
                        %s
                     )
                 AND ABS(
                        EXTRACT(
                            EPOCH FROM (
                                a.acquisition_timestamp
                                - b.acquisition_timestamp
                            )
                        )
                     ) <= (%s * 3600.0);
                """,
                (
                    SPATIAL_RADIUS_M,
                    TEMPORAL_GAP_HOURS,
                ),
            )

            cur.execute(
                """
                CREATE INDEX tmp_cluster_edges_a_idx
                ON tmp_cluster_edges(obs_a);
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_cluster_edges_b_idx
                ON tmp_cluster_edges(obs_b);
                """
            )

            cur.execute(
                """
                ANALYZE tmp_cluster_edges;
                """
            )

            cur.execute(
                """
                SELECT COUNT(*)
                FROM tmp_cluster_edges;
                """
            )

            edge_count = cur.fetchone()[0]

        print(
            f"Spatiotemporal edges : "
            f"{edge_count}"
        )

        # --------------------------------------------------------
        # Build connected components.
        #
        # Recursive reachability traverses the undirected graph.
        #
        # Every observation gets one deterministic component_id.
        # --------------------------------------------------------

        print(
            "Calculating connected components..."
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                CREATE TEMP TABLE tmp_event_components
                ON COMMIT DROP
                AS
                WITH RECURSIVE

                undirected_edges AS (

                    SELECT
                        obs_a,
                        obs_b
                    FROM tmp_cluster_edges

                    UNION ALL

                    SELECT
                        obs_b,
                        obs_a
                    FROM tmp_cluster_edges
                ),

                reach(start_node, node) AS (

                    SELECT
                        observation_id,
                        observation_id
                    FROM tmp_cluster_observations

                    UNION

                    SELECT
                        r.start_node,
                        e.obs_b
                    FROM reach r
                    JOIN undirected_edges e
                      ON e.obs_a = r.node
                )

                SELECT
                    node AS observation_id,
                    MIN(start_node) AS component_id
                FROM reach
                GROUP BY node;
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_event_components_obs_idx
                ON tmp_event_components(observation_id);
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_event_components_component_idx
                ON tmp_event_components(component_id);
                """
            )

            cur.execute(
                """
                ANALYZE tmp_event_components;
                """
            )

        # --------------------------------------------------------
        # Create deterministic component ranking.
        #
        # Components are identified by the minimum observation_id
        # reachable within each connected component.
        #
        # Events are inserted in component_id order using a CTE,
        # while capturing the generated thermal_event_id through
        # RETURNING into a temporary mapping table.
        #
        # PostgreSQL does not allow INSERT RETURNING directly into
        # a temporary table with component_id unless the component
        # information is explicitly carried through the inserted
        # source. Therefore we use a deterministic event_rank.
        # --------------------------------------------------------

        print(
            "Creating thermal events..."
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                CREATE TEMP TABLE tmp_component_summary
                ON COMMIT DROP
                AS
                SELECT
                    c.component_id,
                    MIN(o.acquisition_timestamp)
                        AS first_detected_at,
                    MAX(o.acquisition_timestamp)
                        AS last_detected_at,
                    COUNT(*)
                        AS observation_count,
                    MAX(o.frp)
                        AS max_frp,
                    AVG(o.frp)
                        AS mean_frp,
                    ST_Centroid(
                        ST_Collect(
                            o.geometry::geometry
                        )
                    )::geography
                        AS centroid
                FROM tmp_event_components c
                JOIN thermal.firms_observations o
                  ON o.observation_id = c.observation_id
                GROUP BY c.component_id;
                """
            )

            cur.execute(
                """
                CREATE INDEX tmp_component_summary_id_idx
                ON tmp_component_summary(component_id);
                """
            )

            cur.execute(
                """
                CREATE TEMP TABLE tmp_event_rank
                ON COMMIT DROP
                AS
                SELECT
                    component_id,
                    ROW_NUMBER() OVER (
                        ORDER BY
                            first_detected_at,
                            last_detected_at,
                            component_id
                    ) AS event_rank
                FROM tmp_component_summary;
                """
            )

            cur.execute(
                """
                CREATE TEMP TABLE tmp_inserted_event_map (
                    event_rank BIGINT PRIMARY KEY,
                    thermal_event_id BIGINT NOT NULL
                )
                ON COMMIT DROP;
                """
            )

            # Insert events one-by-one only at the EVENT level.
            # This is at most a few hundred rows, unlike doing
            # spatial queries per observation.
            cur.execute(
                """
                SELECT
                    event_rank,
                    component_id
                FROM tmp_event_rank
                ORDER BY event_rank;
                """
            )

            ranked_components = cur.fetchall()

            for event_rank, component_id in ranked_components:

                cur.execute(
                    """
                    SELECT
                        first_detected_at,
                        last_detected_at,
                        centroid,
                        observation_count,
                        max_frp,
                        mean_frp
                    FROM tmp_component_summary
                    WHERE component_id = %s;
                    """,
                    (component_id,),
                )

                (
                    first_detected_at,
                    last_detected_at,
                    centroid,
                    component_observation_count,
                    max_frp,
                    mean_frp,
                ) = cur.fetchone()

                event_status = (
                    "PERSISTENT"
                    if component_observation_count >= 3
                    else "ACTIVE"
                )

                cur.execute(
                    """
                    INSERT INTO thermal.thermal_events (
                        first_detected_at,
                        last_detected_at,
                        centroid,
                        observation_count,
                        max_frp,
                        mean_frp,
                        event_status
                    )
                    VALUES (
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s,
                        %s
                    )
                    RETURNING thermal_event_id;
                    """,
                    (
                        first_detected_at,
                        last_detected_at,
                        centroid,
                        component_observation_count,
                        max_frp,
                        mean_frp,
                        event_status,
                    ),
                )

                thermal_event_id = cur.fetchone()[0]

                cur.execute(
                    """
                    INSERT INTO tmp_inserted_event_map (
                        event_rank,
                        thermal_event_id
                    )
                    VALUES (
                        %s,
                        %s
                    );
                    """,
                    (
                        event_rank,
                        thermal_event_id,
                    ),
                )

        # --------------------------------------------------------
        # Map observations to events.
        # --------------------------------------------------------

        print(
            "Creating observation-to-event links..."
        )

        with conn.cursor() as cur:

            cur.execute(
                """
                INSERT INTO thermal.thermal_event_observations (
                    thermal_event_id,
                    observation_id
                )
                SELECT
                    m.thermal_event_id,
                    c.observation_id
                FROM tmp_event_components c
                JOIN tmp_event_rank r
                  ON r.component_id = c.component_id
                JOIN tmp_inserted_event_map m
                  ON m.event_rank = r.event_rank;
                """
            )

            bridge_rows_inserted = cur.rowcount

        conn.commit()

        # --------------------------------------------------------
        # Final QA
        # --------------------------------------------------------

        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (
                        WHERE observation_count = 1
                    ),
                    COUNT(*) FILTER (
                        WHERE observation_count >= 2
                    ),
                    COUNT(*) FILTER (
                        WHERE observation_count >= 3
                    ),
                    COUNT(*) FILTER (
                        WHERE centroid IS NULL
                    ),
                    COUNT(*) FILTER (
                        WHERE centroid IS NOT NULL
                          AND NOT ST_IsValid(
                              centroid::geometry
                          )
                    ),
                    SUM(observation_count),
                    MAX(observation_count)
                FROM thermal.thermal_events;
                """
            )

            (
                event_count,
                singleton_events,
                multi_events,
                persistent_events,
                null_centroid,
                invalid_centroid,
                summed_observations,
                max_event_size,
            ) = cur.fetchone()

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(DISTINCT observation_id),
                    COUNT(DISTINCT thermal_event_id)
                FROM thermal.thermal_event_observations;
                """
            )

            (
                bridge_rows,
                distinct_observations,
                distinct_events_in_bridge,
            ) = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*)
                FROM thermal.thermal_event_observations teo
                LEFT JOIN thermal.thermal_events te
                  ON te.thermal_event_id =
                     teo.thermal_event_id
                WHERE te.thermal_event_id IS NULL;
                """
            )

            orphan_bridge_rows = cur.fetchone()[0]

            cur.execute(
                """
                SELECT COUNT(*)
                FROM thermal.thermal_event_observations teo
                LEFT JOIN thermal.firms_observations fo
                  ON fo.observation_id =
                     teo.observation_id
                WHERE fo.observation_id IS NULL;
                """
            )

            orphan_observation_rows = cur.fetchone()[0]

        # --------------------------------------------------------
        # Hard QA
        # --------------------------------------------------------

        failures = []

        if event_count == 0:
            failures.append(
                "No thermal events were created."
            )

        if summed_observations != observation_count:
            failures.append(
                "Event observation counts do not reconcile "
                "with thermal.firms_observations."
            )

        if bridge_rows != observation_count:
            failures.append(
                "Event bridge row count does not equal "
                "thermal observation count."
            )

        if distinct_observations != observation_count:
            failures.append(
                "Not every thermal observation has exactly one "
                "event assignment."
            )

        if bridge_rows_inserted != observation_count:
            failures.append(
                "Inserted event bridge rows do not equal "
                "input observation count."
            )

        if orphan_bridge_rows != 0:
            failures.append(
                f"Orphan event bridge rows: "
                f"{orphan_bridge_rows}"
            )

        if orphan_observation_rows != 0:
            failures.append(
                f"Event bridge references missing observations: "
                f"{orphan_observation_rows}"
            )

        if null_centroid != 0:
            failures.append(
                f"Events with NULL centroid: "
                f"{null_centroid}"
            )

        if invalid_centroid != 0:
            failures.append(
                f"Events with invalid centroid: "
                f"{invalid_centroid}"
            )

        if distinct_events_in_bridge != event_count:
            failures.append(
                "Not every thermal event has an observation bridge."
            )

        if failures:

            raise RuntimeError(
                " | ".join(failures)
            )

        # --------------------------------------------------------
        # Final result
        # --------------------------------------------------------

        print()
        print("=" * 72)
        print("STEP 28 RESULT")
        print("=" * 72)

        print(
            f"Observations processed : "
            f"{observation_count}"
        )

        print(
            f"Spatiotemporal edges   : "
            f"{edge_count}"
        )

        print(
            f"Thermal events         : "
            f"{event_count}"
        )

        print(
            f"Singleton events       : "
            f"{singleton_events}"
        )

        print(
            f"Multi-observation      : "
            f"{multi_events}"
        )

        print(
            f"3+ observation events  : "
            f"{persistent_events}"
        )

        print(
            f"Max event size         : "
            f"{max_event_size}"
        )

        print(
            f"Bridge rows            : "
            f"{bridge_rows}"
        )

        print(
            f"Distinct observations  : "
            f"{distinct_observations}"
        )

        print(
            f"NULL centroids         : "
            f"{null_centroid}"
        )

        print(
            f"Invalid centroids      : "
            f"{invalid_centroid}"
        )

        print(
            f"Orphan bridge rows     : "
            f"{orphan_bridge_rows}"
        )

        print(
            f"Orphan observations    : "
            f"{orphan_observation_rows}"
        )

        update_audit_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            observation_count,
            event_count,
            0,
        )

        print()
        print("STEP 28 COMPLETED SUCCESSFULLY.")

    except Exception as exc:

        print()
        print("=" * 72)
        print("STEP 28 FAILED")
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