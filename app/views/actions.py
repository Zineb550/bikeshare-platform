"""Actions: rebalancing to-do list, lost trips today, revenue at risk, chronic stations."""

import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
import serving
import streamlit as st
import ui

st.title("Actions")
st.caption(
    "Refreshes every 30 seconds. Estimates combine the live feed with the January to October 2026 trip history."
)


def rebalancing(params: dict) -> None:
    st.subheader("Rebalancing to-do list")
    moves = serving.table("mart_actions__rebalancing_moves", order_by="priority_rank")
    if moves is None:
        ui.not_loaded("The rebalancing list")
        return
    st.caption(
        f"Donors: fill ratio at least {params.get('donor_min_fill_ratio')}. Receivers: fill ratio at most "
        f"{params.get('receiver_max_fill_ratio')}. Each receiver is paired with its nearest donor within "
        f"{params.get('rebalancing_max_distance_m')} m; moves bring the receiver to a fill ratio of "
        f"{params.get('rebalancing_target_fill_ratio')}. Fill ratio = bikes / (bikes + free docks). "
        "Priority = receiver's usual departures in the next hour."
    )
    if moves.empty:
        st.write("No move needed: no nearly empty station has a nearly full station within reach.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Moves suggested", ui.fmt_int(len(moves)))
    m2.metric("Bikes to move", ui.fmt_int(moves["bikes_to_move"].sum()))
    m3.metric("Median distance", f"{moves['distance_m'].median():,.0f} m")
    st.dataframe(
        pd.DataFrame(
            {
                "Priority": moves["priority_rank"],
                "From (donor)": moves["donor_station_name"],
                "To (receiver)": moves["receiver_station_name"],
                "Bikes to move": moves["bikes_to_move"],
                "Distance (m)": moves["distance_m"].round(0),
                "Receiver usual departures next hour": moves["expected_departures_next_hour"].round(1),
                "Donor fill": moves["donor_fill_ratio"].map(ui.fmt_pct),
                "Receiver fill": moves["receiver_fill_ratio"].map(ui.fmt_pct),
            }
        ),
        hide_index=True,
        width="stretch",
        height=300,
    )
    arcs = pdk.Layer(
        "ArcLayer",
        data=moves.head(50),
        get_source_position="[donor_longitude, donor_latitude]",
        get_target_position="[receiver_longitude, receiver_latitude]",
        get_source_color=ui.BLUE,
        get_target_color=ui.ORANGE,
        get_width=3,
        pickable=True,
    )
    st.pydeck_chart(
        pdk.Deck(
            layers=[arcs],
            initial_view_state=pdk.ViewState(latitude=40.73, longitude=-73.96, zoom=11),
            tooltip={"text": "{donor_station_name} to {receiver_station_name}: {bikes_to_move} bikes"},
        ),
        height=420,
    )
    ui.legend({"donor (nearly full)": ui.BLUE, "receiver (nearly empty)": ui.ORANGE})
    st.caption("Map shows the 50 highest-priority moves.")


