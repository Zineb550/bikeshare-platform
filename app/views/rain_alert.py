"""Rain alert: does a pre-rain rush exist, and which stations to free before the next rain."""

import pandas as pd
import plotly.graph_objects as go
import serving
import streamlit as st
import ui

st.title("Pre-rain rush alert")
params = ui.parameters()
st.caption(
    f"Rain onset: a dry hour (precipitation at most {params.get('dry_hour_max_precip_mm')} mm) followed by a rainy "
    f"hour (at least {params.get('rainy_hour_min_precip_mm')} mm). The question: do riders return more bikes than "
    "usual in the dry hour just before rain starts, filling stations?"
)

st.subheader("What the history shows")
network = serving.table("mart_rain__network_uplift")
if network is None or network.empty or network["onsets"].fillna(0).sum() == 0:
    ui.not_loaded("The rain onset analysis")
else:
    overall = network[network["day_type"] == "all"].iloc[0]
    uplift = overall["network_uplift"]
    if pd.notna(uplift) and uplift > 1:
        st.write(
            f"Measured over {ui.fmt_int(overall['onsets'])} rain onsets in the history, network arrivals in the hour "
            f"before rain were {ui.fmt_pct(uplift - 1)} above the usual level for that weekday and hour."
        )
    else:
        st.write(
            f"No pre-rain rush at network level. Over {ui.fmt_int(overall['onsets'])} rain onsets, arrivals in the hour "
            f"before rain were {ui.fmt_pct(uplift)} of the usual level for that weekday and hour. Some stations may "
            "still show an uplift (below), but the network as a whole does not."
        )
    st.dataframe(
        pd.DataFrame(
            {
                "Day type": network["day_type"],
                "Rain onsets": network["onsets"],
                "Arrivals in the hour before rain": network["actual_arrivals"].map(ui.fmt_int),
                "Usual arrivals for those hours": network["expected_arrivals"].map(ui.fmt_int),
                "Ratio (uplift)": network["network_uplift"].round(3),
                "Onsets above usual": network["share_of_onsets_above_usual"].map(ui.fmt_pct),
            }
        ),
        hide_index=True,
        width="stretch",
    )
    events = serving.table("mart_rain__onset_events", order_by="pre_onset_hour_ny")
    if events is not None and not events.empty:
        fig = go.Figure(go.Histogram(x=events["network_uplift"], nbinsx=30, marker_color="rgb(37,125,224)"))
        fig.add_vline(x=1, line_dash="dash", line_color="rgb(102,102,102)")
        fig.update_layout(
            height=280,
            margin=dict(t=40, b=10),
            title="Uplift per rain onset (1 = usual)",
            xaxis_title="Arrivals before rain / usual arrivals",
            yaxis_title="Rain onsets",
        )
        st.plotly_chart(fig, width="stretch")
    stations = serving.query(
        "SELECT station_name, onsets_observed, actual_arrivals, expected_arrivals, uplift"
        " FROM mart_rain__onset_uplift_station WHERE is_uplift_reliable ORDER BY uplift DESC LIMIT 15"
    )
    if stations is not None and not stations.empty:
        with st.expander("Stations with the highest pre-rain uplift (enough data only)"):
            st.dataframe(stations.round(2), hide_index=True, width="stretch")


@st.fragment(run_every=30)
def live_alert() -> None:
    st.subheader("Next hours")
    outlook = serving.table("mart_rain__forecast_outlook", order_by="hour_start_ny")
    if outlook is None or outlook.empty:
        ui.not_loaded("The weather forecast")
        return
    ui.as_of(outlook["as_of_ny"].iloc[0], "Data as of (latest GBFS snapshot)")
    colors = ["rgb(244,114,48)" if c == "rainy" else "rgb(37,125,224)" for c in outlook["weather_class"]]
    fig = go.Figure(
        go.Bar(
            x=outlook["hour_start_ny"],
            y=outlook["precipitation_mm"],
            marker_color=colors,
            name="Precipitation",
        )
    )
    rainy_threshold = float(params.get("rainy_hour_min_precip_mm", 0.5))
    fig.add_hline(
        y=rainy_threshold,
        line_dash="dash",
        line_color="rgb(102,102,102)",
        annotation_text="rainy hour threshold",
    )
    fig.update_layout(
        height=260,
        margin=dict(t=40, b=10),
        yaxis_title="mm per hour",
        xaxis_title="Hour (New York)",
        title="Precipitation forecast (Open-Meteo)",
        yaxis_rangemode="tozero",
    )
    st.plotly_chart(fig, width="stretch")
    ui.legend({"rainy hour": ui.ORANGE, "dry or light": ui.BLUE})

    onsets = outlook[
        outlook["is_rain_onset"] & (outlook["hour_start_ny"] > outlook["as_of_ny"].dt.floor("h"))
    ]
    if onsets.empty:
        st.write(
            f"No rain onset forecast in the next {params.get('rain_alert_horizon_hours', 12)} hours. No alert."
        )
        return
    onset = onsets["hour_start_ny"].iloc[0]
    alert = serving.table("mart_rain__alert_stations", order_by="docks_to_free DESC")
    st.warning(
        f"Rain forecast to start at {onset:%H:%M} New York time. Expected rush: {onset - pd.Timedelta(hours=1):%H:%M} to {onset:%H:%M}."
    )
    if alert is None or alert.empty:
        st.write(
            f"No station is both at least {ui.fmt_pct(float(params.get('rain_alert_min_fill_ratio', 0.8)), 0)} full "
            "and historically busier before rain. Nothing to free."
        )
        return
    st.caption(
        "Stations at least "
        f"{ui.fmt_pct(float(params.get('rain_alert_min_fill_ratio', 0.8)), 0)} full whose arrivals rise before rain "
        "(uplift above 1). Uplift is the station's own when it has enough history, else the network value. "
        "Extra arrivals = usual arrivals x (uplift - 1). Docks to free = usual arrivals x uplift - free docks now."
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Station": alert["station_name"],
                "Fill now": alert["fill_ratio"].map(ui.fmt_pct),
                "Free docks now": alert["num_docks_available"],
                "Usual arrivals before rain": alert["expected_arrivals"].round(1),
                "Uplift": alert["uplift_used"].round(2),
                "Uplift from": alert["uplift_source"],
                "Expected extra arrivals": alert["expected_extra_arrivals"].round(1),
                "Docks to free": alert["docks_to_free"],
            }
        ),
        hide_index=True,
        width="stretch",
    )


live_alert()
ui.published_caption()
