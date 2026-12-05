"""Load monthly Citi Bike trip history from Google Cloud Storage into `raw.trips`.

The bucket holds one zip per month (`YYYYMM-citibike-tripdata.zip`), each
containing several CSV parts. For every month the loader:

1. downloads the zip to `data/raw/trips/zips/` only if it is missing or its
   size differs from the remote object (zips are kept as the raw archive);
2. streams the CSV parts out of the zip to disk, chunk by chunk, so RAM use
   stays flat whatever the file size;
3. replaces the month in `raw.trips` inside one transaction
   (DELETE month, then INSERT), so a re-run never duplicates rows;
4. records the load in `raw.trip_loads` (object generation, size, rows,
   rows the CSV parser rejected) and deletes the extracted CSVs.

A month is skipped when `raw.trip_loads` already holds the same object
generation, so the daily job only does work when the bucket changes.
All columns stay VARCHAR in the raw layer; typing and cleaning happen in
dbt staging, where rejected rows are counted per reason.

Usage: python -m loaders.trips_loader [--month 2026-03] [--force] [--source-dir tests/fixtures/trips]
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

import duckdb

from common.config import Settings, load_settings
from common.logging_setup import setup_logging
from common.warehouse import as_sql_path, connect_warehouse

log = logging.getLogger("trips_loader")

# Column names published by Citi Bike since 2021, kept in this order in raw.trips.
TRIP_COLUMNS = [
    "ride_id",
    "rideable_type",
    "started_at",
    "ended_at",
    "start_station_name",
    "start_station_id",
    "end_station_name",
    "end_station_id",
    "start_lat",
    "start_lng",
    "end_lat",
    "end_lng",
    "member_casual",
]
MONTH_PATTERN = re.compile(r"(?:^|/)(?P<year>20\d{2})(?P<month>0[1-9]|1[0-2])-citibike-tripdata[^/]*\.zip$")
COPY_CHUNK_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class RemoteZip:
    month: str  # "YYYY-MM"
    name: str
    size: int
    generation: int


def parse_month(object_name: str) -> str | None:
    """Return "YYYY-MM" for a monthly trip zip name, None for anything else."""
    match = MONTH_PATTERN.search(object_name)
    if not match:
        return None
    return f"{match['year']}-{match['month']}"


def list_remote_zips(bucket_name: str) -> list[RemoteZip]:
    """List monthly trip zips in the bucket, one per month, oldest first."""
    from google.cloud import storage  # imported here so tests can run without GCS

    client = storage.Client()
    zips = []
    for blob in client.list_blobs(bucket_name):
        month = parse_month(blob.name)
        if month is None:
            log.info("ignoring object that is not a monthly trip zip: %s", blob.name)
            continue
        zips.append(RemoteZip(month, blob.name, int(blob.size), int(blob.generation)))
    by_month: dict[str, RemoteZip] = {}
    for item in zips:
        if item.month in by_month:
            raise ValueError(f"two objects for month {item.month}: {by_month[item.month].name}, {item.name}")
        by_month[item.month] = item
    return [by_month[m] for m in sorted(by_month)]


def download_zip(bucket_name: str, remote: RemoteZip, zip_dir: Path) -> Path:
    """Download the zip unless an identical-size copy is already on disk."""
    zip_dir.mkdir(parents=True, exist_ok=True)
    target = zip_dir / Path(remote.name).name
    if target.exists() and target.stat().st_size == remote.size:
        log.info("zip already downloaded month=%s file=%s", remote.month, target.name)
        return target
    from google.cloud import storage

    partial = target.with_suffix(target.suffix + ".part")
    log.info("downloading month=%s object=%s bytes=%d", remote.month, remote.name, remote.size)
    blob = storage.Client().bucket(bucket_name).blob(remote.name)
    blob.chunk_size = 32 * 1024 * 1024  # streamed to disk in 32 MB pieces
    blob.download_to_filename(str(partial))
    if partial.stat().st_size != remote.size:
        raise IOError(
            f"incomplete download for {remote.name}: {partial.stat().st_size} of {remote.size} bytes"
        )
    partial.replace(target)
    return target


def extract_csv_parts(zip_path: Path, out_dir: Path) -> list[Path]:
    """Stream every CSV in the zip (including CSVs inside nested zips) to `out_dir`."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    extracted: list[Path] = []
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            name = member.filename
            base = Path(name).name
            if member.is_dir() or name.startswith("__MACOSX/") or base.startswith("."):
                continue
            if base.lower().endswith(".csv"):
                target = out_dir / base
                with archive.open(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, COPY_CHUNK_BYTES)
                extracted.append(target)
            elif base.lower().endswith(".zip"):
                nested = out_dir / base
                with archive.open(member) as src, open(nested, "wb") as dst:
                    shutil.copyfileobj(src, dst, COPY_CHUNK_BYTES)
                extracted.extend(extract_csv_parts(nested, out_dir / nested.stem))
                nested.unlink()
    if not extracted:
        raise ValueError(f"no CSV file found in {zip_path}")
    return sorted(extracted)


