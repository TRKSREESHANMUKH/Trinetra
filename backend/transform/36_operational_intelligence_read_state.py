import os
import sys
from datetime import datetime, timezone

import psycopg2


DB_NAME = "industrial_thermal_intelligence"

PIPELINE_NAME = "OPERATIONAL_INTELLIGENCE_READ_STATE"
PIPELINE_VERSION = "1.0.0"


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
    required = [
        ("thermal", "thermal_events"),
        ("thermal", "event_context"),
        ("thermal", "persistence_metrics"),
    ]

    with conn.cursor() as cur:
        for schema_name, table_name in required:
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_name = %s
                );
                """,
                (schema_name, table_name),
            )
            if not cur.fetchone()[0]:
                raise RuntimeError(
                    f"Required object missing: {schema_name}.{table_name}"
                )


def ensure_operational_table(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS ops.operational_intelligence_read (
                operational_event_id        BIGSERIAL PRIMARY KEY,
                thermal_event_id            BIGINT NOT NULL UNIQUE
                    REFERENCES thermal.thermal_events(thermal_event_id),

                first_detected_at           TIMESTAMPTZ NOT NULL,
                last_detected_at            TIMESTAMPTZ NOT NULL,
                event_status                TEXT NOT NULL,
                observation_count           INTEGER NOT NULL,
                max_frp                     DOUBLE PRECISION,
                mean_frp                    DOUBLE PRECISION,
                centroid                    geography(Point,4326),

                nearest_facility_id         BIGINT
                    REFERENCES core.facilities(facility_id),
                nearest_category_id         SMALLINT
                    REFERENCES core.facility_categories(category_id),
                distance_to_nearest_m       DOUBLE PRECISION,

                second_nearest_facility_id  BIGINT
                    REFERENCES core.facilities(facility_id),
                second_nearest_category_id  SMALLINT
                    REFERENCES core.facility_categories(category_id),
                distance_to_second_nearest_m DOUBLE PRECISION,
                spatial_ambiguity_score     DOUBLE PRECISION,
                spatial_relation            TEXT,

                nearest_refinery_id         BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_refinery_m      DOUBLE PRECISION,
                nearest_petrochemical_id    BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_petrochemical_m DOUBLE PRECISION,
                nearest_power_id            BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_power_m         DOUBLE PRECISION,
                nearest_steel_id            BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_steel_m         DOUBLE PRECISION,
                nearest_mining_id           BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_mining_m        DOUBLE PRECISION,
                nearest_lng_id              BIGINT
                    REFERENCES core.facilities(facility_id),
                distance_to_lng_m           DOUBLE PRECISION,

                inside_refinery             BOOLEAN,
                inside_petrochemical        BOOLEAN,
                inside_power_plant          BOOLEAN,
                inside_steel_plant          BOOLEAN,
                inside_mining_lease         BOOLEAN,
                inside_lng_terminal         BOOLEAN,

                landcover_class             TEXT,
                industrial_area_indicator   BOOLEAN,

                detections_1d               INTEGER NOT NULL DEFAULT 0,
                detections_5d               INTEGER NOT NULL DEFAULT 0,
                detections_7d               INTEGER NOT NULL DEFAULT 0,
                detections_30d              INTEGER NOT NULL DEFAULT 0,
                detections_90d              INTEGER NOT NULL DEFAULT 0,
                consecutive_days             INTEGER NOT NULL DEFAULT 0,
                frp_history_mean            DOUBLE PRECISION,
                frp_history_stddev          DOUBLE PRECISION,
                recurrence_score            DOUBLE PRECISION,

                classifier_status           TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (classifier_status IN ('PENDING','AVAILABLE','FAILED')),
                predicted_class             TEXT,
                classification_confidence   DOUBLE PRECISION,
                classification_probabilities JSONB,

                anomaly_status              TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (anomaly_status IN ('PENDING','AVAILABLE','FAILED')),
                anomaly_flag                BOOLEAN,
                anomaly_score               DOUBLE PRECISION,
                anomaly_level               TEXT,

                risk_level                  TEXT
                    CHECK (risk_level IS NULL OR
                           risk_level IN ('LOW','MODERATE','HIGH','CRITICAL','REVIEW')),
                risk_reasons                JSONB,

                model_integration_version   TEXT,
                generated_at                TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                read_state_version          TEXT NOT NULL
            );
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_time
            ON ops.operational_intelligence_read(last_detected_at);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_centroid
            ON ops.operational_intelligence_read USING GIST(centroid);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_facility
            ON ops.operational_intelligence_read(nearest_facility_id);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_category
            ON ops.operational_intelligence_read(nearest_category_id);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_risk
            ON ops.operational_intelligence_read(risk_level);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_anomaly
            ON ops.operational_intelligence_read(anomaly_flag);
            """
        )

        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_operational_read_classifier
            ON ops.operational_intelligence_read(predicted_class);
            """
        )

    conn.commit()


def populate_operational_read(conn):
    sql = """
    INSERT INTO ops.operational_intelligence_read (
        thermal_event_id,
        first_detected_at,
        last_detected_at,
        event_status,
        observation_count,
        max_frp,
        mean_frp,
        centroid,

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

        detections_1d,
        detections_5d,
        detections_7d,
        detections_30d,
        detections_90d,
        consecutive_days,
        frp_history_mean,
        frp_history_stddev,
        recurrence_score,

        classifier_status,
        anomaly_status,
        risk_level,
        risk_reasons,

        model_integration_version,
        generated_at,
        read_state_version
    )
    SELECT
        e.thermal_event_id,
        e.first_detected_at,
        e.last_detected_at,
        e.event_status,
        e.observation_count,
        e.max_frp,
        e.mean_frp,
        e.centroid,

        c.nearest_facility_id,
        c.nearest_category_id,
        c.distance_to_nearest_m,
        c.second_nearest_facility_id,
        c.second_nearest_category_id,
        c.distance_to_second_nearest_m,
        c.spatial_ambiguity_score,
        c.spatial_relation,

        c.nearest_refinery_id,
        c.distance_to_refinery_m,
        c.nearest_petrochemical_id,
        c.distance_to_petrochemical_m,
        c.nearest_power_id,
        c.distance_to_power_m,
        c.nearest_steel_id,
        c.distance_to_steel_m,
        c.nearest_mining_id,
        c.distance_to_mining_m,
        c.nearest_lng_id,
        c.distance_to_lng_m,

        c.inside_refinery,
        c.inside_petrochemical,
        c.inside_power_plant,
        c.inside_steel_plant,
        c.inside_mining_lease,
        c.inside_lng_terminal,

        c.landcover_class,
        c.industrial_area_indicator,

        p.detections_1d,
        p.detections_5d,
        p.detections_7d,
        p.detections_30d,
        p.detections_90d,
        p.consecutive_days,
        p.frp_mean,
        p.frp_stddev,
        p.recurrence_score,

        'PENDING',
        'PENDING',
        NULL,
        NULL,

        NULL,
        CURRENT_TIMESTAMP,
        %(version)s

    FROM thermal.thermal_events e
    JOIN thermal.event_context c
      ON c.thermal_event_id = e.thermal_event_id
    LEFT JOIN thermal.persistence_metrics p
      ON p.thermal_event_id = e.thermal_event_id
    WHERE e.centroid IS NOT NULL

    ON CONFLICT (thermal_event_id)
    DO UPDATE SET
        first_detected_at = EXCLUDED.first_detected_at,
        last_detected_at = EXCLUDED.last_detected_at,
        event_status = EXCLUDED.event_status,
        observation_count = EXCLUDED.observation_count,
        max_frp = EXCLUDED.max_frp,
        mean_frp = EXCLUDED.mean_frp,
        centroid = EXCLUDED.centroid,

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

        detections_1d = EXCLUDED.detections_1d,
        detections_5d = EXCLUDED.detections_5d,
        detections_7d = EXCLUDED.detections_7d,
        detections_30d = EXCLUDED.detections_30d,
        detections_90d = EXCLUDED.detections_90d,
        consecutive_days = EXCLUDED.consecutive_days,
        frp_history_mean = EXCLUDED.frp_history_mean,
        frp_history_stddev = EXCLUDED.frp_history_stddev,
        recurrence_score = EXCLUDED.recurrence_score,

        -- ML results are deliberately not overwritten here.
        generated_at = EXCLUDED.generated_at,
        read_state_version = EXCLUDED.read_state_version;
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
            {"version": PIPELINE_VERSION},
        )

        cur.execute(
            """
            SELECT COUNT(*)
            FROM ops.operational_intelligence_read;
            """
        )
        read_count = cur.fetchone()[0]

    conn.commit()
    return event_count, read_count


