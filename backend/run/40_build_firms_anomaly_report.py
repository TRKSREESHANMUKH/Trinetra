"""
Final FIRMS Anomaly Report

Combines:
    anomaly inference results
    industrial facility spatial matches

Outputs:
    data/output/firms/anomaly/final_anomaly_report.csv
    data/output/firms/anomaly/final_anomaly_report_summary.csv

This script does not modify database tables or anomaly scoring.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "anomaly"
)

ANOMALY_FILE = (
    OUTPUT_DIR
    / "anomaly_results.csv"
)

MATCH_FILE = (
    OUTPUT_DIR
    / "industry_matches.csv"
)

FINAL_OUTPUT = (
    OUTPUT_DIR
    / "final_anomaly_report.csv"
)

SUMMARY_OUTPUT = (
    OUTPUT_DIR
    / "final_anomaly_report_summary.csv"
)


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "BUILDING FINAL FIRMS ANOMALY REPORT"
    )
    print("=" * 72)

    if not ANOMALY_FILE.exists():
        raise RuntimeError(
            f"Missing anomaly results:\n{ANOMALY_FILE}"
        )

    if not MATCH_FILE.exists():
        raise RuntimeError(
            f"Missing industry matches:\n{MATCH_FILE}"
        )

    anomalies_all = pd.read_csv(
        ANOMALY_FILE
    )

    matches = pd.read_csv(
        MATCH_FILE
    )

    print(
        f"Inference rows : {len(anomalies_all):,}"
    )

    print(
        f"Match rows     : {len(matches):,}"
    )

    anomalies = anomalies_all[
        anomalies_all["status"] == "ANOMALY"
    ].copy()

    if anomalies.empty:
        raise RuntimeError(
            "No ANOMALY records found."
        )

    # ---------------------------------------------------------------
    # Core anomaly fields
    # ---------------------------------------------------------------

    report = anomalies[
        [
            "coordinate_id",
            "latitude_3",
            "longitude_3",
            "status",
            "severity",
            "anomaly_score",
            "dominant_feature",
            "baseline_days",
            "fire_count_current",
            "fire_count_median",
            "fire_count_mad",
            "avg_frp_current",
            "avg_frp_median",
            "avg_frp_mad",
            "max_frp_current",
            "max_frp_median",
            "max_frp_mad",
            "avg_bright_ti4_current",
            "avg_bright_ti4_median",
            "avg_bright_ti4_mad",
            "max_bright_ti4_current",
            "max_bright_ti4_median",
            "max_bright_ti4_mad",
        ]
    ].copy()

    # ---------------------------------------------------------------
    # Primary nearby facility
    # ---------------------------------------------------------------

    if matches.empty:

        primary_match = pd.DataFrame(
            columns=[
                "coordinate_id",
                "primary_facility_id",
                "primary_facility_code",
                "primary_facility_name",
                "primary_facility_level",
                "primary_facility_latitude",
                "primary_facility_longitude",
                "primary_distance_m",
            ]
        )

        facility_count = pd.DataFrame(
            columns=[
                "coordinate_id",
                "nearby_facility_count",
            ]
        )

    else:

        primary_match = (
            matches
            .sort_values(
                [
                    "coordinate_id",
                    "distance_m",
                    "match_rank",
                ]
            )
            .drop_duplicates(
                subset=["coordinate_id"],
                keep="first",
            )
            .rename(
                columns={
                    "facility_id":
                        "primary_facility_id",
                    "facility_code":
                        "primary_facility_code",
                    "facility_name":
                        "primary_facility_name",
                    "facility_level":
                        "primary_facility_level",
                    "facility_latitude":
                        "primary_facility_latitude",
                    "facility_longitude":
                        "primary_facility_longitude",
                    "distance_m":
                        "primary_distance_m",
                }
            )
        )

        primary_match = primary_match[
            [
                "coordinate_id",
                "primary_facility_id",
                "primary_facility_code",
                "primary_facility_name",
                "primary_facility_level",
                "primary_facility_latitude",
                "primary_facility_longitude",
                "primary_distance_m",
            ]
        ]

        facility_count = (
            matches
            .groupby(
                "coordinate_id"
            )
            .size()
            .reset_index(
                name="nearby_facility_count"
            )
        )

    report = report.merge(
        primary_match,
        on="coordinate_id",
        how="left",
    )

    report = report.merge(
        facility_count,
        on="coordinate_id",
        how="left",
    )

    report[
        "nearby_facility_count"
    ] = (
        report["nearby_facility_count"]
        .fillna(0)
        .astype(int)
    )

    report["industry_match_status"] = (
        report["primary_facility_id"]
        .notna()
        .map(
            {
                True: "MATCHED",
                False: "UNMATCHED",
            }
        )
    )

    # ---------------------------------------------------------------
    # Sort
    # ---------------------------------------------------------------

    severity_order = {
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 2,
    }

    report["_severity_order"] = (
        report["severity"]
        .map(severity_order)
        .fillna(99)
    )

    report = (
        report
        .sort_values(
            [
                "_severity_order",
                "anomaly_score",
            ],
            ascending=[
                True,
                False,
            ],
        )
        .drop(
            columns="_severity_order"
        )
        .reset_index(
            drop=True
        )
    )

    # ---------------------------------------------------------------
    # Numeric formatting
    # ---------------------------------------------------------------

    report["anomaly_score"] = pd.to_numeric(
        report["anomaly_score"],
        errors="coerce",
    ).round(4)

    report["primary_distance_m"] = pd.to_numeric(
        report["primary_distance_m"],
        errors="coerce",
    ).round(2)

    # ---------------------------------------------------------------
    # Save
    # ---------------------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    report.to_csv(
        FINAL_OUTPUT,
        index=False,
    )

    # ---------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------

    total = len(report)

    high = int(
        (report["severity"] == "HIGH").sum()
    )

    medium = int(
        (report["severity"] == "MEDIUM").sum()
    )

    low = int(
        (report["severity"] == "LOW").sum()
    )

    matched = int(
        (
            report["industry_match_status"]
            == "MATCHED"
        ).sum()
    )

    unmatched = int(
        (
            report["industry_match_status"]
            == "UNMATCHED"
        ).sum()
    )

    match_rate = (
        matched / total
        if total
        else 0.0
    )

    summary = pd.DataFrame(
        [
            {
                "total_anomalies": total,
                "high_anomalies": high,
                "medium_anomalies": medium,
                "low_anomalies": low,
                "matched_anomalies": matched,
                "unmatched_anomalies": unmatched,
                "industry_match_rate": round(
                    match_rate,
                    6,
                ),
                "industry_match_radius_m": 500,
            }
        ]
    )

    summary.to_csv(
        SUMMARY_OUTPUT,
        index=False,
    )

    # ---------------------------------------------------------------
    # Final log
    # ---------------------------------------------------------------

    print("\n" + "=" * 72)
    print(
        "FINAL REPORT COMPLETE"
    )
    print("=" * 72)

    print(
        f"Inference rows  : {len(anomalies_all):,}"
    )

    print(
        f"Total anomalies  : {total:,}"
    )

    print(
        f"HIGH             : {high:,}"
    )

    print(
        f"MEDIUM           : {medium:,}"
    )

    print(
        f"LOW              : {low:,}"
    )

    print(
        f"Industry matched : {matched:,}"
    )

    print(
        f"Industry unmatched: {unmatched:,}"
    )

    print(
        f"Match rate       : {match_rate:.2%}"
    )

    print(
        f"Final report     : {FINAL_OUTPUT}"
    )

    print(
        f"Summary          : {SUMMARY_OUTPUT}"
    )

    return 0


# =====================================================================
# ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    try:
        raise SystemExit(
            main()
        )

    except Exception as exc:

        print(
            f"\nERROR: {exc}",
            file=sys.stderr,
        )

        raise