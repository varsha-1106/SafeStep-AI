"""SafeStep AI — Main Streamlit Application Entry Point."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# Ensure project root is on sys.path for clean imports across app_pages/
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config
from modules.analytics import compute_monitoring_summary
from modules.sensor_manager import SensorManager
from utils.helpers import get_active_user, get_database, init_session_state
from utils.demo_alarm import arm_demo_audio
from utils.styles import inject_custom_css, render_top_header

st.set_page_config(
    page_title="SafeStep AI | Smart Safety Footwear",
    page_icon=":material/shield:",
    layout="wide",
    initial_sidebar_state="auto",
)

inject_custom_css()
arm_demo_audio()
# A redeploy can delete data/ under a running process, which keeps its cached database
# manager and already imported modules. Only this script is re-read, so recover here.
if not config.DB_PATH.exists():
    get_database.clear()
    get_database()
init_session_state()

db = get_database()
active_user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager

if config.LOGO_PATH.exists():
    st.logo(str(config.LOGO_PATH), size="large")

pages = {
    "Monitoring": [
        st.Page("app_pages/dashboard.py", title="Overview", icon=":material/dashboard:", default=True),
        st.Page("app_pages/live_monitoring.py", title="Live sensors", icon=":material/sensors:"),
        st.Page("app_pages/ai_detection.py", title="Detection review", icon=":material/psychology:"),
    ],
    "Wearers": [
        st.Page("app_pages/user_profiles.py", title="Wearer profiles", icon=":material/person:"),
        st.Page("app_pages/calibration.py", title="Walking baseline", icon=":material/tune:"),
        st.Page("app_pages/adaptive_fit.py", title="Sole adjustment", icon=":material/footprint:"),
    ],
    "Operations": [
        st.Page("app_pages/alert_history.py", title="Alert log", icon=":material/notifications_active:"),
        st.Page("app_pages/analytics.py", title="Performance", icon=":material/analytics:"),
        st.Page("app_pages/settings.py", title="Device settings", icon=":material/settings:"),
    ],
}

current_page = st.navigation(pages, position="sidebar")

# Sidebar: who is being monitored, and one quiet line of device state.
with st.sidebar:
    users = db.list_users()
    if users:
        user_map = {u["user_id"]: u["name"] for u in users}
        user_ids = list(user_map.keys())
        current_uid = st.session_state.active_user_id
        st.session_state.sidebar_user_selector = current_uid if current_uid in user_ids else user_ids[0]

        def select_wearer() -> None:
            st.session_state.active_user_id = st.session_state.sidebar_user_selector

        st.selectbox(
            "Wearer",
            options=user_ids,
            format_func=lambda uid: user_map[uid],
            key="sidebar_user_selector",
            on_change=select_wearer,
        )
    if active_user:
        st.caption(f"{active_user['calibration_status']} · {active_user['fit_state']} fit")

# Persistent Top Header
summary = compute_monitoring_summary(db, user_id=active_user["user_id"] if active_user else None)
render_top_header(
    page_title=next(group for group, entries in pages.items() if current_page in entries),
    user=active_user,
    mode=sm.mode,
    connection_label=sm.connection_status_label(),
    unack_alerts=summary["unacknowledged_alerts"],
)

current_page.run()
