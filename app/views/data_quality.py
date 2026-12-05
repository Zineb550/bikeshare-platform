"""Data quality: freshness, collection gaps, station matching, rejected trip rows, stale stations."""

import pandas as pd
import serving
import streamlit as st
import ui

st.title("Data quality")


@st.fragment(run_every=30)
def freshness() -> None:
    st.subheader("Freshness per source")
    df = serving.table("mart_quality__freshness")
    if df is None or df.empty:
        ui.not_loaded("Freshness")
        return
    ui.as_of(
        df["checked_at_utc"]
        .dt.tz_localize("UTC")
        .dt.tz_convert("America/New_York")
        .iloc[0]
        .tz_localize(None),
        "Checked at (last dbt build)",
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Source": df["source"],
                "Newest data (New York)": df["latest_data_at_ny"].dt.strftime("%Y-%m-%d %H:%M"),
                "Age at check (min)": df["age_minutes"].round(1),
                "Late if older than (min)": df["max_expected_age_minutes"],
                "Late": df["is_late"].map({True: "late", False: "on time"}),
                "Measured on": df["measured_on"],
            }
        ),
        hide_index=True,
        width="stretch",
    )

    st.subheader("Collection gaps")
    gaps = serving.table("mart_quality__collection_gaps", order_by="gap_start_utc DESC")
    params = ui.parameters()
    st.caption(
        f"Interruptions longer than {params.get('collection_gap_minutes', 3)} minutes between station_status snapshots."
    )
    if gaps is None:
        ui.not_loaded("Collection gaps")
    elif gaps.empty:
        st.write("No gap since collection started.")
    else:
        st.dataframe(
            pd.DataFrame(
                {
                    "From (New York)": gaps["gap_start_ny"].dt.strftime("%Y-%m-%d %H:%M"),
                    "To (New York)": gaps["gap_end_ny"].dt.strftime("%Y-%m-%d %H:%M"),
                    "Minutes": gaps["gap_minutes"].round(1),
                }
            ),
            hide_index=True,
            width="stretch",
        )

    st.subheader("Stations not reporting")
    stale = serving.table(
        "mart_quality__stale_stations", order_by="minutes_since_last_report DESC NULLS FIRST"
    )
    st.caption(
        f"Stations whose last report is older than {params.get('stale_last_reported_minutes', 60)} minutes at the latest snapshot."
    )
    if stale is None:
        ui.not_loaded("Stale stations")
    else:
        st.metric("Stations with a stale report", ui.fmt_int(len(stale)))
        st.dataframe(
            pd.DataFrame(
                {
                    "Station": stale["station_name"],
                    "State": stale["station_state"],
                    "Last report (New York)": stale["last_reported_at_ny"].dt.strftime("%Y-%m-%d %H:%M"),
                    "Minutes since": stale["minutes_since_last_report"].round(0),
                }
            ),
            hide_index=True,
            width="stretch",
            height=250,
        )


freshness()

st.subheader("Station match between trips and GBFS")
match = serving.table("mart_quality__station_match", order_by="trip_ends DESC")
if match is None or match.empty:
    ui.not_loaded("Station matching")
else:
    st.caption(
        "Trip files identify stations by number; that number is the GBFS short_name. Numbers not found that way are "
        "matched by name, then by nearest position; the rest become trip-only stations. Distance = trip median "
        "position to GBFS position."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Method": match["match_method"],
                "Station numbers": match["trip_stations"],
                "Share of numbers": match["share_of_stations"].map(ui.fmt_pct),
                "Trip starts and ends": match["trip_ends"].map(ui.fmt_int),
                "Share of trip starts and ends": match["share_of_trip_ends"].map(lambda v: ui.fmt_pct(v, 2)),
                "Median distance (m)": match["median_distance_m"].round(0),
            }
        ),
        hide_index=True,
        width="stretch",
    )

st.subheader("Trip rows kept and rejected")
rejections = serving.table("mart_quality__trip_rejections", order_by="trip_rows DESC")
if rejections is None or rejections.empty:
    ui.not_loaded("Trip validation results")
else:
    reasons = {
        "valid": "Kept",
        "bad_timestamp": "Bad timestamp (unreadable, or outside the file's month)",
        "outside_history": "Starts outside the loaded months (e.g. 31 December in the January file)",
        "invalid_value": "Missing ride id or unknown bike / rider type",
        "duplicate": "Duplicate ride id",
        "no_station": "No start or end station",
        "outside_nyc": "Jersey City or Hoboken station",
        "impossible_duration": "Impossible duration",
        "csv_parse_error": "Unreadable CSV line",
    }
    st.dataframe(
        pd.DataFrame(
            {
                "Outcome": rejections["outcome"].map(lambda r: reasons.get(r, r)),
                "Rows": rejections["trip_rows"].map(ui.fmt_int),
                "Share": rejections["share_of_rows"].map(lambda v: ui.fmt_pct(v, 2)),
            }
        ),
        hide_index=True,
        width="stretch",
    )

st.subheader("Thresholds in use")
params_df = serving.table("mart_meta__kpi_parameters")
if params_df is not None:
    st.dataframe(params_df, hide_index=True, width="stretch")
ui.published_caption()
