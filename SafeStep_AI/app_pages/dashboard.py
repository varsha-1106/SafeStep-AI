"""Module 2: Main Operational Dashboard."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.analytics import compute_monitoring_summary
from modules.sensor_manager import SensorManager
from utils.helpers import (
    format_uptime,
    get_active_user,
    get_ai_model,
    get_database,
    plot_imu_accel,
    plot_pressure_channels,
    plot_risk_trend,
    run_live_pipeline_step,
)

db = get_database()
model = get_ai_model()
user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager

# Control bar for simulation/monitoring right from the Main Dashboard
with st.container(border=True):
    ctrl_left, ctrl_mid, ctrl_right = st.columns([1.4, 1.4, 1.2])
    with ctrl_left:
        scenario = st.selectbox(
            "Simulation Gait Scenario",
            options=config.SIMULATION_SCENARIOS,
            index=config.SIMULATION_SCENARIOS.index(sm.simulator.scenario),
            key="dash_scenario_select",
            disabled=(sm.mode == "HARDWARE"),
        )
        if scenario != sm.simulator.scenario:
            sm.simulator.set_scenario(scenario)
    with ctrl_mid:
        st.caption("Telemetry Controls")
        with st.container(horizontal=True):
            if not sm.is_monitoring:
                if st.button("Start Simulation", type="primary", icon=":material/play_arrow:", key="dash_start"):
                    sm.is_monitoring = True
                    run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
                    st.rerun()
            else:
                if st.button("Stop Simulation", type="secondary", icon=":material/stop:", key="dash_stop"):
                    sm.is_monitoring = False
                    st.rerun()
            if st.button("Step Window", icon=":material/step_over:", key="dash_step"):
                run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
                st.rerun()
    with ctrl_right:
        st.caption("System Overview")
        model_badge = ":green-badge[Loaded]" if model.is_loaded else ":red-badge[Missing]"
        cal_txt = user["calibration_status"] if user else "Unknown"
        cal_badge = ":green-badge[Calibrated]" if cal_txt == "Calibrated" else ":orange-badge[Not Calibrated]"
        st.markdown(f"AI Model: {model_badge} &nbsp; Baseline: {cal_badge}")
        st.caption(f"Uptime: {format_uptime(st.session_state.app_start_mono)} | Sensor Mode: {sm.mode}")


@st.fragment(run_every="1.5s" if sm.is_monitoring else None)
def render_live_dashboard_section() -> None:
    active_u = get_active_user()
    if sm.is_monitoring:
        df, prediction, decision = run_live_pipeline_step(batch_size=10, log_to_db=True)
    else:
        df = sm.get_buffer_df()
        prediction = st.session_state.last_prediction
        decision = st.session_state.last_decision

    uid = active_u["user_id"] if active_u else None
    summary = compute_monitoring_summary(db, user_id=uid)
    cal = db.get_active_calibration(uid) if uid else None
    last_cal_time = cal["created_at"] if cal else "Never"

    risk_val = f"{decision.risk_score:.1f}%" if decision else "0.0%"
    cls_val = decision.decision_status if decision else "IDLE"
    avg_p = f"{df['pressure_avg'].mean():.1f} kPa" if not df.empty else "0.0 kPa"

    # Key Performance Cards
    with st.container(horizontal=True):
        st.metric("Current Slip-Risk Score", risk_val, delta=decision.indicator_color if decision else None, border=True)
        st.metric("Walking Classification", cls_val, delta=prediction["class_label"] if prediction else "Awaiting stream", border=True)
        st.metric("Total Alerts", str(summary["total_alerts"]), delta=f"{summary['unacknowledged_alerts']} active", border=True)
        st.metric("Average Pressure", avg_p, border=True)
        st.metric("Last Calibration", last_cal_time, border=True)
        st.metric("System Uptime", format_uptime(st.session_state.app_start_mono), border=True)

    # Sensor Summary Strip
    latest = sm.get_latest_sample()
    with st.container(border=True):
        st.markdown("**Live Sensor Channel Summary**")
        if latest:
            s_cols = st.columns(9)
            readings_view = [
                ("Heel (kPa)", f"{latest['heel']:.1f}"),
                ("Mid (kPa)", f"{latest['mid']:.1f}"),
                ("Toe (kPa)", f"{latest['toe']:.1f}"),
                ("Accel X", f"{latest['ax']:.2f}"),
                ("Accel Y", f"{latest['ay']:.2f}"),
                ("Accel Z", f"{latest['az']:.2f}"),
                ("Gyro X", f"{latest['gx']:.2f}"),
                ("Gyro Y", f"{latest['gy']:.2f}"),
                ("Gyro Z", f"{latest['gz']:.2f}"),
            ]
            for col, (lbl, val) in zip(s_cols, readings_view):
                col.metric(lbl, val)
        else:
            st.caption("Press **Start Simulation** or **Step Window** to stream simulated FSR + MPU6050 telemetry.")

    # Charts Row 1
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.plotly_chart(plot_pressure_channels(df.tail(120), height=280), width="stretch")
    with c2:
        with st.container(border=True):
            st.plotly_chart(plot_imu_accel(df.tail(120), height=280), width="stretch")

    # Charts Row 2: Risk trend + Walking pattern history & Alert summary
    c3, c4 = st.columns([1.2, 1.0])
    with c3:
        with st.container(border=True):
            st.plotly_chart(
                plot_risk_trend(summary["predictions_df"], risk_threshold=st.session_state.risk_engine.risk_threshold, height=280),
                width="stretch",
            )
    with c4:
        with st.container(border=True):
            st.markdown("**Recent Walking Pattern & Alert Summary**")
            pred_df = summary["predictions_df"]
            if not pred_df.empty:
                show_df = pred_df[["timestamp", "scenario", "decision_status", "risk_prob", "confidence"]].head(8).copy()
                show_df["risk_prob"] = (show_df["risk_prob"] * 100.0).round(1)
                show_df["confidence"] = (show_df["confidence"] * 100.0).round(1)
                show_df.columns = ["Timestamp", "Scenario", "Decision", "Risk (%)", "Conf (%)"]
                st.dataframe(show_df, hide_index=True, height=235)
            else:
                st.caption("No prediction windows logged yet for this user.")


render_live_dashboard_section()