def ensure_raw_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    columns = ",\n".join(f"{c} VARCHAR" for c in TRIP_COLUMNS)
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS raw.trips (
            {columns},
            source_file VARCHAR NOT NULL,
            source_month VARCHAR NOT NULL,
            loaded_at TIMESTAMPTZ NOT NULL
        )"""
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS raw.trip_loads (
            source_month VARCHAR PRIMARY KEY,
            source_object VARCHAR NOT NULL,
            object_generation BIGINT NOT NULL,
            object_bytes BIGINT NOT NULL,
            csv_files INTEGER NOT NULL,
            rows_loaded BIGINT NOT NULL,
            parse_rejected_rows BIGINT NOT NULL,
            loaded_at TIMESTAMPTZ NOT NULL
        )"""
    )


def already_loaded(con: duckdb.DuckDBPyConnection, remote: RemoteZip) -> bool:
    row = con.execute(
        "SELECT object_generation, object_bytes FROM raw.trip_loads WHERE source_month = ?", [remote.month]
    ).fetchone()
    return row is not None and row[0] == remote.generation and row[1] == remote.size


def load_month(con: duckdb.DuckDBPyConnection, remote: RemoteZip, csv_paths: list[Path]) -> tuple[int, int]:
    """Replace one month in raw.trips; return (rows loaded, rows the CSV parser rejected).

    Every CSV part must carry the expected columns and the same header order
    (DuckDB reads the parts positionally when it records rejected lines); a
    changed layout fails the load loudly instead of silently shifting columns.
    """
    file_list = ", ".join(f"'{as_sql_path(p)}'" for p in csv_paths)
    first_header: list[str] | None = None
    for path in csv_paths:
        description = con.execute(
            f"SELECT * FROM read_csv('{as_sql_path(path)}', all_varchar=true, header=true) LIMIT 0"
        ).description
        header = [col[0] for col in description]
        missing = [c for c in TRIP_COLUMNS if c not in header]
        if missing:
            raise ValueError(f"{path.name} is missing columns {missing}; found {header}")
        if first_header is None:
            first_header = header
        elif header != first_header:
            raise ValueError(f"{path.name} header {header} differs from {csv_paths[0].name} {first_header}")

    select_cols = ", ".join(TRIP_COLUMNS)
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM raw.trips WHERE source_month = ?", [remote.month])
        # store_rejects keeps malformed lines (wrong column count, broken quoting)
        # out of the table but lets us count them instead of failing the month.
        con.execute(
            f"""
            INSERT INTO raw.trips
            SELECT {select_cols},
                   regexp_extract(filename, '[^/\\\\]+$') AS source_file,
                   ? AS source_month,
                   now() AS loaded_at
            FROM read_csv([{file_list}], all_varchar=true, header=true, filename=true,
                          store_rejects=true,
                          rejects_scan='reject_scans', rejects_table='reject_errors')
            """,
            [remote.month],
        )
        rows = con.execute(
            "SELECT count(*) FROM raw.trips WHERE source_month = ?", [remote.month]
        ).fetchone()[0]
        rejected = con.execute(
            "SELECT count(DISTINCT (scan_id, file_id, line)) FROM reject_errors"
        ).fetchone()[0]
        con.execute(
            """
            INSERT OR REPLACE INTO raw.trip_loads
            VALUES (?, ?, ?, ?, ?, ?, ?, now())
            """,
            [remote.month, remote.name, remote.generation, remote.size, len(csv_paths), rows, rejected],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return rows, rejected


def list_local_zips(source_dir: Path) -> list[RemoteZip]:
    """Monthly trip zips already on disk, described like bucket objects.

    The file size and modification time stand in for the GCS object
    generation, so a replaced file is reloaded and an unchanged one skipped.
    """
    zips = []
    for path in sorted(source_dir.glob("*.zip")):
        month = parse_month(path.name)
        if month is not None:
            stat = path.stat()
            zips.append(RemoteZip(month, path.name, stat.st_size, stat.st_mtime_ns))
    return zips


def run(
    settings: Settings,
    months: list[str] | None = None,
    force: bool = False,
    source_dir: Path | None = None,
) -> int:
    """Load every month that is new or changed. Return rows loaded.

    By default the zips come from the GCS bucket. With `source_dir`, zips
    already on disk are loaded instead (used by CI on the committed fixture
    extract, or to reload without network access).
    """
    if source_dir is not None:
        remotes = list_local_zips(source_dir)
        origin = str(source_dir)
    else:
        remotes = _remote_zips_from_gcs(settings)
        origin = f"bucket {settings.trips_bucket}"
    if months:
        remotes = [r for r in remotes if r.month in months]
    elif settings.trips_months > 0:
        # Quick mode for a first look: the newest months only. Months already in
        # the warehouse are kept; this only limits what gets downloaded and loaded.
        remotes = remotes[-settings.trips_months :]
    log.info("found %d monthly zips in %s", len(remotes), origin)

    total_rows = 0
    con = connect_warehouse(settings)
    try:
        ensure_raw_tables(con)
        for remote in remotes:
            if not force and already_loaded(con, remote):
                log.info("month already loaded, skipping month=%s", remote.month)
                continue
            if source_dir is not None:
                zip_path = source_dir / remote.name
            else:
                zip_path = download_zip(settings.trips_bucket, remote, settings.raw_trips_dir / "zips")
            csv_dir = settings.raw_trips_dir / "extracted" / remote.month
            csv_paths = extract_csv_parts(zip_path, csv_dir)
            rows, rejected = load_month(con, remote, csv_paths)
            shutil.rmtree(csv_dir)  # the zip stays as the raw archive
            total_rows += rows
            log.info(
                "loaded month=%s rows=%d parse_rejected=%d csv_files=%d",
                remote.month,
                rows,
                rejected,
                len(csv_paths),
            )
    finally:
        con.close()
    return total_rows


def _remote_zips_from_gcs(settings: Settings) -> list[RemoteZip]:
    """Check the GCS settings, then list the bucket; errors name what is missing."""
    if not settings.trips_bucket:
        raise RuntimeError("TRIPS_BUCKET is not set in .env")
    if settings.gcs_credentials_path is None or not settings.gcs_credentials_path.is_file():
        raise RuntimeError(
            f"GCS key file not found at {settings.gcs_credentials_path}; set GOOGLE_APPLICATION_CREDENTIALS in .env"
        )
    # google-auth reads the variable itself; make sure it sees the resolved absolute path.
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(settings.gcs_credentials_path)
    return list_remote_zips(settings.trips_bucket)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--month", action="append", help="YYYY-MM; repeat to load several months (default: all)"
    )
    parser.add_argument("--force", action="store_true", help="reload even if the object did not change")
    parser.add_argument(
        "--source-dir", type=Path, help="load zips from this folder instead of the GCS bucket"
    )
    args = parser.parse_args()
    settings = load_settings()
    setup_logging("trips_loader", settings.log_dir)
    run(settings, args.month, args.force, args.source_dir)


if __name__ == "__main__":
    main()
