"""Live board: network state now, station map, longest empty and full stations."""

import pandas as pd
import pydeck as pdk
import serving
import streamlit as st
import ui

st.title("Live board")
st.caption("Refreshes every 30 seconds. Source: GBFS station_status, collected every minute.")


@st.fragment(run_every=30)
def live_board() -> None:
    network = serving.table("mart_live__network_status")
    stations = serving.table("mart_live__station_current")
    if network is None or network.empty or stations is None:
        ui.not_loaded("Live station data")
        return
    n = network.iloc[0]
    ui.as_of(n["as_of_ny"], "Data as of (latest GBFS snapshot)")

    st.subheader("Stations out of service now")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Empty stations", ui.fmt_int(n["empty_stations"]), help="Renting stations with no bike available."
    )
    c2.metric("Full stations", ui.fmt_int(n["full_stations"]), help="Returning stations with no free dock.")
    c3.metric(
        "Empty or full, share of active stations",
        ui.fmt_pct(n["share_out_of_service"]),
        help="(empty + full) / active stations. Active = installed and renting or returning.",
    )
    c4.metric(
        "Active stations",
        ui.fmt_int(n["active_stations"]),
        help=f"{ui.fmt_int(n['inactive_stations'])} more are out of service.",
    )

    st.subheader("Fleet")
    f1, f2, f3, f4, f5 = st.columns(5)
    f1.metric("Bikes docked", ui.fmt_int(n["bikes_docked"]), help="Rentable plus disabled bikes at stations.")
    f2.metric("Bikes available to rent", ui.fmt_int(n["bikes_available"]))
    f3.metric("E-bike share of available bikes", ui.fmt_pct(n["ebike_share_of_available"]))
    f4.metric("Disabled bikes", ui.fmt_int(n["bikes_disabled"]))
    f5.metric("Disabled docks", ui.fmt_int(n["docks_disabled"]))

    st.subheader("Station map")
    shown = st.multiselect(
        "States shown",
        options=list(ui.STATE_LABELS),
        default=["empty", "full", "ok", "inactive"],
        format_func=lambda s: ui.STATE_LABELS[s],
        key="live_states",
    )
    data = stations[stations["station_state"].isin(shown)].copy()
    data["color"] = data["station_state"].map(ui.STATE_COLORS)
    data["state_label"] = data["station_state"].map(ui.STATE_LABELS)
    data["time_in_state"] = [
        ui.fmt_minutes(m, lb) for m, lb in zip(data["minutes_in_state"], data["is_duration_lower_bound"])
    ]
    layer = pdk.Layer(
        "ScatterplotLayer",
        data=data[
            [
                "longitude",
                "latitude",
                "color",
                "station_name",
                "state_label",
                "num_bikes_available",
                "num_docks_available",
                "time_in_state",
            ]
        ],
        get_position="[longitude, latitude]",
        get_fill_color="color",
        get_radius=45,
        radius_min_pixels=2,
        radius_max_pixels=8,
        pickable=True,
    )
    st.pydeck_chart(
        pdk.Deck(
            layers=[layer],
            initial_view_state=pdk.ViewState(latitude=40.73, longitude=-73.95, zoom=10.8),
            tooltip={
                "text": "{station_name}\n{state_label} for {time_in_state}\n"
                "Bikes {num_bikes_available}, free docks {num_docks_available}"
            },
        ),
        height=520,
    )
    ui.legend({k: ui.STATE_COLORS[k] for k in shown}, ui.STATE_LABELS)

    st.subheader("Longest-empty and longest-full stations")
    st.caption(
        'Time since the station entered its current state. "At least" means the state already held '
        "when collection started, so the real duration is longer."
    )
    left, right = st.columns(2)
    for column, state, title in ((left, "empty", "Longest empty"), (right, "full", "Longest full")):
        subset = (
            stations[stations["station_state"] == state]
            .sort_values("minutes_in_state", ascending=False)
            .head(15)
        )
        column.markdown(f"**{title}** ({len(stations[stations['station_state'] == state])} stations)")
        column.dataframe(
            pd.DataFrame(
                {
                    "Station": subset["station_name"],
                    "Time in state": [
                        ui.fmt_minutes(m, lb)
                        for m, lb in zip(subset["minutes_in_state"], subset["is_duration_lower_bound"])
                    ],
                    "Since (NY)": subset["state_since_ny"].dt.strftime("%H:%M"),
                    "Capacity": subset["capacity"],
                }
            ),
            hide_index=True,
            width="stretch",
        )

    with st.expander("All stations (table view of the map)"):
        st.dataframe(
            stations[
                [
                    "station_name",
                    "short_name",
                    "station_state",
                    "num_bikes_available",
                    "num_ebikes_available",
                    "num_docks_available",
                    "num_bikes_disabled",
                    "fill_ratio",
                    "minutes_in_state",
                    "is_duration_lower_bound",
                    "is_report_stale",
                ]
            ].sort_values("station_name"),
            hide_index=True,
            width="stretch",
        )
    ui.published_caption()


live_board()
