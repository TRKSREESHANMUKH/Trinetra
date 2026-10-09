import json
import urllib.request

BASE = "http://127.0.0.1:8000"

ENDPOINTS = [
    ("/api/health", "health"),
    ("/api/v1/livemap/", "livemap"),
    ("/api/v1/dashboard/", "dashboard"),
    ("/api/v1/alerts", "alerts"),
]

def get_json(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as response:
        return response.status, json.loads(
            response.read().decode("utf-8")
        )

print("=" * 80)
print("TRINETRA API CONTRACT VALIDATION")
print("=" * 80)

results = {}

for path, name in ENDPOINTS:
    status, data = get_json(path)
    results[name] = data

    print(f"\n{name.upper()}")
    print(f"HTTP status : {status}")
    print("Top-level keys:", list(data.keys()))

live = results["livemap"]

print("\n" + "-" * 80)
print("LIVE MAP VALIDATION")
print("-" * 80)

print("Hotspot count:", live.get("hotspot_count"))

required_map_keys = {
    "map",
    "last_updated",
    "hotspot_count",
    "hotspots",
}

print(
    "Required top-level keys:",
    required_map_keys.issubset(live.keys()),
)

if live.get("hotspots"):
    h = live["hotspots"][0]

    print("First hotspot keys:")
    print(list(h.keys()))

    print("First hotspot:")
    print(json.dumps(h, indent=2))

dash = results["dashboard"]

print("\n" + "-" * 80)
print("DASHBOARD VALIDATION")
print("-" * 80)

print(
    "KPI keys:",
    list(dash.get("kpis", {}).keys()),
)

print(
    "Classification keys:",
    list(
        dash.get(
            "classification_breakdown",
            {},
        ).keys()
    ),
)

print(
    "Trend points:",
    len(
        dash.get(
            "trend",
            [],
        )
    ),
)

print(
    "Top alerts:",
    len(
        dash.get(
            "top_alerts",
            [],
        )
    ),
)

alerts = results["alerts"]

print("\n" + "-" * 80)
print("ALERTS VALIDATION")
print("-" * 80)

print(
    "Alert count:",
    len(
        alerts.get(
            "alerts",
            [],
        )
    ),
)

print(
    "Pagination:",
    alerts.get("pagination")
)

if alerts.get("alerts"):
    print("First alert:")
    print(
        json.dumps(
            alerts["alerts"][0],
            indent=2,
        )
    )

if live.get("hotspots"):

    event_id = live["hotspots"][0]["event_id"]

    status, event = get_json(
        f"/api/v1/events/{event_id}"
    )

    print("\n" + "-" * 80)
    print("EVENT VALIDATION")
    print("-" * 80)

    print(
        "Event ID:",
        event_id,
    )

    print(
        "HTTP status:",
        status,
    )

    print(
        "Top-level keys:",
        list(event.keys()),
    )

    required_event_sections = {
        "event_id",
        "status",
        "location",
        "observed_at",
        "thermal",
        "classification",
        "anomaly",
        "risk",
        "explainability",
    }

    print(
        "Required event sections:",
        required_event_sections.issubset(
            event.keys()
        ),
    )

    print(
        json.dumps(
            event,
            indent=2,
        )
    )

print("\n" + "=" * 80)
print("CONTRACT VALIDATION COMPLETE")
print("=" * 80)
