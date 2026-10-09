import os
import sys
from datetime import datetime, timezone

import psycopg2


DB_NAME = "industrial_thermal_intelligence"

PIPELINE_NAME = "THERMAL_PERSISTENCE_METRICS"
PIPELINE_VERSION = "1.0.0"

# Persistence is calculated around each event centroid.
# This is a spatial-history radius, not an industrial-causality threshold.
HISTORY_RADIUS_M = 1000.0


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


def verify_objects(conn):
    with conn.cursor() as cur:
        checks = [
            (
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema='thermal'
                      AND table_name='thermal_events'
                );
                """,
                "thermal.thermal_events",
            ),
            (
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema='thermal'
                      AND table_name='firms_observations'
                );
                """,
                "thermal.firms_observations",
            ),
            (
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema='thermal'
                      AND table_name='persistence_metrics'
                );
                """,
                "thermal.persistence_metrics",
            ),
        ]

        for sql, object_name in checks:
            cur.execute(sql)
            if not cur.fetchone()[0]:
                raise RuntimeError(f"Required object missing: {object_name}")


def create_audit_run(conn):
    run_id = f"{PIPELINE_NAME}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"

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
                "thermal.thermal_events + thermal.firms_observations",
                (
                    '{"history_radius_m": 1000, '
                    '"windows_days": [1,5,7,30,90], '
                    '"note":"recurrence is computed from observed thermal history; '
                    'coverage outside the retained observation period is not inferred"}'
                ),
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
                "THERMAL_PERSISTENCE_METRICS",
                1,
            ),
        )
        return cur.fetchone()[0]


def finish_success(conn, pipeline_run_id, pipeline_stage_id, records_read, records_written):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET
                status='SUCCESS',
                records_in=%s,
                records_out=%s,
                records_rejected=0
            WHERE pipeline_stage_id=%s;
            """,
            (records_read, records_written, pipeline_stage_id),
        )

        cur.execute(
            """
            UPDATE audit.pipeline_runs
            SET
                status='SUCCESS',
                records_read=%s,
                records_written=%s,
                records_rejected=0
            WHERE pipeline_run_id=%s;
            """,
            (records_read, records_written, pipeline_run_id),
        )

    conn.commit()


