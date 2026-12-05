"""
Citi Bike GBFS raw collector.

Polls the live feeds and stores every response exactly as received
(gzipped JSON), one file per fetch:

  data/raw/gbfs/<feed>/dt=YYYY-MM-DD/<feed>_<fetched_at_utc>.json.gz

- station_status       : polled every `ttl` seconds (min 30s)
- station_information  : every 30 min
- system_regions       : every 6 h
Skips writing when the feed's last_updated did not change (no duplicates).
Never crashes on network errors: logs, backs off, keeps going.

Optional extras, used by the Docker version and harmless on the host:
- every fetch is recorded in Postgres `ops.collector_fetches` when OPS_DB_URL
  is set and psycopg is installed; if Postgres is down the collector keeps
  collecting and only logs a warning;
- Prometheus metrics are served on COLLECTOR_METRICS_PORT when
  prometheus_client is installed.
Without those packages it runs on the Python standard library alone.

Usage:  python gbfs_collector.py [--out data/raw/gbfs]
"""

import argparse
import gzip
import json
import logging
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Make `common` importable when run as `python collector/gbfs_collector.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:  # stdlib-only modules of this repo; absent if the file is copied alone
    from common.logging_setup import setup_logging
    from common.ops import OpsStore
except ImportError:  # pragma: no cover - standalone copy of the collector
    setup_logging = None
    OpsStore = None

try:
    import prometheus_client as prom
except ImportError:
    prom = None

INDEX_URLS = [
    "https://gbfs.citibikenyc.com/gbfs/gbfs.json",
    "https://gbfs.lyft.com/gbfs/2.3/bkn/gbfs.json",
]
FALLBACK_FEEDS = {
    "station_status": "https://gbfs.lyft.com/gbfs/2.3/bkn/en/station_status.json",
    "station_information": "https://gbfs.lyft.com/gbfs/2.3/bkn/en/station_information.json",
    "system_regions": "https://gbfs.lyft.com/gbfs/2.3/bkn/en/system_regions.json",
}
# feed -> minimum seconds between polls (station_status uses ttl from payload)
SCHEDULE = {"station_status": 60, "station_information": 1800, "system_regions": 21600}

log = logging.getLogger("gbfs")


class Metrics:
    """Prometheus metrics, or no-ops when prometheus_client is not installed."""

    def __init__(self, port):
        self.enabled = prom is not None and port > 0
        if not self.enabled:
            return
        self.fetches = prom.Counter("collector_fetches_total", "Feed fetches by outcome", ["feed", "status"])
        self.latency = prom.Histogram(
            "collector_fetch_latency_seconds",
            "HTTP fetch latency",
            ["feed"],
            buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 20),
        )
        self.last_success = prom.Gauge(
            "collector_last_success_timestamp", "Unix time of last good fetch", ["feed"]
        )
        self.feed_last_updated = prom.Gauge(
            "collector_feed_last_updated", "Feed last_updated (unix)", ["feed"]
        )
        self.stations = prom.Gauge("collector_feed_stations", "Elements in the last saved payload", ["feed"])
        prom.start_http_server(port)
        log.info("metrics served on port %d", port)

    def observe(self, feed, status, latency=None, last_updated=None, stations=None):
        if not self.enabled:
            return
        self.fetches.labels(feed, status).inc()
        if latency is not None:
            self.latency.labels(feed).observe(latency)
        if status in ("saved", "unchanged"):
            self.last_success.labels(feed).set(time.time())
        if last_updated is not None:
            self.feed_last_updated.labels(feed).set(last_updated)
        if stations is not None:
            self.stations.labels(feed).set(stations)


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "artefact-hackathon-collector"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def discover_feeds_all():
    """Every feed name -> URL listed by the first discovery file that answers."""
    for idx in INDEX_URLS:
        try:
            data = json.loads(http_get(idx))["data"]
            # GBFS 1.x/2.x: data.<lang>.feeds ; 3.x: data.feeds
            feeds = data.get("feeds") or data.get("en", next(iter(data.values())))["feeds"]
            urls = {f["name"]: f["url"] for f in feeds}
            log.info("Discovered %d feeds from %s", len(urls), idx)
            return urls
        except Exception as e:  # noqa: BLE001
            log.warning("Index %s failed: %s", idx, e)
    return {}


def discover_feeds():
    urls = discover_feeds_all()
    if not urls:
        log.warning("Using hard-coded fallback feed URLs")
        return dict(FALLBACK_FEEDS)
    return {k: urls.get(k, FALLBACK_FEEDS[k]) for k in SCHEDULE}


def save_raw(out_dir, feed, raw_bytes, fetched_at):
    day = fetched_at.strftime("%Y-%m-%d")
    folder = os.path.join(out_dir, feed, f"dt={day}")
    os.makedirs(folder, exist_ok=True)
    name = f"{feed}_{fetched_at.strftime('%Y%m%dT%H%M%SZ')}.json.gz"
    tmp = os.path.join(folder, "." + name + ".tmp")
    with gzip.open(tmp, "wb") as f:
        f.write(raw_bytes)
    os.replace(tmp, os.path.join(folder, name))  # atomic: readers never see half files
    return name


def configure_logging():
    log_dir = Path(os.environ.get("LOG_DIR", "logs"))
    if setup_logging is not None:
        setup_logging("collector", log_dir)
    else:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=os.environ.get("RAW_DIR", "data/raw/gbfs"))
    args = p.parse_args()
    configure_logging()

    ops = OpsStore(os.environ.get("OPS_DB_URL", "")) if OpsStore is not None else None
    metrics = Metrics(int(os.environ.get("COLLECTOR_METRICS_PORT", "0") or 0))

    urls = discover_feeds()
    next_due = {feed: 0.0 for feed in SCHEDULE}
    last_updated = {feed: None for feed in SCHEDULE}
    interval = dict(SCHEDULE)
    failures = 0

    while True:
        now = time.time()
        for feed, due in next_due.items():
            if now < due:
                continue
            fetched_at = datetime.now(timezone.utc)
            started = time.monotonic()
            raw, lu, n, name = None, None, None, None
            try:
                raw = http_get(urls[feed])
                latency = time.monotonic() - started
                payload = json.loads(raw)
                lu = payload.get("last_updated")
                ttl = int(payload.get("ttl") or 0)
                if feed == "station_status":
                    interval[feed] = max(30, ttl or 60)
                if lu is not None and lu == last_updated[feed]:
                    status = "unchanged"
                    log.info("%s unchanged (last_updated=%s), skip", feed, lu)
                else:
                    status = "saved"
                    name = save_raw(args.out, feed, raw, fetched_at)
                    n = len(payload.get("data", {}).get("stations", []))
                    log.info("%s saved %s (%d stations, ttl=%s)", feed, name, n, ttl)
                    last_updated[feed] = lu
                next_due[feed] = now + interval[feed]
                failures = 0
                metrics.observe(feed, status, latency, lu, n)
                if ops is not None:
                    ops.record_fetch(feed, fetched_at, status, latency * 1000, len(raw), n, lu, name, None)
            except Exception as e:  # noqa: BLE001
                failures += 1
                backoff = min(300, 5 * 2 ** min(failures, 6))
                log.error("%s fetch failed (%s); retry in %ss", feed, e, backoff)
                next_due[feed] = now + backoff
                metrics.observe(feed, "failed")
                if ops is not None:
                    latency_ms = (time.monotonic() - started) * 1000
                    ops.record_fetch(
                        feed, fetched_at, "failed", latency_ms, None, None, None, None, str(e)[:500]
                    )
                if failures % 5 == 0:
                    urls = discover_feeds()  # feed URLs may have moved
        time.sleep(max(1, min(next_due.values()) - time.time()))


if __name__ == "__main__":
    main()
