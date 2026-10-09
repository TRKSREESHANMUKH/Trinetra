import os
import pandas as pd
import psycopg2

CSV = r"data\output\firms\fusion\fused_thermal_results_landcover.csv"

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "industrial_thermal_intelligence",
    "user": "postgres",
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}

df = pd.read_csv(CSV)

no_data = df[
    df["landcover_class_name"].isna()
    | df["landcover_class_name"].astype(str).isin(["", "nan", "None"])
].copy()

print("=" * 80)
print("WORLD COVER NO-DATA DIAGNOSTIC")
print("=" * 80)

print(f"Total coordinates : {len(df)}")
print(f"Matched           : {len(df) - len(no_data)}")
print(f"NO_DATA           : {len(no_data)}")

print("\nSample NO_DATA coordinates:")
print(no_data[["coordinate_id"]].head(25).to_string(index=False))

print("\n" + "=" * 80)
print("CONNECTING TO POSTGIS")
print("=" * 80)

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()

print("PostGIS connection : SUCCESS")

# -------------------------------------------------------------------------
# 1. Test the WorldCover function directly
# -------------------------------------------------------------------------
print("\n" + "=" * 80)
print("DIRECT WORLDCOVER FUNCTION TEST")
print("=" * 80)

for coord in no_data["coordinate_id"].head(20):
    lat, lon = map(float, coord.split("_"))

    try:
        cur.execute(
            """
            SELECT *
            FROM core.get_landcover_at_coordinate(%s, %s);
            """,
            (lat, lon),
        )

        result = cur.fetchone()
        print(f"{coord:20s} -> {result}")

    except Exception as e:
        conn.rollback()
        print(f"{coord:20s} -> ERROR: {e}")

# -------------------------------------------------------------------------
# 2. Determine whether a raster block exists at NO_DATA coordinates
# -------------------------------------------------------------------------
print("\n" + "=" * 80)
print("RASTER COVERAGE TEST")
print("=" * 80)

sample_with_raster = 0
sample_without_raster = 0

for coord in no_data["coordinate_id"].head(30):
    lat, lon = map(float, coord.split("_"))

    try:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM reference.worldcover_2021
            WHERE ST_Intersects(
                rast,
                ST_SetSRID(ST_Point(%s, %s), 4326)
            );
            """,
            (lon, lat),
        )

        blocks = cur.fetchone()[0]

        if blocks > 0:
            sample_with_raster += 1
        else:
            sample_without_raster += 1

        print(f"{coord:20s} -> raster_blocks={blocks}")

    except Exception as e:
        conn.rollback()
        print(f"{coord:20s} -> ERROR: {e}")

# -------------------------------------------------------------------------
# 3. Full 425-coordinate raster coverage test
# -------------------------------------------------------------------------
print("\n" + "=" * 80)
print("FULL NO-DATA RASTER ANALYSIS")
print("=" * 80)

with_raster = 0
without_raster = 0
errors = 0

for i, coord in enumerate(no_data["coordinate_id"], start=1):
    lat, lon = map(float, coord.split("_"))

    try:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM reference.worldcover_2021
            WHERE ST_Intersects(
                rast,
                ST_SetSRID(ST_Point(%s, %s), 4326)
            );
            """,
            (lon, lat),
        )

        blocks = cur.fetchone()[0]

        if blocks > 0:
            with_raster += 1
        else:
            without_raster += 1

    except Exception:
        conn.rollback()
        errors += 1

    if i % 100 == 0 or i == len(no_data):
        print(
            f"  Processed {i}/{len(no_data)} | "
            f"WithRaster={with_raster} | "
            f"NoRaster={without_raster} | "
            f"Errors={errors}"
        )

cur.close()
conn.close()

print("\n" + "=" * 80)
print("DIAGNOSTIC RESULT")
print("=" * 80)

print(f"Total fused coordinates       : {len(df)}")
print(f"WorldCover matched            : {len(df) - len(no_data)}")
print(f"WorldCover NO_DATA            : {len(no_data)}")
print(f"NO_DATA with raster block     : {with_raster}")
print(f"NO_DATA without raster block  : {without_raster}")
print(f"Query errors                  : {errors}")

if without_raster > with_raster:
    print("\nCONCLUSION:")
    print("Most NO_DATA coordinates have NO WorldCover raster coverage.")
    print("This is expected for locations outside the loaded India WorldCover extent.")

elif with_raster > 0:
    print("\nCONCLUSION:")
    print("Some NO_DATA coordinates have raster coverage.")
    print("Those points require a pixel/NODATA investigation.")

else:
    print("\nCONCLUSION:")
    print("NO_DATA coordinates have no matching WorldCover raster blocks.")

print("\n" + "=" * 80)
print("DIAGNOSTIC COMPLETE")
print("=" * 80)