def finish_failure(conn, pipeline_run_id, pipeline_stage_id, message):
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET status='FAILED'
                WHERE pipeline_stage_id=%s;
                """,
                (pipeline_stage_id,),
            )
            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET
                    status='FAILED',
                    error_message=%s
                WHERE pipeline_run_id=%s;
                """,
                (str(message)[:4000], pipeline_run_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()


def populate_metrics(conn):
    sql = """
    INSERT INTO thermal.persistence_metrics (
        thermal_event_id,
        detections_1d,
        detections_5d,
        detections_7d,
        detections_30d,
        detections_90d,
        consecutive_days,
        frp_mean,
        frp_stddev,
        recurrence_score,
        calculated_at,
        feature_version
    )
    SELECT
        e.thermal_event_id,

        COUNT(*) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '1 day'
              AND o.acquisition_timestamp <= e.last_detected_at
        )::INTEGER AS detections_1d,

        COUNT(*) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '5 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        )::INTEGER AS detections_5d,

        COUNT(*) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '7 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        )::INTEGER AS detections_7d,

        COUNT(*) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '30 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        )::INTEGER AS detections_30d,

        COUNT(*) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '90 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        )::INTEGER AS detections_90d,

        COALESCE(
            (
                SELECT MAX(streak_length)::INTEGER
                FROM (
                    SELECT
                        COUNT(*) AS streak_length
                    FROM (
                        SELECT
                            active_date,
                            active_date
                            - ROW_NUMBER() OVER (
                                ORDER BY active_date
                              )::INTEGER AS streak_group
                        FROM (
                            SELECT DISTINCT
                                DATE(o2.acquisition_timestamp) AS active_date
                            FROM thermal.firms_observations o2
                            WHERE o2.acquisition_timestamp >=
                                  e.last_detected_at - INTERVAL '30 days'
                              AND o2.acquisition_timestamp <=
                                  e.last_detected_at
                              AND ST_DWithin(
                                  o2.geometry,
                                  e.centroid,
                                  %(radius)s
                              )
                        ) distinct_days
                    ) grouped_days
                    GROUP BY streak_group
                ) streaks
            ),
            0
        ) AS consecutive_days,

        AVG(o.frp) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '30 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        ) AS frp_mean,

        STDDEV_POP(o.frp) FILTER (
            WHERE o.acquisition_timestamp >= e.last_detected_at - INTERVAL '30 days'
              AND o.acquisition_timestamp <= e.last_detected_at
        ) AS frp_stddev,

        LEAST(
            1.0,
            GREATEST(
                0.0,
                (
                    SELECT COUNT(*)
                    FROM (
                        SELECT DISTINCT DATE(o3.acquisition_timestamp)
                        FROM thermal.firms_observations o3
                        WHERE o3.acquisition_timestamp >= e.last_detected_at - INTERVAL '30 days'
                          AND o3.acquisition_timestamp <= e.last_detected_at
                          AND ST_DWithin(
                              o3.geometry,
                              e.centroid,
                              %(radius)s
                          )
                    ) recurrence_days
                )::DOUBLE PRECISION / 30.0
            )
        ) AS recurrence_score,

        CURRENT_TIMESTAMP,
        %(version)s

    FROM thermal.thermal_events e
    LEFT JOIN thermal.firms_observations o
      ON o.acquisition_timestamp IS NOT NULL
     AND o.acquisition_timestamp >= e.last_detected_at - INTERVAL '90 days'
     AND o.acquisition_timestamp <= e.last_detected_at
     AND ST_DWithin(
         o.geometry,
         e.centroid,
         %(radius)s
     )
    WHERE e.centroid IS NOT NULL
    GROUP BY e.thermal_event_id

    ON CONFLICT (thermal_event_id)
    DO UPDATE SET
        detections_1d = EXCLUDED.detections_1d,
        detections_5d = EXCLUDED.detections_5d,
        detections_7d = EXCLUDED.detections_7d,
        detections_30d = EXCLUDED.detections_30d,
        detections_90d = EXCLUDED.detections_90d,
        consecutive_days = EXCLUDED.consecutive_days,
        frp_mean = EXCLUDED.frp_mean,
        frp_stddev = EXCLUDED.frp_stddev,
        recurrence_score = EXCLUDED.recurrence_score,
        calculated_at = EXCLUDED.calculated_at,
        feature_version = EXCLUDED.feature_version;
    """

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.thermal_events
            WHERE centroid IS NOT NULL;
            """
        )
        event_count = cur.fetchone()[0]

        cur.execute(
            sql,
            {
                "radius": HISTORY_RADIUS_M,
                "version": PIPELINE_VERSION,
            },
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.persistence_metrics pm
            JOIN thermal.thermal_events e
              ON e.thermal_event_id = pm.thermal_event_id
            WHERE e.centroid IS NOT NULL;
            """
        )
        metric_count = cur.fetchone()[0]

    conn.commit()
    return event_count, metric_count


