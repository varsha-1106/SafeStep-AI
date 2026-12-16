"""Live plantar pressure and motion. Same status layout as the dashboard."""

from __future__ import annotations

import streamlit as st

import config
from modules.sensor_manager import SensorManager
from utils.helpers import get_database, plot_foot_pressure_map, plot_pressure_channels
from utils.monitor_layout import refresh_monitor_view, render_gait_focus, render_raw_motion, render_simulation_control_bar

db = get_database()
sm: SensorManager = st.session_state.sensor_manager

render_simulation_control_bar(start_key="live_start_btn", stop_key="live_stop_btn", step_key="live_step_btn")


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_live_body() -> None:
    df, prediction, decision = refresh_monitor_view()
    render_gait_focus(decision, prediction)

    if sm.last_errors:
        st.warning("Hardware serial warnings: " + " | ".join(sm.last_errors[:3]))

    with st.container(border=True):
        rate_col, unit_col, reset_col = st.columns([1.2, 1.3, 0.8], vertical_alignment="bottom")
        with rate_col:
            sim_hz = st.slider(
                "Sampling rate (Hz)",
                min_value=10,
                max_value=50,
                value=int(sm.simulator.sampling_hz),
                step=5,
                key="live_hz_slider",
            )
            if sim_hz != sm.simulator.sampling_hz:
                sm.simulator.set_sampling_hz(sim_hz)
                db.update_setting("sampling_hz", str(sim_hz))
        with unit_col:
            unit_mode = st.segmented_control(
                "Pressure display",
                options=["Raw (kPa)", "Normalized (0-1)"],
                default="Raw (kPa)",
                key="live_unit_mode",
            )
        with reset_col:
            if st.button("Reset buffer", icon=":material/restart_alt:", key="live_reset_btn", width="stretch"):
                sm.is_monitoring = False
                sm.reset_buffer()
                st.session_state.last_prediction = None
                st.session_state.last_decision = None
                st.rerun()

    normalized = unit_mode == "Normalized (0-1)"
    latest = sm.get_latest_sample()
    chart_left, chart_right = st.columns([1.35, 1.0])
    with chart_left:
        with st.container(border=True):
            st.plotly_chart(plot_pressure_channels(df.tail(150), normalized=normalized, height=300), width="stretch")
    with chart_right:
        heel = float(latest["heel"]) if latest else 0.0
        mid = float(latest["mid"]) if latest else 0.0
        toe = float(latest["toe"]) if latest else 0.0
        with st.container(border=True):
            st.plotly_chart(plot_foot_pressure_map(heel, mid, toe, height=300), width="stretch")

    render_raw_motion(df, include_charts=True)
    st.caption(f"Hardware target sampling is {config.HARDWARE_TARGET_HZ} Hz. Displayed samples follow the selected rate.")


render_live_body()
