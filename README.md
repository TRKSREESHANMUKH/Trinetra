# Trinetra

Trinetra maps satellite-detected hotspots across India and helps identify which ones may be linked to industrial activity. The dashboard shows the estimated source, nearby facilities, and the evidence behind each alert.

Built for **Smart India Hackathon 2026**, problem statement **26162** from the National Technical Research Organisation (NTRO). The challenge asked for a way to distinguish industrial fires and persistent heat sources from other detections and display the results on a GIS map.

## From hotspot to map

NASA FIRMS provides the starting point: a location where a satellite detected heat. We clean and deduplicate those observations, then compare recent activity with historical baselines. A classifier estimates the type of source. PostGIS finds nearby industrial facilities, and ESA WorldCover adds context about the surrounding land. The pipeline combines those results into a CSV that FastAPI serves to the React and MapLibre dashboard.

One event in the bundled data had two facilities within the 375 m search radius. The nearest was 347.9 m away. The map can flag the event as potentially industrial and show the distance, while confirming the source would require more evidence. The [pipeline walkthrough](thermal/pipeline/README.md) follows that event through the ETL, PostGIS matching, and fusion code.

## Run the demo locally

The demo uses a bundled FIRMS and WorldCover snapshot. It runs without a PostgreSQL instance, a NASA FIRMS key, or model files. This clone command skips downloading Git LFS model artifacts when Git LFS is installed.

```sh
GIT_LFS_SKIP_SMUDGE=1 git clone --branch repository-cleanup https://github.com/TRKSREESHANMUKH/Trinetra.git
cd Trinetra
```

**1. Start the API** from the repository root with Python 3.11.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r thermal/requirements-api.txt
python -m uvicorn thermal.api.main:app --port 8000
```

Open the [interactive API docs](http://localhost:8000/docs) or run `python thermal/api/check_contract.py` in another terminal to check the health, map, dashboard, and alerts endpoints.

**2. Start the dashboard** in a separate terminal with Node.js 22.12 or newer.

```sh
cd dashboard
npm ci
npm run dev
```

Open the URL printed by Vite. The dashboard connects to `http://localhost:8000` by default. Set `VITE_API_URL` in `dashboard/.env.local` if the API runs elsewhere. Run `npm run build` for a production build or `npm run lint` to check the source.

## Repository map

| Path | Contents |
| --- | --- |
| [`dashboard/`](dashboard/) | React application, interactive map, alerts, and event details |
| [`thermal/api/`](thermal/api/) | FastAPI application, routes, and snapshot loading |
| [`thermal/pipeline/`](thermal/pipeline/) | Ingestion, transformation, loading, facility matching, and validation |
| [`thermal/ml/`](thermal/ml/) | Anomaly detection, source classification, fusion, and enrichment |
| [`thermal/data/`](thermal/data/) | Bundled inputs, intermediate results, and dashboard data |

## Refreshing the snapshot

The orchestration entry point is `python thermal/pipeline/refresh.py`. A full refresh requires the upstream data, a NASA FIRMS key, the PostGIS database and layers expected by the pipeline, and the relevant model artifacts. Some older ingest and loading scripts also require local source paths to be configured.

INSAT-3D/3DR follow-up monitoring is part of the broader project design. The local demo covers the FIRMS and WorldCover workflow.
