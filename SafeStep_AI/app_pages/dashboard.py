"""Main dashboard: one hero status beside the 3D view, details below the fold."""

from __future__ import annotations

import streamlit as st

from modules.sensor_manager import SensorManager
from utils.gait_view import VIEWS, render_gait_view
from utils.monitor_layout import (
    refresh_monitor_view,
    render_details,
    render_simulation_control_bar,
    render_status_hero_for,
)
from utils.styles import render_section

sm: SensorManager = st.session_state.sensor_manager

render_simulation_control_bar(
    start_key="dash_start", stop_key="dash_stop", step_key="dash_step", preview=True, view_key="dash_view_mode"
)


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_dashboard_body() -> None:
    _, prediction, decision = refresh_monitor_view()

    hero, stage = st.columns([0.92, 1.5], gap="medium")
    with hero:
        render_status_hero_for(decision, prediction)
    with stage:
        choice = st.session_state.get("dash_view_mode") or "Walker view"
        render_gait_view(
            sm.get_latest_sample(),
            decision,
            sm.simulator.scenario,
            view=VIEWS[choice],
            key="dash_view",
            height=520,
        )



@st.fragment(run_every="3s" if sm.is_monitoring else None)
def render_dashboard_details() -> None:
    """Separate from the live view so drawing charts never holds up the walker or Pause."""
    render_section("Details", "Exact numbers, charts and the alarm rules")
    render_details(sm.get_buffer_df(), st.session_state.last_decision, st.session_state.last_prediction)


render_dashboard_body()
render_dashboard_details()
