"""Demand: weekday x hour patterns, net flow, routes, weather impact, station profiles."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import serving
import streamlit as st
import ui

st.title("Demand patterns")
st.caption("Batch analysis of the trip history, January to October 2026 (New York only, valid trips).")

months = serving.table("mart_trends__monthly_usage", order_by="month")
if months is None or months.empty:
    ui.not_loaded("The trip history")
    st.stop()
st.caption(
    f"History covers {months['month'].iloc[0]} to {months['month'].iloc[-1]}, {ui.fmt_int(months['trips'].sum())} valid trips."
)
params = ui.parameters()

# --- weekday x hour heatmap -------------------------------------------------
st.subheader("When trips happen")
stations = serving.query(
    "SELECT DISTINCT station_key, station_name FROM mart_demand__station_weekday_hour ORDER BY station_name"
)
options = ["Whole network"] + ([] if stations is None else stations["station_name"].tolist())
choice = st.selectbox("Station", options, key="demand_station")
measure = st.radio(
    "Measure",
    ["Departures", "Arrivals", "Net flow (arrivals - departures)"],
    horizontal=True,
    key="demand_measure",
)
if choice == "Whole network":
    grid = serving.table("mart_demand__network_weekday_hour")
    if measure != "Departures":
        st.caption("At network level arrivals equal departures, so only departures are shown.")
    value_col, title = "avg_departures", "Average departures per hour, whole network"
else:
    key = stations.loc[stations["station_name"] == choice, "station_key"].iloc[0]
    grid = serving.query("SELECT * FROM mart_demand__station_weekday_hour WHERE station_key = ?", [key])
    value_col = {"Departures": "avg_departures", "Arrivals": "avg_arrivals"}.get(measure, "avg_net_flow")
    title = f"{measure}, average per hour, {choice}"
if grid is not None and not grid.empty:
    pivot = grid.pivot(index="iso_weekday", columns="hour_of_day", values=value_col).sort_index()
    pivot.index = [ui.WEEKDAYS[d] for d in pivot.index]
    diverging = value_col == "avg_net_flow"
    limit = float(abs(pivot.values).max()) if diverging else None
    fig = px.imshow(
        pivot,
        color_continuous_scale=ui.DIVERGING_SCALE if diverging else ui.BLUE_SCALE,
        zmin=-limit if diverging else 0,
        zmax=limit if diverging else None,
        aspect="auto",
        labels=dict(x="Hour of day (New York)", y="", color="Trips"),
        title=title,
    )
    fig.update_layout(height=330, margin=dict(t=40, b=10))
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Average = trips in that weekday and hour / number of such weekdays since the station's first trip, "
        "so hours with no trip count as zero. Net flow above zero: the station fills up; below zero: it empties."
    )

# --- net flow map -----------------------------------------------------------
st.subheader("Where bikes accumulate")
c1, c2 = st.columns(2)
weekday = c1.selectbox("Weekday", list(ui.WEEKDAYS), format_func=lambda d: ui.WEEKDAYS[d], key="flow_day")
hour = c2.slider("Hour of day (New York)", 0, 23, 8, key="flow_hour")
flow = serving.query(
    "SELECT station_name, latitude, longitude, avg_departures, avg_arrivals, avg_net_flow"
    " FROM mart_demand__station_weekday_hour WHERE iso_weekday = ? AND hour_of_day = ?",
    [weekday, hour],
)
if flow is not None and not flow.empty:
    flow["color"] = [ui.BLUE if v > 0 else ui.RED for v in flow["avg_net_flow"]]
    flow["radius"] = flow["avg_net_flow"].abs() * 40 + 20
    flow["net"] = flow["avg_net_flow"].round(2)
    st.pydeck_chart(
        pdk.Deck(
            layers=[
                pdk.Layer(
                    "ScatterplotLayer",
                    data=flow,
                    get_position="[longitude, latitude]",
                    get_fill_color="color",
                    get_radius="radius",
                    opacity=0.6,
                    pickable=True,
                )
            ],
            initial_view_state=pdk.ViewState(latitude=40.73, longitude=-73.96, zoom=11),
            tooltip={"text": "{station_name}\nnet flow {net} bikes per hour"},
        ),
        height=440,
    )
    ui.legend({"gains bikes (arrivals > departures)": ui.BLUE, "loses bikes": ui.RED})
    st.caption("Circle size grows with the absolute net flow.")

# --- routes -----------------------------------------------------------------
st.subheader("Busiest routes")
routes = serving.table("mart_demand__top_routes", order_by="route_rank", limit=25)
if routes is None or routes.empty:
    ui.not_loaded("Routes")
else:
    st.caption("Station-to-station pairs with the most trips over the history; round trips excluded.")
    left, right = st.columns([3, 2])
    left.dataframe(
        pd.DataFrame(
            {
                "Rank": routes["route_rank"],
                "From": routes["start_station_name"],
                "To": routes["end_station_name"],
                "Trips": routes["trips"],
                "Median minutes": routes["median_duration_minutes"].round(1),
                "Members": routes["member_share"].map(ui.fmt_pct),
            }
        ),
        hide_index=True,
        width="stretch",
        height=420,
    )
    right.pydeck_chart(
        pdk.Deck(
            layers=[
                pdk.Layer(
                    "ArcLayer",
                    data=routes,
                    get_source_position="[start_longitude, start_latitude]",
                    get_target_position="[end_longitude, end_latitude]",
                    get_source_color=ui.BLUE,
                    get_target_color=ui.ORANGE,
                    get_width=3,
                    pickable=True,
                )
            ],
            initial_view_state=pdk.ViewState(latitude=40.75, longitude=-73.98, zoom=11.5),
            tooltip={"text": "{start_station_name} to {end_station_name}: {trips} trips"},
        ),
        height=420,
    )
    with right:
        ui.legend({"start": ui.BLUE, "end": ui.ORANGE})

# --- weather impact ---------------------------------------------------------
st.subheader("Weather impact")
summary = serving.table("mart_demand__weather_impact_summary")
impact = serving.table("mart_demand__weather_impact", order_by="day_type, hour_of_day")
if summary is None or summary.empty or impact is None:
    ui.not_loaded("Weather impact")
else:
    s = summary.iloc[0]
    st.metric(
        "Trips in rainy hours compared with dry hours at the same hour and day type",
        ui.fmt_pct(s["rainy_to_dry_ratio"]),
        help="Trips during rainy hours / trips expected had those hours been dry "
        "(dry-hour average of the same hour of day and weekday/weekend).",
    )
    st.caption(
        f"Rainy hour: precipitation at least {s['rainy_hour_min_precip_mm']} mm. Dry hour: precipitation "
        f"at most {s['dry_hour_max_precip_mm']} mm. {ui.fmt_int(s['rainy_hours'])} rainy hours in the history. "
        "Weather: Open-Meteo, one point in Midtown Manhattan."
    )
    cols = st.columns(2)
    for col, day_type in zip(cols, ["weekday", "weekend"]):
        part = impact[impact["day_type"] == day_type]
        fig = go.Figure()
        fig.add_scatter(
            x=part["hour_of_day"],
            y=part["avg_trips_dry"],
            name="Dry hours",
            mode="lines",
            line=dict(color="rgb(37,125,224)", width=2),
        )
        fig.add_scatter(
            x=part["hour_of_day"],
            y=part["avg_trips_rainy"],
            name="Rainy hours",
            mode="lines+markers",
            line=dict(color="rgb(244,114,48)", width=2),
            marker=dict(size=8),
        )
        fig.update_layout(
            title=f"Average trips per hour, {day_type}s",
            height=320,
            margin=dict(t=40, b=10),
            xaxis_title="Hour of day (New York)",
            yaxis_title="Trips per hour",
            legend=dict(orientation="h", y=1.12),
            hovermode="x unified",
        )
        col.plotly_chart(fig, width="stretch")
    with st.expander("Table view"):
        st.dataframe(impact, hide_index=True, width="stretch")

# --- station profiles -------------------------------------------------------
st.subheader("Commuter or leisure stations")
profiles = serving.table("mart_demand__station_profiles")
if profiles is None or profiles.empty:
    ui.not_loaded("Station profiles")
else:
    st.caption(
        f"Commuter: weekday peak share (hours {params.get('weekday_peak_hours')}) at least "
        f"{params.get('commuter_min_weekday_peak_share')} and casual share at most {params.get('commuter_max_casual_share')}. "
        f"Leisure: weekend share at least {params.get('leisure_min_weekend_share')} or casual share at least "
        f"{params.get('leisure_min_casual_share')}. Mixed: the rest. Stations under "
        f"{params.get('profile_min_departures')} departures are not classified."
    )
    counts = profiles["profile"].value_counts()
    cols = st.columns(4)
    for col, name in zip(cols, ["commuter", "leisure", "mixed", "insufficient_data"]):
        col.metric(name.replace("_", " ").capitalize(), ui.fmt_int(counts.get(name, 0)))
    shown = profiles.copy()
    shown["color"] = shown["profile"].map(ui.PROFILE_COLORS)
    for c in ("weekday_peak_share", "weekend_share", "casual_share"):
        shown[c + "_pct"] = shown[c].map(ui.fmt_pct)
    st.pydeck_chart(
        pdk.Deck(
            layers=[
                pdk.Layer(
                    "ScatterplotLayer",
                    data=shown,
                    get_position="[longitude, latitude]",
                    get_fill_color="color",
                    get_radius=45,
                    radius_min_pixels=2,
                    radius_max_pixels=8,
                    pickable=True,
                )
            ],
            initial_view_state=pdk.ViewState(latitude=40.73, longitude=-73.95, zoom=10.8),
            tooltip={
                "text": "{station_name}: {profile}\nweekday peak {weekday_peak_share_pct}, "
                "weekend {weekend_share_pct}, casual {casual_share_pct}"
            },
        ),
        height=480,
    )
    ui.legend(ui.PROFILE_COLORS)
    with st.expander("Table view"):
        st.dataframe(profiles.drop(columns=["latitude", "longitude"]), hide_index=True, width="stretch")
ui.published_caption()
