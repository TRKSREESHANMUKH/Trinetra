# Trinetra

Trinetra is an AI-assisted geospatial prototype for monitoring industrial fires and persistent thermal sources in India. It combines satellite hotspot detections with historical observations, industrial facility records, and land cover, then displays classified events and prioritized alerts on an interactive map.

**Smart India Hackathon 2026 · Problem Statement 26162 · National Technical Research Organisation (NTRO)**

## Problem

A satellite hotspot shows where unusual heat was observed. Identifying its source requires more context. A detection could be an industrial fire, routine heat from an industrial process, agricultural burning, or a wildfire. The challenge calls for both **classification of industrial and other thermal events** and **GIS-based storage and map visualization**.

Trinetra uses PostgreSQL/PostGIS for geospatial processing and facility matching. Its classification pipeline combines model predictions with spatial and historical evidence. A FastAPI service exposes the resulting snapshot to a React and MapLibre dashboard for exploring events, alerts, and the evidence behind a classification.

## How it works

| Stage | Implementation |
| --- | --- |
| Prepare observations | Ingest NASA FIRMS VIIRS data, validate coordinates, normalize observation times, and remove duplicate records. Prepare historical baselines and a recent observation window. |
| Identify unusual activity | Compare recent observations with historical behavior using baseline-based scoring and Isolation Forest. |
| Classify candidate sources | Run XGBoost, LightGBM, and Random Forest inference to estimate the type of thermal source. |
| Add spatial context | Use PostGIS to associate anomalies with nearby industrial facilities. Add ESA WorldCover land-cover context and retain evidence such as the nearest facility distance and candidate count. |
| Publish the results | Fuse the evidence, apply classification rules, and export the event dataset. FastAPI serves the snapshot to the dashboard, which shows map overlays, alert priorities, and event details. |

Facility proximity is evidence of a possible association. Confirming the source of an event requires additional evidence. INSAT-3D/3DR follow-up monitoring is part of the broader project design. The runnable demo uses the checked-in FIRMS-based snapshot with WorldCover enrichment.

## Run the demo locally

The demo reads bundled data and can run without a PostgreSQL instance, a NASA FIRMS key, or the training artifacts. To download the source without fetching Large File Storage artifacts for this demo, run:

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

The [pipeline walkthrough](thermal/pipeline/README.md) traces one event from the source data to the dashboard and explains the ETL, data fusion, and PostGIS work.

## Refreshing the snapshot

The orchestration entry point is `python thermal/pipeline/refresh.py`. A full refresh requires the upstream data, a NASA FIRMS key, the PostGIS database and layers expected by the pipeline, and the relevant model artifacts. Some older ingest and loading scripts also require local source paths to be configured.
