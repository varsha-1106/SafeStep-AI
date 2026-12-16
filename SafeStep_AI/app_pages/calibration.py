"""Module 4: Adaptive Personalized Calibration Engine."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from modules.calibration import calibrate_from_readings, run_simulated_calibration
from utils.helpers import get_active_user, get_database

db = get_database()
users = db.list_users()
active_user = get_active_user()

st.subheader("Adaptive Personalized Calibration Engine", icon=":material/tune:")
st.markdown(
    "Learns each user's individual normal-walking baseline ($\\mu, \\sigma$) and applies "
    "safe personalized standardization $z = (x - \\mu) / (\\sigma + \\varepsilon)$ to future gait predictions."
)

if not users:
    st.error("No user profiles found. Please create a profile first.")
    st.stop()

col_ctrl, col_stats = st.columns([1.0, 1.4], gap="large")

with col_ctrl:
    with st.container(border=True):
        st.markdown("#### Calibration Workflow")
        user_ids = [u["user_id"] for u in users]
        default_idx = user_ids.index(active_user["user_id"]) if active_user else 0
        target_uid = st.selectbox(
            "Select User Profile to Calibrate",
            options=user_ids,
            index=default_idx,
            format_func=lambda uid: next(f"{u['name']} ({u['calibration_status']})" for u in users if u["user_id"] == uid),
            key="cal_target_user",
        )
        target_user = db.get_user(target_uid)

        duration_sec = st.slider("Calibration Collection Duration (seconds)", min_value=3, max_value=20, value=6, step=1)
        source_opt = st.segmented_control(
            "Calibration Source",
            options=["Simulated Normal Walking", "Current Sensor Buffer"],
            default="Simulated Normal Walking",
            key="cal_source_opt",
        )

        btn_label = "Recalibrate Baseline" if (target_user and target_user["calibration_status"] == "Calibrated") else "Start Calibration"
        if st.button(btn_label, type="primary", icon=":material/play_circle:", width="stretch"):
            progress = st.progress(0, text="Initializing calibration window collector...")
            try:
                progress.progress(30, text="Collecting normal-walking telemetry...")
                if source_opt == "Current Sensor Buffer":
                    sm = st.session_state.sensor_manager
                    samples = list(sm.buffer)
                    result = calibrate_from_readings(
                        db=db, user_id=target_uid, samples=samples, sampling_hz=sm.simulator.sampling_hz
                    )
                else:
                    history_len = len(db.get_calibration_history(target_uid))
                    result = run_simulated_calibration(
                        db=db,
                        user=target_user,
                        duration_sec=float(duration_sec),
                        sampling_hz=st.session_state.sensor_manager.simulator.sampling_hz,
                        seed_offset=history_len * 31,
                    )
                progress.progress(100, text="Calibration baseline saved to SQLite.")
                st.session_state.active_user_id = target_uid
                st.success(
                    f"Calibration complete for **{target_user['name']}**: "
                    f"{result['sample_count']} samples across {result['window_count']} windows stored."
                )
                st.rerun()
            except Exception as exc:
                progress.empty()
                st.error(f"Calibration failed: {exc}")

    with st.container(border=True):
        st.markdown("#### Profile Isolation Guarantee")
        st.caption(
            "Each calibration record is keyed by `user_id` in SQLite (`calibration_profiles`). "
            "Calibrating one user never alters another user's baseline mean (μ) or standard deviation (σ)."
        )

with col_stats:
    cal = db.get_active_calibration(target_uid)
    with st.container(border=True):
        st.markdown(f"#### Active Baseline Statistics — {target_user['name']}")
        if cal:
            m1, m2, m3 = st.columns(3)
            m1.metric("Calibration Status", "Calibrated")
            m2.metric("Samples Collected", str(cal["sample_count"]))
            m3.metric("Timestamp", cal["created_at"])

            rows = []
            for feat in config.BASE_FEATURE_NAMES:
                rows.append(
                    {
                        "Feature": feat,
                        "Baseline Mean (μ)": cal["baseline_mean"].get(feat, 0.0),
                        "Baseline Std (σ)": cal["baseline_std"].get(feat, 0.0),
                    }
                )
            st.dataframe(pd.DataFrame(rows), hide_index=True, height=310)
        else:
            st.info(
                f"**{target_user['name']}** has not been calibrated yet. Click **Start Calibration** to build their personal baseline.",
                icon=":material/tune:",
            )

# Multi-User Baseline Comparison (demonstrates distinct profiles)
st.subheader("Multi-User Baseline Comparison", icon=":material/compare:")
comparison_rows = []
for u in users:
    u_cal = db.get_active_calibration(u["user_id"])
    if u_cal:
        comparison_rows.append(
            {
                "User": u["name"],
                "Foot Length (mm)": u["foot_length_mm"],
                "Pressure Mean μ (kPa)": u_cal["baseline_mean"].get("pressure_mean", 0.0),
                "Heel/Toe Ratio μ": u_cal["baseline_mean"].get("heel_to_toe_ratio", 0.0),
                "Accel Mag μ (m/s²)": u_cal["baseline_mean"].get("accel_mag_mean", 0.0),
                "Gyro Mag μ (rad/s)": u_cal["baseline_mean"].get("gyro_mag_mean", 0.0),
            }
        )

if comparison_rows:
    comp_df = pd.DataFrame(comparison_rows)
    st.dataframe(comp_df, hide_index=True)
    if len(comparison_rows) >= 2:
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                name="Pressure Mean μ (kPa)",
                x=comp_df["User"],
                y=comp_df["Pressure Mean μ (kPa)"],
                marker_color="#3B82F6",
            )
        )
        fig.update_layout(
            title="Personalized Baseline Pressure Mean Across Users",
            height=260,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="#0F172A",
            font=dict(color="#CBD5E1"),
            margin=dict(l=40, r=20, t=42, b=32),
        )
        st.plotly_chart(fig, width="stretch")
else:
    st.caption("Calibrate at least one user profile to inspect baseline comparison metrics.")

st.subheader("Calibration History", icon=":material/history:")
hist = db.get_calibration_history(target_uid)
if hist:
    hist_df = pd.DataFrame(
        [
            {
                "Calibration ID": h["calibration_id"],
                "Timestamp": h["created_at"],
                "Samples": h["sample_count"],
                "Duration (s)": h["duration_sec"],
                "Active": "Yes" if h["is_active"] else "Archived",
                "Pressure Mean μ": h["baseline_mean"].get("pressure_mean", 0.0),
            }
            for h in hist
        ]
    )
    st.dataframe(hist_df, hide_index=True)
else:
    st.caption("No calibration history records for the selected user.")
