# Trinetra

Trinetra is a Smart India Hackathon 2026 prototype for monitoring industrial thermal anomalies. It combines satellite thermal detections with facility and land-cover context, then presents events and alerts through a map and dashboard.

## Run the demo

The API reads a bundled snapshot of the pipeline output. PostgreSQL, a NASA FIRMS key, and the training artifacts are needed only when running the relevant pipeline stages.

Start the API from the repository root with Python 3.11:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-api.txt
python -m uvicorn backend.api.main:app --port 8000
```

Open [API docs](http://localhost:8000/docs), or run `python backend/api/99_validate_api_contract.py` in another terminal to check the dashboard endpoints.

Start the dashboard in a separate terminal with Node.js 22.12 or newer:

```sh
cd frontend
npm ci
npm run dev
```

Vite prints the local dashboard URL. The dashboard uses `http://localhost:8000` by default. Set `VITE_API_URL` in `frontend/.env.local` to use a different API.

## Repository layout

| Path | Contents |
| --- | --- |
| `frontend/` | React dashboard and MapLibre map |
| `backend/api/` | FastAPI routes for the live map, dashboard, alerts, and event details |
| `backend/ingest/`, `transform/`, `load/` | Data acquisition, normalization, and database loading |
| `backend/match/`, `quality/`, `validate/` | Facility matching and data checks |
| `backend/ml/` | Classification, anomaly analysis, and result fusion |
| `backend/run/` | Pipeline entry points |
| `backend/data/` | Input snapshots, intermediate results, and dashboard data |

The refresh runner at `backend/run/50_run_trinetra_refresh.py` runs anomaly analysis, classification, result fusion, and land-cover enrichment. Regenerating the snapshot requires the upstream data and PostGIS setup expected by those scripts. Some model artifacts are stored with Git LFS.
