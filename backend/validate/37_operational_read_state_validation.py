import os
import sys
from datetime import datetime, timezone

import psycopg2


DB_NAME = "industrial_thermal_intelligence"
PIPELINE_NAME = "OPERATIONAL_READ_STATE_VALIDATION"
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
                'ops.operational_intelligence_read',
                'RUNNING', 0, 0, 0, %s
            )
            RETURNING pipeline_run_id;
            """,
            (
                run_id,
                PIPELINE_NAME,
                PIPELINE_VERSION,
                '{"purpose":"semantic and reconciliation validation; read-only against operational data"}',
            ),
        )
        run_pk = cur.fetchone()[0]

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
                %s, 'OPERATIONAL_READ_STATE_VALIDATION', 1,
                'RUNNING', 0, 0, 0
            )
            RETURNING pipeline_stage_id;
            """,
            (run_pk,),
        )
        stage_pk = cur.fetchone()[0]

    conn.commit()
    return run_pk, stage_pk


def finish_success(conn, run_pk, stage_pk, records_read):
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
            (records_read, records_read, stage_pk),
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
            (records_read, records_read, run_pk),
        )
    conn.commit()


def finish_failure(conn, run_pk, stage_pk, message):
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE audit.pipeline_stages
                SET status='FAILED'
                WHERE pipeline_stage_id=%s;
                """,
                (stage_pk,),
            )
            cur.execute(
                """
                UPDATE audit.pipeline_runs
                SET status='FAILED',
                    error_message=%s
                WHERE pipeline_run_id=%s;
                """,
                (str(message)[:4000], run_pk),
            )
        conn.commit()
    except Exception:
        conn.rollback()


def validate(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                (SELECT COUNT(*)
                 FROM thermal.thermal_events
                 WHERE centroid IS NOT NULL) AS event_count,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read) AS read_count,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE classifier_status = 'PENDING'
                   AND anomaly_status = 'PENDING') AS ml_pending_count,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE predicted_class IS NOT NULL
                    OR anomaly_score IS NOT NULL) AS populated_ml_values,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE spatial_ambiguity_score IS NOT NULL
                   AND (
                       spatial_ambiguity_score < 0
                       OR spatial_ambiguity_score > 1
                   )) AS invalid_ambiguity,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE distance_to_nearest_m IS NOT NULL
                   AND distance_to_nearest_m < 0) AS negative_nearest_distance,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE distance_to_second_nearest_m IS NOT NULL
                   AND distance_to_second_nearest_m < 0) AS negative_second_distance,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE distance_to_nearest_m IS NOT NULL
                   AND distance_to_second_nearest_m IS NOT NULL
                   AND distance_to_second_nearest_m < distance_to_nearest_m) AS bad_distance_order,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE recurrence_score IS NOT NULL
                   AND (
                       recurrence_score < 0
                       OR recurrence_score > 1
                   )) AS invalid_recurrence,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE detections_1d < 0
                    OR detections_5d < 0
                    OR detections_7d < 0
                    OR detections_30d < 0
                    OR detections_90d < 0
                    OR consecutive_days < 0) AS negative_history,
                (SELECT COUNT(*)
                 FROM ops.operational_intelligence_read
                 WHERE detections_1d > detections_5d
                    OR detections_5d > detections_7d
                    OR detections_7d > detections_30d
                    OR detections_30d > detections_90d) AS non_monotonic_history
            """
        )
        summary = cur.fetchone()

        (
            event_count,
            read_count,
            ml_pending_count,
            populated_ml_values,
            invalid_ambiguity,
            negative_nearest_distance,
            negative_second_distance,
            bad_distance_order,
            invalid_recurrence,
            negative_history,
            non_monotonic_history,
        ) = summary

        cur.execute(
            """
            SELECT
                COUNT(*) AS rows_with_category,
                COUNT(*) FILTER (
                    WHERE industrial_area_indicator IS TRUE
                ) AS industrial_area_rows,
                COUNT(*) FILTER (
                    WHERE landcover_class IS NOT NULL
                ) AS landcover_rows,
                COUNT(*) FILTER (
                    WHERE nearest_facility_id IS NOT NULL
                ) AS nearest_facility_rows,
                COUNT(*) FILTER (
                    WHERE second_nearest_facility_id IS NOT NULL
                ) AS second_nearest_rows,
                COUNT(*) FILTER (
                    WHERE nearest_facility_id IS NOT NULL
                      AND distance_to_nearest_m IS NULL
                ) AS nearest_without_distance
            FROM ops.operational_intelligence_read;
            """
        )
        coverage = cur.fetchone()

        cur.execute(
            """
            SELECT
                c.category_code,
                COUNT(*) AS event_count
            FROM ops.operational_intelligence_read r
            JOIN core.facility_categories c
              ON c.category_id = r.nearest_category_id
            GROUP BY c.category_code
            ORDER BY c.category_code;
            """
        )
        categories = cur.fetchall()

        cur.execute(
            """
            SELECT
                landcover_class,
                COUNT(*) AS event_count
            FROM ops.operational_intelligence_read
            WHERE landcover_class IS NOT NULL
            GROUP BY landcover_class
            ORDER BY event_count DESC, landcover_class;
            """
        )
        landcovers = cur.fetchall()

        cur.execute(
            """
            SELECT
                risk_level,
                COUNT(*) AS event_count
            FROM ops.operational_intelligence_read
            GROUP BY risk_level
            ORDER BY risk_level NULLS FIRST;
            """
        )
        risk_rows = cur.fetchall()

        cur.execute(
            """
            SELECT
                COUNT(*)
            FROM ops.operational_intelligence_read r
            LEFT JOIN thermal.thermal_events e
              ON e.thermal_event_id = r.thermal_event_id
            WHERE e.thermal_event_id IS NULL;
            """
        )
        orphan_read = cur.fetchone()[0]

        cur.execute(
            """
            SELECT
                COUNT(*)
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
            SELECT
                COUNT(*)
            FROM ops.operational_intelligence_read
            WHERE centroid IS NOT NULL
              AND ST_SRID(centroid::geometry) <> 4326;
            """
        )
        wrong_srid = cur.fetchone()[0]

        cur.execute(
            """
            SELECT
                COUNT(*)
            FROM ops.operational_intelligence_read
            WHERE centroid IS NOT NULL
              AND NOT ST_IsValid(centroid::geometry);
            """
        )
        invalid_centroid = cur.fetchone()[0]

        cur.execute(
            """
            SELECT
                thermal_event_id,
                last_detected_at,
                observation_count,
                max_frp,
                predicted_class,
                anomaly_score,
                landcover_class,
                nearest_facility_id,
                nearest_category_id,
                distance_to_nearest_m,
                recurrence_score
            FROM ops.operational_intelligence_read
            ORDER BY last_detected_at DESC, thermal_event_id DESC
            LIMIT 5;
            """
        )
        samples = cur.fetchall()

    return {
        "summary": summary,
        "coverage": coverage,
        "categories": categories,
        "landcovers": landcovers,
        "risk_rows": risk_rows,
        "orphan_read": orphan_read,
        "missing_read": missing_read,
        "wrong_srid": wrong_srid,
        "invalid_centroid": invalid_centroid,
        "samples": samples,
    }


