"""Fetch the GBFS `system_pricing_plans` feed once and store it like the collector does.

The always-on collector polls only station_status, station_information and
system_regions. Prices change rarely, so the scheduler fetches this feed at
startup and once a day, and saves it with the collector's own `save_raw`
(same `data/raw/gbfs/<feed>/dt=.../<feed>_<ts>.json.gz` layout). The GBFS
loader then picks it up like any other feed. Unchanged prices produce a new
file with the same content, which staging deduplicates.

Usage: python -m loaders.pricing_fetcher
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from collector.gbfs_collector import discover_feeds_all, http_get, save_raw
from common.config import Settings, load_settings
from common.logging_setup import setup_logging

log = logging.getLogger("pricing_fetcher")

FEED = "system_pricing_plans"


def run(settings: Settings) -> int:
    """Fetch and save the pricing feed; return the number of plans received."""
    urls = discover_feeds_all()
    if FEED not in urls:
        raise RuntimeError(f"{FEED} is not listed in the GBFS discovery file")
    fetched_at = datetime.now(timezone.utc)
    body = http_get(urls[FEED])
    plans = json.loads(body).get("data", {}).get("plans", [])
    name = save_raw(str(settings.raw_gbfs_dir), FEED, body, fetched_at)
    log.info("saved %s file=%s plans=%d", FEED, name, len(plans))
    return len(plans)


def main() -> None:
    settings = load_settings()
    setup_logging("pricing_fetcher", settings.log_dir)
    run(settings)


if __name__ == "__main__":
    main()