def run_qa(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE thermal_event_id IS NULL
                ) AS null_event_ids,
                COUNT(*) FILTER (
                    WHERE predicted_class IS NOT NULL
                      AND classifier_status <> 'AVAILABLE'
                ) AS invalid_classifier_state,
                COUNT(*) FILTER (
                    WHERE anomaly_score IS NOT NULL
                      AND anomaly_status <> 'AVAILABLE'
                ) AS invalid_anomaly_state,
                COUNT(*) FILTER (
                    WHERE classification_confidence IS NOT NULL
                      AND (
                          classification_confidence < 0
                          OR classification_confidence > 1
                      )
                ) AS invalid_confidence,
                COUNT(*) FILTER (
                    WHERE anomaly_score IS NOT NULL
                      AND (
                          anomaly_score < 0
                          OR anomaly_score > 1
                      )
                ) AS invalid_anomaly_score,
                COUNT(*) FILTER (
                    WHERE spatial_ambiguity_score IS NOT NULL
                      AND (
                          spatial_ambiguity_score < 0
                          OR spatial_ambiguity_score > 1
                      )
                ) AS invalid_ambiguity
            FROM ops.operational_intelligence_read;
            """
        )
        qa = cur.fetchone()

        cur.execute(
            """
            SELECT COUNT(*)
            FROM thermal.thermal_events e
            LEFT JOIN ops.operational_intelligence_read r
              ON r.thermal_event_id = e.thermal_event_id
            WHERE e.centroid IS NOT NULL
              AND r.operational_event_id IS NULL;
            """
        )
        missing_read = cur.fetchone()[0]

        cur.execute(
            """
            SELECT COUNT(*)
            FROM ops.operational_intelligence_read r
            LEFT JOIN thermal.thermal_events e
              ON e.thermal_event_id = r.thermal_event_id
            WHERE e.thermal_event_id IS NULL;
            """
        )
        orphan_read = cur.fetchone()[0]

    return qa, missing_read, orphan_read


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
                %s, %s, %s,
                'thermal.thermal_events + thermal.event_context + thermal.persistence_metrics',
                'RUNNING', 0, 0, 0, %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                (
                    '{"note":"read state only; ML predictions remain pending until '
                    'external model integration"}'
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
            VALUES (
                %s, 'OPERATIONAL_READ_STATE', 1,
                'RUNNING', 0, 0, 0
            )
            RETURNING pipeline_stage_id;
            """,
            (pipeline_run_id,),
        )
        return cur.fetchone()[0]


