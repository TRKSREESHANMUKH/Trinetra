"""
FIRMS Rolling Anomaly History Ingestion

Maintains the rolling FIRMS source history required by the anomaly
pipeline.

History design
--------------
33 calendar days are retained:

    30 complete baseline calendar days
    + current/transition coverage
    + safety coverage

Operational behavior
--------------------
First run:
    Build the complete rolling history using 5-day chunks.

Subsequent runs:
    - Refresh the newest snapshot because NRT data can be backfilled.
    - Extend the newest snapshot when new dates become available.
    - Create a new chunk when the newest snapshot reaches 5 days.
    - Fill missing historical gaps when required.
    - Remove expired snapshots only after successful downloads.
    - Rebuild the manifest from retained snapshots.

Security
--------
The FIRMS API key is never written to disk or logs.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests


# =====================================================================
# PATHS
# =====================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "firms"
    / "anomaly_history"
)

LOG_DIR = (
    PROJECT_ROOT
    / "logs"
    / "firms_snapshots"
    / "anomaly_history"
)


# =====================================================================
# CONFIGURATION
# =====================================================================

SOURCE = "VIIRS_NOAA21_NRT"

AREA = "68,6,98,38"

# 30 baseline days + current/safety coverage.
ROLLING_DAYS = 33

# FIRMS request chunks.
CHUNK_DAYS = 5

FIRMS_BASE_URL = (
    "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
)

REQUEST_TIMEOUT = 180

REQUEST_DELAY_SECONDS = 1


# =====================================================================
# API KEY
# =====================================================================

def get_map_key() -> str:

    key = (
        os.getenv("FIRMS_MAP_KEY")
        or os.getenv("NASA_FIRMS_MAP_KEY")
    )

    if not key:

        raise RuntimeError(
            "FIRMS MAP_KEY not found. "
            "Set FIRMS_MAP_KEY or NASA_FIRMS_MAP_KEY."
        )

    return key.strip()


# =====================================================================
# SNAPSHOT HELPERS
# =====================================================================

def parse_snapshot_dates(
    path: Path,
) -> tuple[date, date] | None:
    """
    Parse:

        viirs_noaa21_nrt_YYYYMMDD_YYYYMMDD.csv
    """

    prefix = "viirs_noaa21_nrt_"

    if not path.name.startswith(prefix):
        return None

    stem = path.stem

    remainder = stem[len(prefix):]

    parts = remainder.split("_")

    if len(parts) != 2:
        return None

    try:

        start_date = datetime.strptime(
            parts[0],
            "%Y%m%d",
        ).date()

        end_date = datetime.strptime(
            parts[1],
            "%Y%m%d",
        ).date()

    except ValueError:

        return None

    return start_date, end_date


def list_snapshots() -> list[tuple[Path, date, date]]:

    snapshots = []

    if not OUTPUT_DIR.exists():
        return snapshots

    for path in OUTPUT_DIR.glob(
        "viirs_noaa21_nrt_*.csv"
    ):

        dates = parse_snapshot_dates(path)

        if dates is None:
            continue

        start_date, end_date = dates

        snapshots.append(
            (
                path,
                start_date,
                end_date,
            )
        )

    snapshots.sort(
        key=lambda item: (
            item[1],
            item[2],
        )
    )

    return snapshots


def snapshot_filename(
    start_date: date,
    end_date: date,
) -> str:

    return (
        "viirs_noaa21_nrt_"
        f"{start_date:%Y%m%d}_"
        f"{end_date:%Y%m%d}.csv"
    )


def snapshot_path(
    start_date: date,
    end_date: date,
) -> Path:

    return (
        OUTPUT_DIR
        / snapshot_filename(
            start_date,
            end_date,
        )
    )


# =====================================================================
# HASH / VALIDATION
# =====================================================================

def sha256_file(
    path: Path,
) -> str:

    digest = hashlib.sha256()

    with path.open(
        "rb"
    ) as handle:

        for chunk in iter(
            lambda: handle.read(
                1024 * 1024
            ),
            b"",
        ):

            digest.update(chunk)

    return digest.hexdigest()


def validate_downloaded_csv(
    path: Path,
) -> int:
    """
    Ensure the downloaded response is a valid CSV.
    """

    try:

        frame = pd.read_csv(
            path
        )

    except Exception as exc:

        raise RuntimeError(
            "Downloaded response is not a valid CSV: "
            f"{path}"
        ) from exc

    return len(frame)


# =====================================================================
# DOWNLOAD
# =====================================================================

def download_chunk(
    session: requests.Session,
    map_key: str,
    start_date: date,
    day_count: int,
    destination: Path,
) -> dict:

    if day_count < 1 or day_count > CHUNK_DAYS:

        raise ValueError(
            f"Invalid day_count={day_count}. "
            f"Expected 1..{CHUNK_DAYS}."
        )

    end_date = (
        start_date
        + timedelta(
            days=day_count - 1
        )
    )

    url = (
        f"{FIRMS_BASE_URL}/"
        f"{map_key}/"
        f"{SOURCE}/"
        f"{AREA}/"
        f"{day_count}/"
        f"{start_date.isoformat()}"
    )

    safe_url = (
        f"{FIRMS_BASE_URL}/"
        f"<MAP_KEY>/"
        f"{SOURCE}/"
        f"{AREA}/"
        f"{day_count}/"
        f"{start_date.isoformat()}"
    )

    print(
        f"Downloading: "
        f"{start_date} -> {end_date}"
    )

    response = session.get(
        url,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    if not response.content:

        raise RuntimeError(
            f"Empty HTTP response for "
            f"{start_date}."
        )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination.write_bytes(
        response.content
    )

    row_count = validate_downloaded_csv(
        destination
    )

    file_hash = sha256_file(
        destination
    )

    print(
        f"  rows   : {row_count:,}"
    )

    print(
        f"  sha256 : {file_hash}"
    )

    return {
        "downloaded_at_utc": (
            datetime.now(
                timezone.utc
            ).isoformat()
        ),
        "source": SOURCE,
        "area": AREA,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": day_count,
        "file": str(destination),
        "sha256": file_hash,
        "rows": row_count,
        "url": safe_url,
    }


# =====================================================================
# SAFE SNAPSHOT REPLACEMENT
# =====================================================================

def download_to_temporary_file(
    session: requests.Session,
    map_key: str,
    start_date: date,
    day_count: int,
) -> tuple[Path, dict]:

    destination = OUTPUT_DIR / (
        f".tmp_firms_"
        f"{start_date:%Y%m%d}_"
        f"{day_count}d_"
        f"{os.getpid()}.csv"
    )

    if destination.exists():
        destination.unlink()

    record = download_chunk(
        session=session,
        map_key=map_key,
        start_date=start_date,
        day_count=day_count,
        destination=destination,
    )

    return destination, record


def replace_snapshot(
    temporary_path: Path,
    final_path: Path,
) -> None:

    final_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if final_path.exists():

        final_path.unlink()

    temporary_path.replace(
        final_path
    )


# =====================================================================
# HISTORY COVERAGE
# =====================================================================

def coverage_gaps(
    history_start: date,
    history_end: date,
    snapshots: list[tuple[Path, date, date]],
) -> list[tuple[date, date]]:

    """
    Identify uncovered date intervals inside the required
    rolling history.
    """

    gaps = []

    cursor = history_start

    for _, start_date, end_date in snapshots:

        if end_date < history_start:
            continue

        if start_date > history_end:
            break

        effective_start = max(
            start_date,
            history_start,
        )

        effective_end = min(
            end_date,
            history_end,
        )

        if effective_start > cursor:

            gaps.append(
                (
                    cursor,
                    effective_start
                    - timedelta(days=1),
                )
            )

        if effective_end >= cursor:

            cursor = (
                effective_end
                + timedelta(days=1)
            )

        if cursor > history_end:
            break

    if cursor <= history_end:

        gaps.append(
            (
                cursor,
                history_end,
            )
        )

    return gaps


def build_gap_chunks(
    gap_start: date,
    gap_end: date,
) -> list[tuple[date, int, Path]]:

    chunks = []

    current = gap_start

    while current <= gap_end:

        remaining = (
            gap_end - current
        ).days + 1

        day_count = min(
            CHUNK_DAYS,
            remaining,
        )

        chunk_end = (
            current
            + timedelta(
                days=day_count - 1
            )
        )

        chunks.append(
            (
                current,
                day_count,
                snapshot_path(
                    current,
                    chunk_end,
                ),
            )
        )

        current = (
            chunk_end
            + timedelta(days=1)
        )

    return chunks


# =====================================================================
# DOWNLOAD PLAN
# =====================================================================

def build_download_plan(
    history_start: date,
    history_end: date,
    snapshots: list[tuple[Path, date, date]],
) -> list[dict]:
    """
    Return a list of actions.

    Each action has:
        action
        start_date
        day_count
        destination
        old_path
    """

    plan = []

    # ---------------------------------------------------------------
    # First run
    # ---------------------------------------------------------------

    if not snapshots:

        for (
            start_date,
            day_count,
            destination,
        ) in build_gap_chunks(
            history_start,
            history_end,
        ):

            plan.append(
                {
                    "action": "CREATE",
                    "start_date": start_date,
                    "day_count": day_count,
                    "destination": destination,
                    "old_path": None,
                }
            )

        return plan

    # ---------------------------------------------------------------
    # Fill genuine gaps first.
    # ---------------------------------------------------------------

    gaps = coverage_gaps(
        history_start,
        history_end,
        snapshots,
    )

    for gap_start, gap_end in gaps:

        for (
            start_date,
            day_count,
            destination,
        ) in build_gap_chunks(
            gap_start,
            gap_end,
        ):

            plan.append(
                {
                    "action": "CREATE",
                    "start_date": start_date,
                    "day_count": day_count,
                    "destination": destination,
                    "old_path": None,
                }
            )

    # ---------------------------------------------------------------
    # Refresh newest snapshot / extend it when necessary.
    # ---------------------------------------------------------------

    latest_path, latest_start, latest_end = snapshots[-1]

    # Keep only the portion needed inside the rolling window.
    effective_latest_start = max(
        latest_start,
        history_start,
    )

    # Case A:
    # Latest snapshot already reaches today's date.
    # Refresh it because NRT data can be backfilled.
    if latest_end >= history_end:

        existing_days = (
            latest_end
            - effective_latest_start
        ).days + 1

        if existing_days <= CHUNK_DAYS:

            plan.append(
                {
                    "action": "REFRESH",
                    "start_date": effective_latest_start,
                    "day_count": existing_days,
                    "destination": snapshot_path(
                        effective_latest_start,
                        latest_end,
                    ),
                    "old_path": latest_path,
                }
            )

    # Case B:
    # Latest snapshot is behind today's date.
    else:

        existing_days = (
            latest_end
            - effective_latest_start
        ).days + 1

        # Extend the existing chunk while it has capacity.
        capacity = (
            CHUNK_DAYS
            - existing_days
        )

        if capacity > 0:

            extension_days = min(
                capacity,
                (
                    history_end
                    - latest_end
                ).days,
            )

            if extension_days > 0:

                new_end = (
                    latest_end
                    + timedelta(
                        days=extension_days
                    )
                )

                plan.append(
                    {
                        "action": "EXTEND",
                        "start_date": effective_latest_start,
                        "day_count": (
                            new_end
                            - effective_latest_start
                        ).days + 1,
                        "destination": snapshot_path(
                            effective_latest_start,
                            new_end,
                        ),
                        "old_path": latest_path,
                    }
                )

                latest_end = new_end

        # If still behind today, create subsequent chunks.
        if latest_end < history_end:

            for (
                start_date,
                day_count,
                destination,
            ) in build_gap_chunks(
                latest_end
                + timedelta(days=1),
                history_end,
            ):

                plan.append(
                    {
                        "action": "CREATE",
                        "start_date": start_date,
                        "day_count": day_count,
                        "destination": destination,
                        "old_path": None,
                    }
                )

    return plan


# =====================================================================
# PRUNING
# =====================================================================

def prune_old_snapshots(
    history_start: date,
) -> list[str]:

    removed = []

    for (
        path,
        _,
        end_date,
    ) in list_snapshots():

        if end_date < history_start:

            path.unlink()

            removed.append(
                path.name
            )

    return removed


# =====================================================================
# MANIFEST
# =====================================================================

def write_manifest() -> Path:

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    records = []

    for (
        path,
        start_date,
        end_date,
    ) in list_snapshots():

        day_count = (
            end_date
            - start_date
        ).days + 1

        records.append(
            {
                "downloaded_at_utc": (
                    datetime.fromtimestamp(
                        path.stat().st_mtime,
                        tz=timezone.utc,
                    ).isoformat()
                ),
                "source": SOURCE,
                "area": AREA,
                "start_date": (
                    start_date.isoformat()
                ),
                "end_date": (
                    end_date.isoformat()
                ),
                "days": day_count,
                "file": str(path),
                "sha256": sha256_file(
                    path
                ),
                "rows": len(
                    pd.read_csv(path)
                ),
                "url": (
                    f"{FIRMS_BASE_URL}/"
                    f"<MAP_KEY>/"
                    f"{SOURCE}/"
                    f"{AREA}/"
                    f"{day_count}/"
                    f"{start_date.isoformat()}"
                ),
            }
        )

    manifest_path = (
        LOG_DIR
        / "anomaly_history_manifest.csv"
    )

    pd.DataFrame(
        records
    ).to_csv(
        manifest_path,
        index=False,
    )

    print(
        f"\nManifest: {manifest_path}"
    )

    return manifest_path


# =====================================================================
# FINAL HISTORY VALIDATION
# =====================================================================

def validate_history_window(
    history_start: date,
    history_end: date,
) -> None:

    snapshots = list_snapshots()

    if not snapshots:

        raise RuntimeError(
            "No FIRMS snapshots remain after ingestion."
        )

    gaps = coverage_gaps(
        history_start,
        history_end,
        snapshots,
    )

    if gaps:

        formatted = ", ".join(
            f"{start} -> {end}"
            for start, end in gaps
        )

        raise RuntimeError(
            "Rolling FIRMS history contains gaps: "
            f"{formatted}"
        )

    for (
        _,
        start_date,
        end_date,
    ) in snapshots:

        day_count = (
            end_date
            - start_date
        ).days + 1

        if day_count > CHUNK_DAYS:

            raise RuntimeError(
                "Snapshot exceeds configured chunk size: "
                f"{start_date} -> {end_date}"
            )


# =====================================================================
# MAIN
# =====================================================================

def main() -> int:

    print("=" * 72)
    print(
        "FIRMS ROLLING ANOMALY HISTORY INGESTION"
    )
    print("=" * 72)

    map_key = get_map_key()

    today = date.today()

    history_start = (
        today
        - timedelta(
            days=ROLLING_DAYS - 1
        )
    )

    history_end = today

    print(
        f"SOURCE       : {SOURCE}"
    )

    print(
        f"AREA         : {AREA}"
    )

    print(
        f"HISTORY START: {history_start}"
    )

    print(
        f"HISTORY END  : {history_end}"
    )

    print(
        f"ROLLING DAYS : {ROLLING_DAYS}"
    )

    print(
        f"CHUNK SIZE   : {CHUNK_DAYS}"
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    snapshots = list_snapshots()

    print(
        f"EXISTING     : "
        f"{len(snapshots)} snapshots"
    )

    plan = build_download_plan(
        history_start=history_start,
        history_end=history_end,
        snapshots=snapshots,
    )

    if plan:

        print(
            f"DOWNLOAD PLAN: "
            f"{len(plan)} action(s)"
        )

    else:

        print(
            "\nNo FIRMS download required."
        )

    session = requests.Session()

    completed = 0

    try:

        for action in plan:

            action_type = action[
                "action"
            ]

            start_date = action[
                "start_date"
            ]

            day_count = action[
                "day_count"
            ]

            destination = action[
                "destination"
            ]

            old_path = action[
                "old_path"
            ]

            print(
                "\nACTION       : "
                f"{action_type}"
            )

            # -------------------------------------------------------
            # CREATE
            # -------------------------------------------------------

            if action_type == "CREATE":

                download_chunk(
                    session=session,
                    map_key=map_key,
                    start_date=start_date,
                    day_count=day_count,
                    destination=destination,
                )

                completed += 1

                time.sleep(
                    REQUEST_DELAY_SECONDS
                )

                continue

            # -------------------------------------------------------
            # REFRESH / EXTEND
            # -------------------------------------------------------

            if action_type in {
                "REFRESH",
                "EXTEND",
            }:

                temporary_path = None

                try:

                    temporary_path, _ = (
                        download_to_temporary_file(
                            session=session,
                            map_key=map_key,
                            start_date=start_date,
                            day_count=day_count,
                        )
                    )

                    # Remove the old snapshot only after the
                    # replacement download has successfully completed.
                    if (
                        old_path is not None
                        and old_path.exists()
                        and old_path != destination
                    ):

                        old_path.unlink()

                    replace_snapshot(
                        temporary_path,
                        destination,
                    )

                    completed += 1

                    time.sleep(
                        REQUEST_DELAY_SECONDS
                    )

                finally:

                    if (
                        temporary_path is not None
                        and temporary_path.exists()
                    ):

                        temporary_path.unlink()

                continue

            raise RuntimeError(
                f"Unknown ingestion action: "
                f"{action_type}"
            )

    except requests.HTTPError as exc:

        print(
            f"\nFIRMS HTTP error: {exc}",
            file=sys.stderr,
        )

        return 1

    except requests.RequestException as exc:

        print(
            f"\nFIRMS request error: {exc}",
            file=sys.stderr,
        )

        return 1

    except Exception as exc:

        print(
            f"\nFIRMS ingestion error: {exc}",
            file=sys.stderr,
        )

        return 1

    # ---------------------------------------------------------------
    # Prune expired snapshots only after successful downloads.
    # ---------------------------------------------------------------

    removed = prune_old_snapshots(
        history_start
    )

    if removed:

        print(
            "\nRemoved expired snapshots:"
        )

        for filename in removed:

            print(
                f"  {filename}"
            )

    else:

        print(
            "\nNo expired snapshots to remove."
        )

    # ---------------------------------------------------------------
    # Validate complete rolling history.
    # ---------------------------------------------------------------

    validate_history_window(
        history_start,
        history_end,
    )

    # ---------------------------------------------------------------
    # Manifest.
    # ---------------------------------------------------------------

    write_manifest()

    retained = list_snapshots()

    total_rows = sum(
        len(
            pd.read_csv(path)
        )
        for path, _, _ in retained
    )

    print("\n" + "=" * 72)
    print(
        "INGESTION COMPLETE"
    )
    print("=" * 72)

    print(
        f"SNAPSHOTS    : {len(retained)}"
    )

    print(
        f"TOTAL ROWS   : {total_rows:,}"
    )

    print(
        f"DOWNLOADED   : {completed}"
    )

    print(
        f"EXPIRED      : {len(removed)}"
    )

    print(
        f"RAW LOCATION : {OUTPUT_DIR}"
    )

    return 0


# =====================================================================
# ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    try:

        raise SystemExit(
            main()
        )

    except Exception as exc:

        print(
            f"\nERROR: {exc}",
            file=sys.stderr,
        )

        raise