def main():
    print("=" * 72)
    print("STEP 37 — OPERATIONAL READ STATE VALIDATION")
    print("=" * 72)
    print(f"Database : {DB_NAME}")
    print(f"Version  : {PIPELINE_VERSION}")
    print("Mode     : READ-ONLY VALIDATION")

    conn = get_connection()

    run_pk = None
    stage_pk = None

    try:
        run_pk, stage_pk = create_audit_run(conn)

        print("\n[1/5] Running structural/reconciliation checks...")
        result = validate(conn)

        (
            event_count,
            read_count,
            ml_pending_count,
            populated_ml_values,
            invalid_ambiguity,
            negative_nearest_distance,
            negative_second_distance,
            bad_distance_order,
            invalid_recurrence,
            negative_history,
            non_monotonic_history,
        ) = result["summary"]

        (
            rows_with_category,
            industrial_area_rows,
            landcover_rows,
            nearest_facility_rows,
            second_nearest_rows,
            nearest_without_distance,
        ) = result["coverage"]

        print(f"Thermal events with centroid     : {event_count}")
        print(f"Operational read rows            : {read_count}")
        print(f"ML pending rows                  : {ml_pending_count}")
        print(f"Rows with ML values              : {populated_ml_values}")
        print(f"Missing operational rows         : {result['missing_read']}")
        print(f"Orphan operational rows          : {result['orphan_read']}")
        print(f"Wrong centroid SRID              : {result['wrong_srid']}")
        print(f"Invalid centroids                : {result['invalid_centroid']}")

        print("\n[2/5] Spatial/temporal semantic checks...")
        print(f"Invalid ambiguity scores         : {invalid_ambiguity}")
        print(f"Negative nearest distances       : {negative_nearest_distance}")
        print(f"Negative second distances        : {negative_second_distance}")
        print(f"Bad D1/D2 ordering               : {bad_distance_order}")
        print(f"Invalid recurrence scores        : {invalid_recurrence}")
        print(f"Negative history counts          : {negative_history}")
        print(f"Non-monotonic history windows    : {non_monotonic_history}")

        print("\n[3/5] Context coverage...")
        print(f"Rows with nearest category       : {rows_with_category}")
        print(f"Rows marked industrial area      : {industrial_area_rows}")
        print(f"Rows with land cover             : {landcover_rows}")
        print(f"Rows with nearest facility       : {nearest_facility_rows}")
        print(f"Rows with second-nearest facility: {second_nearest_rows}")
        print(f"Nearest facility missing distance: {nearest_without_distance}")

        print("\nCategory distribution:")
        for code, count in result["categories"]:
            print(f"  {code:20s} {count}")

        print("\nLand-cover distribution:")
        for landcover, count in result["landcovers"]:
            print(f"  {landcover:24s} {count}")

        print("\nRisk-level distribution:")
        for risk, count in result["risk_rows"]:
            label = "NULL" if risk is None else risk
            print(f"  {label:12s} {count}")

        print("\n[4/5] Latest sample records...")
        for row in result["samples"]:
            print(row)

        problems = []

        if event_count != read_count:
            problems.append("thermal event/read-state count mismatch")
        if result["missing_read"] != 0:
            problems.append("events missing operational rows")
        if result["orphan_read"] != 0:
            problems.append("orphan operational rows")
        if result["wrong_srid"] != 0:
            problems.append("wrong centroid SRID")
        if result["invalid_centroid"] != 0:
            problems.append("invalid centroid geometry")
        if invalid_ambiguity != 0:
            problems.append("invalid ambiguity scores")
        if negative_nearest_distance != 0:
            problems.append("negative nearest distances")
        if negative_second_distance != 0:
            problems.append("negative second-nearest distances")
        if bad_distance_order != 0:
            problems.append("D2 is less than D1")
        if invalid_recurrence != 0:
            problems.append("invalid recurrence scores")
        if negative_history != 0:
            problems.append("negative history counts")
        if non_monotonic_history != 0:
            problems.append("non-monotonic history windows")
        if nearest_without_distance != 0:
            problems.append("nearest facility exists without distance")

        # Before ML integration, ML values should not already be populated.
        if populated_ml_values != 0:
            problems.append(
                "ML values are populated before external model integration"
            )

        if problems:
            raise RuntimeError("; ".join(problems))

        print("\n[5/5] FINAL RESULT")
        finish_success(conn, run_pk, stage_pk, read_count)

        print("OPERATIONAL READ STATE VALIDATION: PASS")
        print(f"Audit pipeline run ID : {run_pk}")
        print(f"Audit pipeline stage ID: {stage_pk}")

    except Exception as exc:
        conn.rollback()
        print("\n" + "=" * 72)
        print("STEP 37 FAILED")
        print("=" * 72)
        print(str(exc))

        if run_pk is not None and stage_pk is not None:
            finish_failure(conn, run_pk, stage_pk, str(exc))

        sys.exit(1)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
