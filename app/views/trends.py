"""Trends: monthly usage from the history, and today against a usual day."""

import pandas as pd
import plotly.graph_objects as go
import serving
import streamlit as st
import ui

st.title("Trends")

st.subheader("Monthly usage")
months = serving.table("mart_trends__monthly_usage", order_by="month")
if months is None or months.empty:
    ui.not_loaded("The trip history")
else:
    st.caption("Valid trips per month of trip start (New York time). The history ends in October 2026.")
    fig = go.Figure(
        go.Bar(x=months["month"], y=months["trips"], marker_color="rgb(37,125,224)", name="Trips")
    )
    fig.update_layout(height=320, margin=dict(t=30, b=10), yaxis_title="Trips", title="Trips per month")
    st.plotly_chart(fig, width="stretch")

    left, right = st.columns(2)
    shares = go.Figure()
    shares.add_scatter(
        x=months["month"],
        y=months["ebike_share"],
        name="E-bike share",
        mode="lines+markers",
        line=dict(color="rgb(37,125,224)", width=2),
        marker=dict(size=8),
    )
    shares.add_scatter(
        x=months["month"],
        y=months["casual_share"],
        name="Casual rider share",
        mode="lines+markers",
        line=dict(color="rgb(244,114,48)", width=2),
        marker=dict(size=8),
    )
    shares.update_layout(
        height=300,
        margin=dict(t=40, b=10),
        yaxis_tickformat=".0%",
        title="Shares of trips",
        legend=dict(orientation="h", y=1.15),
        hovermode="x unified",
        yaxis_rangemode="tozero",
    )
    left.plotly_chart(shares, width="stretch")
    durations = go.Figure()
    durations.add_scatter(
        x=months["month"],
        y=months["avg_duration_minutes"],
        name="Average",
        mode="lines+markers",
        line=dict(color="rgb(37,125,224)", width=2),
        marker=dict(size=8),
    )
    durations.add_scatter(
        x=months["month"],
        y=months["median_duration_minutes"],
        name="Median",
        mode="lines+markers",
        line=dict(color="rgb(244,114,48)", width=2),
        marker=dict(size=8),
    )
    durations.update_layout(
        height=300,
        margin=dict(t=40, b=10),
        yaxis_title="Minutes",
        title="Trip duration",
        legend=dict(orientation="h", y=1.15),
        hovermode="x unified",
        yaxis_rangemode="tozero",
    )
    right.plotly_chart(durations, width="stretch")
    st.dataframe(
        pd.DataFrame(
            {
                "Month": months["month"],
                "Trips": months["trips"].map(ui.fmt_int),
                "Change vs previous month": months["mom_change"].map(ui.fmt_pct),
                "E-bike share": months["ebike_share"].map(ui.fmt_pct),
                "Members": months["member_share"].map(ui.fmt_pct),
                "Casual": months["casual_share"].map(ui.fmt_pct),
                "Average minutes": months["avg_duration_minutes"].round(1),
                "Median minutes": months["median_duration_minutes"].round(1),
            }
        ),
        hide_index=True,
        width="stretch",
    )


@st.fragment(run_every=30)
def today_vs_usual() -> None:
    st.subheader("Today compared with a usual day")
    today = serving.table("mart_trends__today_vs_usual", order_by="hour_start_ny")
    if today is None or today.empty:
        ui.not_loaded("Today's live estimate")
        return
    ui.as_of(today["as_of_ny"].iloc[0], "Data as of (latest GBFS snapshot)")
    last_history = today["history_last_date"].dropna()
    history_text = f"{last_history.iloc[0]:%d %B %Y}" if len(last_history) else "October 2026"
    st.caption(
        "Today's departures are estimated from the live feed: the sum, over stations, of each fall in available "
        "bikes between two snapshots one minute apart. It is a lower bound (a rental and a return at the same "
        "station within a minute cancel out) and also counts bikes removed by rebalancing trucks. The usual day is "
        f"the average for this weekday and hour over the trip history, which ends on {history_text}: there is no "
        "November or December history, so the comparison mixes seasons."
    )
    fig = go.Figure()
    fig.add_bar(
        x=today["hour_start_ny"],
        y=today["estimated_departures"],
        name="Today (live estimate, lower bound)",
        marker_color="rgb(37,125,224)",
    )
    fig.add_scatter(
        x=today["hour_start_ny"],
        y=today["usual_departures"],
        name="Usual for this weekday and hour",
        mode="lines+markers",
        line=dict(color="rgb(244,114,48)", width=2),
        marker=dict(size=8),
    )
    fig.update_layout(
        height=340,
        margin=dict(t=30, b=10),
        yaxis_title="Departures per hour",
        xaxis_title="Hour (New York)",
        legend=dict(orientation="h", y=1.12),
        hovermode="x unified",
    )
    st.plotly_chart(fig, width="stretch")
    st.caption("The first hour after collection started and the current hour are partial (see the table).")
    with st.expander("Table view"):
        st.dataframe(today.drop(columns=["as_of_ny"]), hide_index=True, width="stretch")


today_vs_usual()
ui.published_caption()
