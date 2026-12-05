"""Citi Bike operations dashboard (Streamlit entry point).

Run from the repository root:  streamlit run app/streamlit_app.py
Reads only data/serving/serving.duckdb (or SERVING_PATH), read-only.
"""

import os
import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from common.logging_setup import setup_logging  # noqa: E402


@st.cache_resource
def _configure_logging() -> None:
    """Once per server process: log to stdout and logs/dashboard.log like every service."""
    log_dir = Path(os.environ.get("LOG_DIR") or REPO_ROOT / "logs")
    setup_logging("dashboard", log_dir if log_dir.is_absolute() else REPO_ROOT / log_dir).info(
        "dashboard started"
    )


_configure_logging()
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
