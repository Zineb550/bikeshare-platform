"""Shared display helpers: as-of lines, empty states, number formats, map colours.

Colours: station states and station profiles use the first three slots of a
colour-blind-safe categorical palette (checked for all pairs, as maps put every
colour next to every other) plus a neutral gray for "out of service / not
classified". Colour never carries meaning alone: every map has a legend and a
table with the same data.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import serving

BLUE = [37, 125, 224]
ORANGE = [244, 114, 48]
AQUA = [0, 184, 148]
GRAY = [156, 156, 156]
RED = [236, 70, 71]

STATE_COLORS = {"empty": ORANGE, "full": BLUE, "ok": AQUA, "inactive": GRAY}
STATE_LABELS = {
    "empty": "Empty (renting, no bike)",
    "full": "Full (returning, no free dock)",
    "ok": "Available",
    "inactive": "Out of service",
}
PROFILE_COLORS = {"commuter": BLUE, "leisure": ORANGE, "mixed": AQUA, "insufficient_data": GRAY}
WEEKDAYS = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}
# Sequential single-hue ramp (light to dark blue) for magnitudes.
BLUE_SCALE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
# Diverging: red (negative) - gray - blue (positive).
DIVERGING_SCALE = ["#c23232", "#ec4647", "#f4a3a3", "#efefef", "#9dc8f7", "#257de0", "#0f4a96"]


def legend(items: dict[str, list[int]], labels: dict[str, str] | None = None) -> None:
    """Plain colour-square legend under a map."""
    parts = []
    for key, rgb in items.items():
        label = (labels or {}).get(key, key.replace("_", " ").capitalize())
        parts.append(
            f'<span style="display:inline-block;width:10px;height:10px;background:rgb({rgb[0]},{rgb[1]},{rgb[2]});'
            f'margin:0 6px 0 14px;border-radius:2px"></span>{label}'
        )
    st.markdown("".join(parts), unsafe_allow_html=True)


def as_of(timestamp, what: str) -> None:
    if timestamp is None or pd.isna(timestamp):
        st.caption(f"{what}: time not available")
        return
    st.caption(f"{what}: {pd.Timestamp(timestamp):%A %d %B %Y, %H:%M} New York time")


def published_caption() -> None:
    meta = serving.query("SELECT published_at_utc FROM serving_meta")
    if meta is not None and len(meta):
        ts = pd.Timestamp(meta.iloc[0, 0]).tz_localize("UTC").tz_convert("America/New_York")
        st.caption(f"Dashboard data published {ts:%Y-%m-%d %H:%M} New York time.")


def not_loaded(what: str) -> None:
    st.info(
        f"{what} is not available yet. The scheduler publishes it after the first successful "
        "load and dbt build; check the Data quality page and the scheduler logs."
    )


def parameters() -> dict[str, str]:
    df = serving.table("mart_meta__kpi_parameters")
    return {} if df is None else dict(zip(df["parameter"], df["value"]))


def fmt_int(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:,.0f}"


def fmt_pct(value, digits: int = 1) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value * 100:.{digits}f}%"


def fmt_usd(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"${value:,.0f}"


def fmt_minutes(minutes, lower_bound: bool = False) -> str:
    if minutes is None or pd.isna(minutes):
        return "n/a"
    hours, mins = divmod(int(round(minutes)), 60)
    text = f"{hours} h {mins:02d} min" if hours else f"{mins} min"
    return f"at least {text}" if lower_bound else text
