"""Module 3: Live Sensor Monitoring (3x FSR + MPU6050 6-Axis IMU)."""

from __future__ import annotations

import streamlit as st

import config
from modules.sensor_manager import SensorManager
from utils.helpers import (
    get_active_user,
    get_database,
    plot_foot_pressure_map,
    plot_imu_accel,
    plot_imu_gyro,
    plot_pressure_channels,
    run_live_pipeline_step,
)

db = get_database()
user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager

st.subheader("Live FSR Pressure & MPU6050 Motion Telemetry", icon=":material/sensors:")
if sm.mode == "SIMULATION":
    st.caption(
        f"Operating in Software Simulation Mode (display cadence ~1.25s; hardware target sampling: "
        f"{config.HARDWARE_TARGET_HZ} Hz). Readings shown below are simulated, not physical hardware measurements."
    )
else:
    st.caption("Operating in ESP32 Hardware Mode via PySerial COM telemetry stream.")

with st.container(border=True):
    c1, c2, c3, c4 = st.columns([1.4, 1.0, 1.0, 1.4])
    with c1:
        scenario = st.selectbox(
            "Gait Simulation Scenario",
            options=config.SIMULATION_SCENARIOS,
            index=config.SIMULATION_SCENARIOS.index(sm.simulator.scenario),
            disabled=(sm.mode == "HARDWARE"),
            key="live_scenario_select",
        )
        if scenario != sm.simulator.scenario:
            sm.simulator.set_scenario(scenario)
    with c2:
        sim_hz = st.slider(
            "Sampling Rate (Hz)",
            min_value=10,
            max_value=50,
            value=int(sm.simulator.sampling_hz),
            step=5,
            key="live_hz_slider",
        )
        if sim_hz != sm.simulator.sampling_hz:
            sm.simulator.set_sampling_hz(sim_hz)
            db.update_setting("sampling_hz", str(sim_hz))
    with c3:
        unit_mode = st.segmented_control(
            "Pressure Display",
            options=["Raw (kPa)", "Normalized (0-1)"],
            default="Raw (kPa)",
            key="live_unit_mode",
        )
    with c4:
        st.caption("Stream Controls")
        with st.container(horizontal=True):
            if not sm.is_monitoring:
                if st.button("Start Monitoring", type="primary", icon=":material/play_arrow:", key="live_start_btn"):
                    sm.is_monitoring = True
                    run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
                    st.rerun()
            else:
                if st.button("Stop Monitoring", type="secondary", icon=":material/stop:", key="live_stop_btn"):
                    sm.is_monitoring = False
                    st.rerun()
            if st.button("Reset", icon=":material/restart_alt:", key="live_reset_btn"):
                sm.is_monitoring = False
                sm.reset_buffer()
                st.session_state.last_prediction = None
                st.session_state.last_decision = None
                st.rerun()


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_live_charts() -> None:
    if sm.is_monitoring:
        df, _, decision = run_live_pipeline_step(batch_size=10, log_to_db=True)
    else:
        df = sm.get_buffer_df()
        decision = st.session_state.last_decision

    if sm.last_errors:
        st.warning("Hardware serial warnings: " + " | ".join(sm.last_errors[:3]))

    latest = sm.get_latest_sample()
    normalized = (unit_mode == "Normalized (0-1)")

    col_left, col_right = st.columns([1.7, 1.0])
    with col_left:
        with st.container(border=True):
            st.plotly_chart(plot_pressure_channels(df.tail(150), normalized=normalized, height=300), width="stretch")
    with col_right:
        with st.container(border=True):
            h_val = latest["heel"] if latest else 0.0
            m_val = latest["mid"] if latest else 0.0
            t_val = latest["toe"] if latest else 0.0
            st.plotly_chart(plot_foot_pressure_map(h_val, m_val, t_val, height=300), width="stretch")

    col_a, col_g = st.columns(2)
    with col_a:
        with st.container(border=True):
            st.plotly_chart(plot_imu_accel(df.tail(150), height=280), width="stretch")
    with col_g:
        with st.container(border=True):
            st.plotly_chart(plot_imu_gyro(df.tail(150), height=280), width="stretch")

    with st.container(border=True):
        st.markdown("**Recent Sensor Readings Buffer** (Pressure: kPa | Accel: m/s² | Gyro: rad/s)")
        if not df.empty:
            cols_show = ["timestamp", "source_mode", "scenario", "heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz"]
            st.dataframe(df[cols_show].tail(15).iloc[::-1], hide_index=True)
        else:
            st.caption("Buffer is empty. Click **Start Monitoring** to begin acquiring sensor packets.")


render_live_charts()
