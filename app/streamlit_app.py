"""Citi Bike operations dashboard (Streamlit entry point).

Run from the repository root:  streamlit run app/streamlit_app.py
Reads only data/serving/serving.duckdb (or SERVING_PATH), read-only.
"""
import streamlit as st

st.set_page_config(page_title="Citi Bike operations", layout="wide")

pages = [
    st.Page("views/live_board.py", title="Live board", default=True),
    st.Page("views/actions.py", title="Actions"),
    st.Page("views/demand.py", title="Demand"),
    st.Page("views/trends.py", title="Trends"),
    st.Page("views/rain_alert.py", title="Rain alert"),
    st.Page("views/data_quality.py", title="Data quality"),
]
st.navigation(pages).run()
