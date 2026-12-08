"""Weather loader: request parameters and idempotent loading of saved responses."""

from datetime import datetime, timezone

import duckdb

from loaders import weather_loader


def test_request_uses_new_york_dates_and_time_zone(settings):
    # 02:00 UTC on 6 December is still 5 December in New York.
    params = weather_loader.request_params(
        settings, "archive", datetime(2026, 12, 6, 2, 0, tzinfo=timezone.utc)
    )
    assert params["timezone"] == "America/New_York"
    assert params["end_date"] == "2026-12-05"
    assert params["start_date"] == settings.weather_history_start
    forecast = weather_loader.request_params(
        settings, "forecast", datetime(2026, 12, 6, 2, 0, tzinfo=timezone.utc)
    )
    assert forecast["past_days"] == weather_loader.FORECAST_PAST_DAYS
    for variable in ("temperature_2m", "precipitation", "rain", "snowfall", "wind_speed_10m", "weather_code"):
        assert variable in params["hourly"]


def test_saved_responses_load_once(settings):
    first = weather_loader.run(settings, fetch_new=False)
    assert first > 0
    assert weather_loader.run(settings, fetch_new=False) == 0
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        sources = dict(con.execute("SELECT source, count(*) FROM raw.weather_hourly GROUP BY 1").fetchall())
        per_file_hours = con.execute(
            "SELECT count(*) FROM raw.weather_hourly GROUP BY source_file HAVING count(*) % 24 <> 0"
        ).fetchall()
    finally:
        con.close()
    assert set(sources) == {"archive", "forecast"}
    assert per_file_hours == []  # whole days of hourly values
