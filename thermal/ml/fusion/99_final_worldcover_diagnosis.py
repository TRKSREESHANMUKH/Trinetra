import pandas as pd
import psycopg2
import os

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

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()

inside_india = 0
outside_india = 0
inside_with_raster = 0
inside_without_raster = 0

for coord in no_data["coordinate_id"]:
    lat, lon = map(float, coord.split("_"))

    cur.execute("""
        SELECT EXISTS (
            SELECT 1
            FROM reference.india_boundary b
            WHERE ST_Covers(
                b.geom,
                ST_SetSRID(ST_Point(%s, %s), 4326)
            )
        );
    """, (lon, lat))

    inside = cur.fetchone()[0]

    if inside:
        inside_india += 1
    else:
        outside_india += 1

    if inside:
        cur.execute("""
            SELECT COUNT(*)
            FROM reference.worldcover_2021 r
            WHERE ST_Intersects(
                r.rast,
                ST_SetSRID(ST_Point(%s, %s), 4326)
            )
            AND ST_Value(
                r.rast,
                ST_SetSRID(ST_Point(%s, %s), 4326),
                TRUE
            ) IS NOT NULL;
        """, (lon, lat, lon, lat))

        raster_matches = cur.fetchone()[0]

        if raster_matches > 0:
            inside_with_raster += 1
        else:
            inside_without_raster += 1

cur.close()
conn.close()

print("=" * 80)
print("FINAL WORLDCOVER DIAGNOSIS")
print("=" * 80)
print(f"Total fused coordinates        : {len(df)}")
print(f"WorldCover matched             : {len(df) - len(no_data)}")
print(f"WorldCover NO_DATA             : {len(no_data)}")
print()
print(f"NO_DATA outside India         : {outside_india}")
print(f"NO_DATA inside India          : {inside_india}")
print(f"Inside India with valid raster: {inside_with_raster}")
print(f"Inside India without raster   : {inside_without_raster}")
print("=" * 80)
