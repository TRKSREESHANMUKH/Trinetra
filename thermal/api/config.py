from __future__ import annotations

from dotenv import load_dotenv
from pathlib import Path


load_dotenv()
PROJECT_ROOT = Path(__file__).resolve().parent.parent

FINAL_DATASET = (
    PROJECT_ROOT
    / "data"
    / "output"
    / "firms"
    / "fusion"
    / "fused_thermal_results_final.csv"
)

RAW_FIRMS_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)

BASELINE_DAILY = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "firms"
    / "anomaly"
    / "baseline_daily.csv"
)


# ============================================================================
# APPLICATION CONFIGURATION
# ============================================================================

API_TITLE = "TRINETRA Thermal Intelligence API"
API_VERSION = "1.0.0"

# Current industrial proximity threshold used by the fusion pipeline.
INDUSTRY_RADIUS_M = 375.0

# Demo authentication/scope.
# Real authentication is intentionally deferred.
DEMO_SCOPE = {
    "type": "NATIONAL",
    "id": "IN",
    "name": "India",
}

# Application classes exposed to the frontend.
VALID_CLASSIFICATIONS = {
    "industrial_event",
    "industrial_persistent",
    "wildfire",
    "agricultural_burning",
    "uncertain",
    "other_source",
}