def run_qa(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE detections_1d < 0
                       OR detections_5d < 0
                       OR detections_7d < 0
                       OR detections_30d < 0
                       OR detections_90d < 0
                       OR consecutive_days < 0
                ) AS negative_counts,
                COUNT(*) FILTER (
                    WHERE detections_1d > detections_5d
                       OR detections_5d > detections_7d
                       OR detections_7d > detections_30d
                       OR detections_30d > detections_90d
                ) AS non_monotonic_windows,
                COUNT(*) FILTER (
                    WHERE recurrence_score IS NULL
                       OR recurrence_score < 0
                       OR recurrence_score > 1
                ) AS invalid_recurrence,
                COUNT(*) FILTER (
                    WHERE frp_stddev IS NOT NULL
                      AND frp_stddev < 0
                ) AS invalid_frp_stddev,
                COUNT(*) FILTER (
                    WHERE thermal_event_id IS NULL
                ) AS null_event_ids
            FROM thermal.persistence_metrics;
            """
        )
        qa = cur.fetchone()

        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.thermal_events e
            LEFT JOIN thermal.persistence_metrics pm
              ON pm.thermal_event_id = e.thermal_event_id
            WHERE e.centroid IS NOT NULL
              AND pm.persistence_id IS NULL;
            """
        )
        missing_metrics = cur.fetchone()[0]

        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.persistence_metrics pm
            LEFT JOIN thermal.thermal_events e
              ON e.thermal_event_id = pm.thermal_event_id
            WHERE e.thermal_event_id IS NULL;
            """
        )
        orphan_metrics = cur.fetchone()[0]

    return qa, missing_metrics, orphan_metrics


def main():
    print("=" * 72)
    print("STEP 35 — THERMAL PERSISTENCE METRICS")
    print("=" * 72)
    print(f"Database            : {DB_NAME}")
    print(f"History radius (m)  : {HISTORY_RADIUS_M}")
    print("Windows (days)      : 1, 5, 7, 30, 90")
    print(f"Version             : {PIPELINE_VERSION}")

    conn = get_connection()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:
        print("\n[1/6] Verifying required database objects...")
        verify_objects(conn)
        print("Required objects: OK")

        print("\n[2/6] Creating audit run/stage...")
        pipeline_run_id = create_audit_run(conn)
        pipeline_stage_id = create_audit_stage(conn, pipeline_run_id)
        print(f"Pipeline run ID   : {pipeline_run_id}")
        print(f"Pipeline stage ID : {pipeline_stage_id}")

        print("\n[3/6] Populating persistence metrics...")
        event_count, metric_count = populate_metrics(conn)
        print(f"Centroid-bearing events : {event_count}")
        print(f"Persistence rows        : {metric_count}")

        print("\n[4/6] Running QA...")
        (
            qa,
            missing_metrics,
            orphan_metrics,
        ) = run_qa(conn)

        (
            total,
            negative_counts,
            non_monotonic_windows,
            invalid_recurrence,
            invalid_frp_stddev,
            null_event_ids,
        ) = qa

        print(f"Persistence rows            : {total}")
        print(f"Negative metric counts      : {negative_counts}")
        print(f"Non-monotonic windows       : {non_monotonic_windows}")
        print(f"Invalid recurrence scores   : {invalid_recurrence}")
        print(f"Invalid FRP stddev          : {invalid_frp_stddev}")
        print(f"NULL event IDs              : {null_event_ids}")
        print(f"Events missing metrics      : {missing_metrics}")
        print(f"Orphan metric rows          : {orphan_metrics}")

        if metric_count != event_count:
            raise RuntimeError(
                "Persistence metric/event count reconciliation failed."
            )
        if missing_metrics != 0:
            raise RuntimeError(
                "One or more centroid-bearing events lack persistence metrics."
            )
        if orphan_metrics != 0:
            raise RuntimeError(
                "Orphan persistence metric rows detected."
            )
        if negative_counts != 0:
            raise RuntimeError(
                "Negative persistence counts detected."
            )
        if non_monotonic_windows != 0:
            raise RuntimeError(
                "Persistence detection windows are not monotonic."
            )
        if invalid_recurrence != 0:
            raise RuntimeError(
                "Invalid recurrence scores detected."
            )
        if invalid_frp_stddev != 0:
            raise RuntimeError(
                "Invalid FRP standard-deviation values detected."
            )
        if null_event_ids != 0:
            raise RuntimeError(
                "NULL thermal event IDs detected."
            )

        finish_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            event_count,
            metric_count,
        )

        print("\n[5/6] Persistence QA: PASS")
        print("\n[6/6] SUCCESS")
        print("Thermal persistence metrics completed successfully.")

    except Exception as exc:
        conn.rollback()
        print("\n" + "=" * 72)
        print("STEP 35 FAILED")
        print("=" * 72)
        print(str(exc))

        if pipeline_run_id is not None and pipeline_stage_id is not None:
            finish_failure(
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
