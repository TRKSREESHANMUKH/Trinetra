import os
import psycopg2

conn = psycopg2.connect(
    host="localhost",
    port=5432,
    dbname="industrial_thermal_intelligence",
    user="postgres",
    password=os.getenv("POSTGRES_PASSWORD", "")
)

cur = conn.cursor()

cur.execute("""
SELECT pg_get_functiondef(p.oid)
FROM pg_proc AS p
JOIN pg_namespace AS n
    ON n.oid = p.pronamespace
WHERE n.nspname = 'core'
  AND p.proname = 'get_landcover_at_coordinate';
""")

result = cur.fetchone()

print("=" * 80)
print("GET LANDCOVER FUNCTION DEFINITION")
print("=" * 80)

if result:
    print(result[0])
else:
    print("FUNCTION NOT FOUND")

cur.close()
conn.close()
