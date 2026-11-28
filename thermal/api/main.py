from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import API_TITLE, API_VERSION
from .repository import repository
from .routes import alerts, dashboard, events, health, map as map_routes


app = FastAPI(
    title=API_TITLE,
    version=API_VERSION,
    description=(
        "TRINETRA MVP backend for FIRMS thermal intelligence, "
        "classification, anomaly analysis and industrial context."
    ),
)
# app.include_router(sms_router)
# Frontend will be hosted separately.
# Keep this permissive during MVP integration.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for group in (health, map_routes, dashboard, alerts, events):
    app.include_router(group.router)


@app.on_event("startup")
def startup() -> None:
    repository.ensure_loaded()
