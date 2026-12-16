"""Review plantar pressure and IMU signals from the current sensor stream."""

from __future__ import annotations

import streamlit as st

import config
from modules.sensor_manager import SensorManager
from utils.demo_alarm import render_shoe_command
from utils.helpers import get_database, plot_foot_pressure_map, plot_pressure_channels
from utils.monitor_layout import refresh_monitor_view, render_raw_motion, render_simulation_control_bar
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
sm: SensorManager = st.session_state.sensor_manager

render_page_heading("Live sensors")
render_simulation_control_bar(start_key="live_start_btn", stop_key="live_stop_btn", step_key="live_step_btn")


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_live_body() -> None:
    df, _prediction, decision = refresh_monitor_view()
    render_shoe_command(decision)
    latest = sm.get_latest_sample()
    regions = [("Heel", "heel"), ("Mid-foot", "mid"), ("Toe", "toe")]
    render_readouts(
        *((label, f"{float(latest[key]):.0f} kPa" if latest else "—") for label, key in regions),
        ("Latest decision", decision.decision_status if decision else "—"),
    )

    if sm.last_errors:
        st.warning("Serial warnings: " + " · ".join(sm.last_errors[:3]))

    pressure_tab, motion_tab = st.tabs(["Pressure", "Motion"])
    with pressure_tab:
        with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
            unit_mode = st.segmented_control(
                "Trace units",
                options=["Raw (kPa)", "Normalized (0-1)"],
                default="Raw (kPa)",
                key="live_unit_mode",
            )
        if latest:
            trace, map_view = st.columns([2, 1])
            with trace:
                samples = df.tail(150)
                render_section("Pressure trace", f"{len(samples)} samples")
                fig = plot_pressure_channels(samples, normalized=unit_mode == "Normalized (0-1)", height=370)
                st.plotly_chart(fig.update_layout(title_text=" "), width="stretch")
            with map_view:
                render_section("Latest foot pressure")
                fig = plot_foot_pressure_map(*(float(latest[key]) for _, key in regions), height=370)
                st.plotly_chart(fig.update_layout(title_text=" "), width="stretch")
        else:
            st.info("Start the stream or step once to see pressure readings.")

    with motion_tab:
        render_raw_motion(df, include_charts=True, expander=False)

    with st.expander("Sampling and buffer"):
        if sm.mode == "SIMULATION":
            sim_hz = st.slider(
                "Simulation rate (Hz)", 10, 50, int(sm.simulator.sampling_hz), 5, key="live_hz_slider"
            )
            if sim_hz != sm.simulator.sampling_hz:
                sm.simulator.set_sampling_hz(sim_hz)
                db.update_setting("sampling_hz", str(sim_hz))
        else:
            st.caption(f"Hardware target: {config.HARDWARE_TARGET_HZ} Hz.")
        if st.button("Reset buffer", key="live_reset_btn"):
            sm.is_monitoring = False
            sm.reset_buffer()
            st.session_state.last_prediction = None
            st.session_state.last_decision = None
            st.rerun()


render_live_body()
