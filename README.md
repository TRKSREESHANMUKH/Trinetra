# Trinetra

Trinetra is a Smart India Hackathon 2026 prototype for monitoring industrial thermal anomalies. It combines satellite thermal detections with facility and land-cover context, then presents events and alerts through a map and dashboard.

## Run the demo

The API reads a bundled snapshot of the pipeline output. PostgreSQL, a NASA FIRMS key, and the training artifacts are needed only when running the relevant pipeline stages.

Start the API from the repository root with Python 3.11:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r thermal/requirements-api.txt
python -m uvicorn thermal.api.main:app --port 8000
```

Open [API docs](http://localhost:8000/docs), or run `python thermal/api/check_contract.py` in another terminal to check the dashboard endpoints.

Start the dashboard in a separate terminal with Node.js 22.12 or newer:

```sh
cd dashboard
npm ci
npm run dev
```

Vite prints the local dashboard URL. The dashboard uses `http://localhost:8000` by default. Set `VITE_API_URL` in `dashboard/.env.local` to use a different API.

For the ETL, PostGIS matching, and fusion behind one dashboard event, see [the pipeline walkthrough](thermal/pipeline/README.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `dashboard/` | React dashboard and MapLibre map |
| `thermal/api/` | FastAPI app, route modules, and the file-backed data repository |
| `thermal/pipeline/` | Ingestion, transformation, PostGIS loading, facility matching, and validation |
| `thermal/ml/` | Anomaly detection, source classification, and result fusion |
| `thermal/data/` | Input snapshots, intermediate results, and dashboard data |

The pipeline combines the thermal observations with facility and land-cover context and writes the fused CSV. The API reads that snapshot, along with the bundled FIRMS observations and baseline data, and serves the dashboard over HTTP.

The refresh entry point is `python thermal/pipeline/refresh.py`. Running the full refresh separately from the demo requires access to the upstream data, a NASA FIRMS key, the PostGIS setup expected by the pipeline, and the Git LFS model artifacts. Some older ingest and loading scripts have machine-specific source paths.
