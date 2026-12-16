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
from utils.helpers import format_uptime, get_active_user, get_ai_model, get_database, init_session_state
from utils.styles import inject_custom_css, render_top_header

st.set_page_config(
    page_title="SafeStep AI | Smart Safety Footwear",
    page_icon=":material/shield:",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_custom_css()
init_session_state()

db = get_database()
model = get_ai_model()
active_user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager

if config.LOGO_PATH.exists():
    st.logo(str(config.LOGO_PATH), size="large")

# Define multi-page navigation in logical operational order
if not st.session_state.logged_in:
    pages = {
        "Access": [
            st.Page("app_pages/user_profiles.py", title="Login & User Access", icon=":material/login:", default=True),
        ],
        "Explore Prototype": [
            st.Page("app_pages/dashboard.py", title="Main Dashboard", icon=":material/dashboard:"),
            st.Page("app_pages/live_monitoring.py", title="Live Sensor Monitoring", icon=":material/sensors:"),
            st.Page("app_pages/calibration.py", title="Adaptive Calibration", icon=":material/tune:"),
            st.Page("app_pages/ai_detection.py", title="AI & Hazard Detection", icon=":material/psychology:"),
            st.Page("app_pages/adaptive_fit.py", title="AdaptiveFit Manager", icon=":material/footprint:"),
            st.Page("app_pages/alert_history.py", title="Alert History & Reports", icon=":material/notifications_active:"),
            st.Page("app_pages/analytics.py", title="Performance Analytics", icon=":material/analytics:"),
            st.Page("app_pages/settings.py", title="Hardware & Settings", icon=":material/settings:"),
        ],
    }
else:
    pages = {
        "Monitoring": [
            st.Page("app_pages/dashboard.py", title="Main Dashboard", icon=":material/dashboard:", default=True),
            st.Page("app_pages/live_monitoring.py", title="Live Sensor Monitoring", icon=":material/sensors:"),
            st.Page("app_pages/ai_detection.py", title="AI & Hazard Detection", icon=":material/psychology:"),
        ],
        "Personalization": [
            st.Page("app_pages/calibration.py", title="Adaptive Calibration", icon=":material/tune:"),
            st.Page("app_pages/adaptive_fit.py", title="AdaptiveFit Manager", icon=":material/footprint:"),
            st.Page("app_pages/user_profiles.py", title="User Profiles & Access", icon=":material/person:"),
        ],
        "Operations & Logs": [
            st.Page("app_pages/alert_history.py", title="Alert History & Reports", icon=":material/notifications_active:"),
            st.Page("app_pages/analytics.py", title="Performance Analytics", icon=":material/analytics:"),
            st.Page("app_pages/settings.py", title="Hardware & Settings", icon=":material/settings:"),
        ],
    }

current_page = st.navigation(pages, position="sidebar")

# Persistent Sidebar Telemetry & Profile Card
with st.sidebar:
    st.markdown(f"### {config.APP_NAME}")
    st.caption("Adaptive Safety Footwear Platform")

    users = db.list_users()
    if users:
        user_map = {u["user_id"]: f"{u['name']} ({u['calibration_status']})" for u in users}
        user_ids = list(user_map.keys())
        current_uid = st.session_state.active_user_id
        idx = user_ids.index(current_uid) if current_uid in user_ids else 0
        selected_uid = st.selectbox(
            "Active User Profile",
            options=user_ids,
            index=idx,
            format_func=lambda uid: user_map[uid],
            key="sidebar_user_selector",
        )
        if selected_uid != st.session_state.active_user_id:
            st.session_state.active_user_id = selected_uid
            st.session_state.logged_in = True
            active_user = db.get_user(selected_uid)
            st.rerun()

    with st.container(border=True):
        mode_badge = "blue" if sm.mode == "HARDWARE" else "violet"
        st.markdown(f"**Mode:** :{mode_badge}-badge[{sm.mode} MODE]")
        st.caption(f"Connection: {sm.connection_status_label()}")
        if active_user:
            cal_color = "green" if active_user["calibration_status"] == "Calibrated" else "orange"
            st.markdown(f"**Calibration:** :{cal_color}-badge[{active_user['calibration_status']}]")
            st.caption(f"AdaptiveFit: {active_user['fit_state']} | Uptime: {format_uptime(st.session_state.app_start_mono)}")

    if st.session_state.logged_in:
        if st.button("Switch / Lock Session", icon=":material/logout:", width="stretch"):
            st.session_state.logged_in = False
            sm.is_monitoring = False
            st.rerun()

# Persistent Top Header
summary = compute_monitoring_summary(db, user_id=active_user["user_id"] if active_user else None)
render_top_header(
    page_title=current_page.title,
    user=active_user,
    mode=sm.mode,
    connection_label=sm.connection_status_label(),
    unack_alerts=summary["unacknowledged_alerts"],
)

current_page.run()
