import os
import re
import pandas as pd
import psycopg2


INPUT_CSV = r"data\output\firms\fusion\fused_thermal_results.csv"
OUTPUT_CSV = r"data\output\firms\fusion\fused_thermal_results_landcover.csv"
SUMMARY_CSV = r"data\output\firms\fusion\fused_landcover_summary.csv"

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}


def parse_coordinate_id(value: str):
    match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)_(-?\d+(?:\.\d+)?)\s*",
        str(value)
    )
    if not match:
        raise ValueError(f"Invalid coordinate_id: {value}")

    return float(match.group(1)), float(match.group(2))


def india_check(cur, lat: float, lon: float) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM reference.india_boundary b
            WHERE ST_Covers(
                b.geom,
                ST_SetSRID(ST_Point(%s, %s), 4326)
            )
        );
        """,
        (lon, lat),
    )

    row = cur.fetchone()
    return bool(row[0]) if row else False


def lookup_exact(cur, lat: float, lon: float):
    cur.execute(
        """
        SELECT *
        FROM core.get_landcover_at_coordinate(%s, %s);
        """,
        (lat, lon),
    )

    return cur.fetchone()


def lookup_with_edge_resolution(cur, lat: float, lon: float):
    """
    Exact lookup first.

    If the production function reports multiple raster blocks,
    retry at four tiny cardinal offsets to resolve raster-edge
    ambiguity without changing the database function.
    """

    try:
        result = lookup_exact(cur, lat, lon)

        if result is not None:
            return result, "EXACT"

        return None, "NO_DATA"

    except psycopg2.Error as exc:
        message = str(exc)

        if "matched 2 raster blocks" not in message:
            cur.connection.rollback()
            raise

        cur.connection.rollback()

        offsets = [
            (1e-6, 0.0),
            (-1e-6, 0.0),
            (0.0, 1e-6),
            (0.0, -1e-6),
        ]

        for dlat, dlon in offsets:
            test_lat = lat + dlat
            test_lon = lon + dlon

            try:
                result = lookup_exact(cur, test_lat, test_lon)

                if result is not None:
                    return result, "EDGE_RESOLVED"

            except psycopg2.Error:
                cur.connection.rollback()

        return None, "EDGE_NO_DATA"


def main():
    print("=" * 80)
    print("FUSION LAND-COVER ENRICHMENT")
    print("=" * 80)

    # ------------------------------------------------------------------
    # 1. Validate input
    # ------------------------------------------------------------------
    print("\n[1/6] Validating fused input...")

    if not os.path.exists(INPUT_CSV):
        raise FileNotFoundError(f"Input not found: {INPUT_CSV}")

    df = pd.read_csv(INPUT_CSV)

    if "coordinate_id" not in df.columns:
        raise ValueError("Input CSV missing required column: coordinate_id")

    print(f"Input rows            : {len(df)}")
    print(f"Unique coordinate IDs : {df['coordinate_id'].nunique()}")

    # ------------------------------------------------------------------
    # 2. Load unique coordinates
    # ------------------------------------------------------------------
    print("\n[2/6] Loading fused coordinates...")

    coordinate_ids = (
        df["coordinate_id"]
        .dropna()
        .astype(str)
        .drop_duplicates()
        .tolist()
    )

    coordinates = []

    for coordinate_id in coordinate_ids:
        lat, lon = parse_coordinate_id(coordinate_id)
        coordinates.append(
            {
                "coordinate_id": coordinate_id,
                "lookup_latitude": lat,
                "lookup_longitude": lon,
            }
        )

    coords_df = pd.DataFrame(coordinates)

    # ------------------------------------------------------------------
    # 3. Connect to PostGIS
    # ------------------------------------------------------------------
    print("\n[3/6] Connecting to PostGIS...")

    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    # Verify production function exists.
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM pg_proc p
            JOIN pg_namespace n
              ON n.oid = p.pronamespace
            WHERE n.nspname = 'core'
              AND p.proname = 'get_landcover_at_coordinate'
        );
        """
    )

    function_verified = bool(cur.fetchone()[0])

    if not function_verified:
        cur.close()
        conn.close()
        raise RuntimeError(
            "core.get_landcover_at_coordinate() was not found."
        )

    print("Database                  : industrial_thermal_intelligence")
    print("Land-cover lookup function : VERIFIED")

    # ------------------------------------------------------------------
    # 4. Lookup WorldCover
    # ------------------------------------------------------------------
    print("\n[4/6] Looking up WorldCover...")

    lookup_results = []

    exact_count = 0
    edge_resolved_count = 0
    outside_india_count = 0
    worldcover_nodata_count = 0
    error_count = 0

    total = len(coords_df)

    for i, row in enumerate(coords_df.itertuples(index=False), start=1):

        coordinate_id = row.coordinate_id
        lat = row.lookup_latitude
        lon = row.lookup_longitude

        try:
            # ----------------------------------------------------------
            # India boundary classification FIRST.
            # This prevents valid foreign raster pixels from being
            # incorrectly treated as project land-cover.
            # ----------------------------------------------------------
            inside_india = india_check(cur, lat, lon)

            if not inside_india:
                lookup_results.append(
                    {
                        "coordinate_id": coordinate_id,
                        "landcover_class_code": None,
                        "landcover_class_name": None,
                        "landcover_source_name": None,
                        "landcover_source_version": None,
                        "landcover_status": "OUTSIDE_INDIA",
                        "landcover_lookup_method": "INDIA_BOUNDARY",
                    }
                )

                outside_india_count += 1

            else:
                result, method = lookup_with_edge_resolution(cur, lat, lon)

                if result is not None:
                    class_code, class_name, source_name, source_version = result

                    lookup_results.append(
                        {
                            "coordinate_id": coordinate_id,
                            "landcover_class_code": class_code,
                            "landcover_class_name": class_name,
                            "landcover_source_name": source_name,
                            "landcover_source_version": source_version,
                            "landcover_status": "AVAILABLE",
                            "landcover_lookup_method": method,
                        }
                    )

                    if method == "EXACT":
                        exact_count += 1
                    elif method == "EDGE_RESOLVED":
                        edge_resolved_count += 1

                else:
                    lookup_results.append(
                        {
                            "coordinate_id": coordinate_id,
                            "landcover_class_code": None,
                            "landcover_class_name": None,
                            "landcover_source_name": None,
                            "landcover_source_version": None,
                            "landcover_status": "WORLDcover_NODATA",
                            "landcover_lookup_method": method,
                        }
                    )

                    worldcover_nodata_count += 1

        except Exception as exc:
            conn.rollback()
            error_count += 1

            print(
                f"\nERROR at {coordinate_id}: {exc}"
            )

            lookup_results.append(
                {
                    "coordinate_id": coordinate_id,
                    "landcover_class_code": None,
                    "landcover_class_name": None,
                    "landcover_source_name": None,
                    "landcover_source_version": None,
                    "landcover_status": "LOOKUP_ERROR",
                    "landcover_lookup_method": "ERROR",
                }
            )

        if i % 100 == 0 or i == total:
            print(
                f"  Processed {i}/{total} | "
                f"Available={exact_count + edge_resolved_count} | "
                f"OutsideIndia={outside_india_count} | "
                f"NoData={worldcover_nodata_count} | "
                f"Errors={error_count}"
            )

    # ------------------------------------------------------------------
    # 5. Merge land-cover context
    # ------------------------------------------------------------------
    print("\n[5/6] Merging land-cover context...")

    lookup_df = pd.DataFrame(lookup_results)

    enriched = df.merge(
        lookup_df,
        on="coordinate_id",
        how="left",
        validate="many_to_one",
    )

    available_count = (
        enriched["landcover_status"]
        .eq("AVAILABLE")
        .sum()
    )

    coverage = (
        available_count / len(enriched) * 100
        if len(enriched) > 0
        else 0.0
    )

    print(f"Available land-cover : {available_count}")
    print(f"Outside India        : {outside_india_count}")
    print(f"WorldCover NODATA    : {worldcover_nodata_count}")
    print(f"Lookup errors        : {error_count}")
    print(f"Coverage             : {coverage:.2f}%")

    # ------------------------------------------------------------------
    # 6. Save
    # ------------------------------------------------------------------
    print("\n[6/6] Saving enriched output...")

    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)

    enriched.to_csv(
        OUTPUT_CSV,
        index=False,
    )

    status_counts = (
        enriched["landcover_status"]
        .value_counts(dropna=False)
        .rename_axis("landcover_status")
        .reset_index(name="coordinate_count")
    )

    class_counts = (
        enriched["landcover_class_name"]
        .fillna("NONE")
        .value_counts()
        .rename_axis("landcover_class_name")
        .reset_index(name="coordinate_count")
    )

    summary_rows = [
        {
            "metric": "total_fused_rows",
            "value": len(enriched),
        },
        {
            "metric": "unique_coordinates",
            "value": enriched["coordinate_id"].nunique(),
        },
        {
            "metric": "landcover_available",
            "value": int(available_count),
        },
        {
            "metric": "outside_india",
            "value": int(outside_india_count),
        },
        {
            "metric": "worldcover_nodata",
            "value": int(worldcover_nodata_count),
        },
        {
            "metric": "lookup_errors",
            "value": int(error_count),
        },
        {
            "metric": "coverage_percent",
            "value": round(float(coverage), 4),
        },
        {
            "metric": "exact_lookups",
            "value": int(exact_count),
        },
        {
            "metric": "edge_resolved",
            "value": int(edge_resolved_count),
        },
    ]

    summary_df = pd.DataFrame(summary_rows)

    os.makedirs(os.path.dirname(SUMMARY_CSV), exist_ok=True)

    # Write summary metrics followed by status/class distributions.
    with open(SUMMARY_CSV, "w", encoding="utf-8", newline="") as f:
        summary_df.to_csv(f, index=False)

        f.write("\n")
        f.write("LANDCOVER_STATUS_DISTRIBUTION\n")
        status_counts.to_csv(f, index=False)

        f.write("\n")
        f.write("LANDCOVER_CLASS_DISTRIBUTION\n")
        class_counts.to_csv(f, index=False)

    cur.close()
    conn.close()

    print("\n" + "=" * 80)
    print("LAND-COVER ENRICHMENT COMPLETE")
    print("=" * 80)

    print(f"Coordinates enriched : {len(enriched)}")
    print(f"Available            : {available_count}")
    print(f"Outside India        : {outside_india_count}")
    print(f"WorldCover NODATA    : {worldcover_nodata_count}")
    print(f"Lookup errors        : {error_count}")
    print(f"Coverage             : {coverage:.2f}%")

    print("\nOutputs:")
    print(f"  {os.path.abspath(OUTPUT_CSV)}")
    print(f"  {os.path.abspath(SUMMARY_CSV)}")

    print("\nLand-cover status distribution:")
    print(status_counts.to_string(index=False))


if __name__ == "__main__":
    main()