def finish_success(conn, pipeline_run_id, pipeline_stage_id, records_read, records_written):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audit.pipeline_stages
            SET status='SUCCESS',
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
            SET status='SUCCESS',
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
                SET status='FAILED',
                    error_message=%s
                WHERE pipeline_run_id=%s;
                """,
                (str(message)[:4000], pipeline_run_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()


def main():
    print("=" * 72)
    print("STEP 36 — OPERATIONAL INTELLIGENCE READ STATE")
    print("=" * 72)
    print(f"Database : {DB_NAME}")
    print(f"Version  : {PIPELINE_VERSION}")
    print("ML input : external/separate integration; not executed here")

    conn = get_connection()

    pipeline_run_id = None
    pipeline_stage_id = None

    try:
        print("\n[1/6] Verifying required database objects...")
        verify_objects(conn)
        print("Required objects: OK")

        print("\n[2/6] Creating operational read-state table/indexes...")
        ensure_operational_table(conn)
        print("Operational read-state schema: OK")

        print("\n[3/6] Creating audit run/stage...")
        pipeline_run_id = create_audit_run(conn)
        pipeline_stage_id = create_audit_stage(conn, pipeline_run_id)
        print(f"Pipeline run ID   : {pipeline_run_id}")
        print(f"Pipeline stage ID : {pipeline_stage_id}")

        print("\n[4/6] Building operational read state...")
        event_count, read_count = populate_operational_read(conn)
        print(f"Centroid-bearing events : {event_count}")
        print(f"Operational rows        : {read_count}")

        print("\n[5/6] Running QA...")
        qa, missing_read, orphan_read = run_qa(conn)

        (
            total,
            null_event_ids,
            invalid_classifier_state,
            invalid_anomaly_state,
            invalid_confidence,
            invalid_anomaly_score,
            invalid_ambiguity,
        ) = qa

        print(f"Operational rows             : {total}")
        print(f"NULL event IDs               : {null_event_ids}")
        print(f"Invalid classifier states    : {invalid_classifier_state}")
        print(f"Invalid anomaly states       : {invalid_anomaly_state}")
        print(f"Invalid classification conf. : {invalid_confidence}")
        print(f"Invalid anomaly scores       : {invalid_anomaly_score}")
        print(f"Invalid ambiguity scores     : {invalid_ambiguity}")
        print(f"Events missing read state    : {missing_read}")
        print(f"Orphan read rows             : {orphan_read}")

        if total != event_count:
            raise RuntimeError(
                "Operational read-state/event count mismatch."
            )
        if missing_read != 0:
            raise RuntimeError(
                "One or more centroid-bearing events lack an operational row."
            )
        if orphan_read != 0:
            raise RuntimeError("Orphan operational read rows detected.")
        if null_event_ids != 0:
            raise RuntimeError("NULL thermal event IDs detected.")
        if invalid_classifier_state != 0:
            raise RuntimeError("Invalid classifier integration states detected.")
        if invalid_anomaly_state != 0:
            raise RuntimeError("Invalid anomaly integration states detected.")
        if invalid_confidence != 0:
            raise RuntimeError("Invalid classification confidence values detected.")
        if invalid_anomaly_score != 0:
            raise RuntimeError("Invalid anomaly score values detected.")
        if invalid_ambiguity != 0:
            raise RuntimeError("Invalid spatial ambiguity values detected.")

        finish_success(
            conn,
            pipeline_run_id,
            pipeline_stage_id,
            event_count,
            read_count,
        )

        print("\n[6/6] SUCCESS")
        print("Operational intelligence read state completed successfully.")

    except Exception as exc:
        conn.rollback()
        print("\n" + "=" * 72)
        print("STEP 36 FAILED")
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
