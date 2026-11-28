from __future__ import annotations

from typing import Any
from fastapi import APIRouter

from ..config import API_TITLE, API_VERSION
from ..repository import repository
from ..values import iso_utc, scope_payload

router = APIRouter()


@router.get(
    "/api/health",
)
def health() -> dict[str, Any]:

    try:
        repository.ensure_loaded()

        return {
            "status": "ok",
            "service": API_TITLE,
            "version": API_VERSION,
            "scope": scope_payload(),
            "dataset": {
                "coordinates": int(
                    len(repository.final_df)
                ),
                "raw_firms_file": (
                    repository.raw_path.name
                    if repository.raw_path is not None
                    else None
                ),
            },
            "loaded_at": iso_utc(
                repository.loaded_at
            ),
        }

    except Exception as exc:
        return {
            "status": "error",
            "service": API_TITLE,
            "error": str(exc),
        }