def lost_trips() -> None:
    st.subheader("Lost trips and revenue at risk today")
    totals = serving.table("mart_actions__revenue_at_risk_today")
    stations = serving.table("mart_actions__lost_trips_station_today", order_by="lost_trips_rank", limit=20)
    hourly = serving.table("mart_actions__lost_trips_network_hourly", order_by="hour_start_ny")
    if totals is None or totals.empty or totals["date_ny"].isna().all():
        ui.not_loaded("Lost trips")
        return
    t = totals.iloc[0]
    st.caption(
        "Lost rentals = usual departures for the station, weekday and hour x minutes empty / 60. "
        "Blocked returns = usual arrivals x minutes full / 60. A busy hour empty therefore weighs more "
        f"than a quiet night. Covers {t['first_hour_ny']:%H:%M} to {t['last_hour_ny'] + pd.Timedelta(hours=1):%H:%M} "
        f"New York time on {t['date_ny']:%d %B %Y}, since collection started."
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Lost rentals (estimate)", ui.fmt_int(t["lost_rentals"]))
    c2.metric("Blocked returns (estimate)", ui.fmt_int(t["blocked_returns"]))
    c3.metric("Revenue at risk (estimate)", ui.fmt_usd(t["revenue_at_risk_usd"]))
    c4.metric("Stations affected", ui.fmt_int(t["stations_affected"]))
    feed_note = (
        "from the GBFS pricing feed"
        if t["ebike_price_from_feed"]
        else "from a configured default (feed unavailable)"
    )
    st.caption(
        f"Revenue at risk = lost rentals x average fare of ${t['average_fare_usd']:.2f}. E-bike fare "
        f"${t['ebike_fare_usd']:.2f} = ${t['ebike_unlock_usd']:.2f} unlock + ${t['ebike_per_minute_usd']:.2f}/min x "
        f"{t['median_ebike_minutes']:.1f} min (median e-bike trip), prices {feed_note}. Classic fare "
        f"${t['classic_fare_usd']:.2f} is an assumption: the pricing feed does not publish it. Weighted by the "
        f"historical e-bike share of {ui.fmt_pct(t['ebike_trip_share'])}. Members pay a subscription, not per ride, "
        "so this is an upper bound."
    )
    left, right = st.columns([3, 2])
    if hourly is not None and not hourly.empty:
        fig = go.Figure()
        fig.add_bar(
            x=hourly["hour_start_ny"],
            y=hourly["lost_rentals"],
            name="Lost rentals",
            marker_color="rgb(244,114,48)",
        )
        fig.add_bar(
            x=hourly["hour_start_ny"],
            y=hourly["blocked_returns"],
            name="Blocked returns",
            marker_color="rgb(37,125,224)",
        )
        fig.update_layout(
            barmode="group",
            height=340,
            margin=dict(t=30, b=10),
            yaxis_title="Trips (estimate)",
            xaxis_title="Hour (New York)",
            legend=dict(orientation="h", y=1.1),
            title="Network, per hour today",
        )
        left.plotly_chart(fig, width="stretch")
    if stations is not None:
        right.markdown("**Stations with the most lost trips today**")
        right.dataframe(
            pd.DataFrame(
                {
                    "Station": stations["station_name"],
                    "Empty (min)": stations["empty_minutes"].round(0),
                    "Full (min)": stations["full_minutes"].round(0),
                    "Lost rentals": stations["lost_rentals"].round(1),
                    "Blocked returns": stations["blocked_returns"].round(1),
                    "Revenue at risk": stations["revenue_at_risk_usd"].map(ui.fmt_usd),
                }
            ),
            hide_index=True,
            width="stretch",
            height=340,
        )


def chronic() -> None:
    st.subheader("Chronic problem stations")
    df = serving.table("mart_actions__chronic_stations", order_by="problem_share DESC NULLS LAST", limit=25)
    if df is None or df.empty:
        ui.not_loaded("Chronic station shares")
        return
    since = df["observed_since_utc"].min()
    since_ny = pd.Timestamp(since).tz_localize("UTC").tz_convert("America/New_York")
    st.caption(
        f"Share of observed active time spent empty or full since collection started ({since_ny:%d %B %Y %H:%M} "
        "New York time). With less than a few days of collection, these shares reflect the hours observed so far, "
        "not a typical week."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Station": df["station_name"],
                "Empty or full": df["problem_share"].map(ui.fmt_pct),
                "Empty": df["empty_share"].map(ui.fmt_pct),
                "Full": df["full_share"].map(ui.fmt_pct),
                "Hours observed (active)": df["observed_active_hours"].round(1),
            }
        ),
        hide_index=True,
        width="stretch",
    )


@st.fragment(run_every=30)
def actions_page() -> None:
    status = serving.table("mart_live__network_status")
    if status is not None and not status.empty:
        ui.as_of(status.iloc[0]["as_of_ny"], "Data as of (latest GBFS snapshot)")
    params = ui.parameters()
    rebalancing(params)
    lost_trips()
    chronic()
    ui.published_caption()


actions_page()
