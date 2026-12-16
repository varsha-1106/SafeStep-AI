"""Capture and inspect a wearer’s normal-walking baseline."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.calibration import calibrate_from_readings, run_simulated_calibration
from utils.helpers import get_active_user, get_database
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
users = {user["user_id"]: user for user in db.list_users()}
active = get_active_user()

render_page_heading("Walking baseline", "Record normal walking for one wearer and inspect the measurements used to personalize gait detection.")
if not users:
    st.info("Create a wearer profile before recording a baseline.")
    st.stop()

uid = st.selectbox(
    "Wearer to calibrate", list(users), index=list(users).index(active["user_id"]) if active else 0,
    format_func=lambda user_id: users[user_id]["name"], key="cal_target_user", width=280,
)
target = users[uid]
calibration = db.get_active_calibration(uid)
setup, evidence = st.columns([1, 1.65], gap="large")

with setup:
    render_section("Record a baseline")
    with st.container(border=True):
        source = st.radio(
            "Source", ["Simulated Normal Walking", "Current Sensor Buffer"], key="cal_source_opt",
            format_func=lambda option: {
                "Simulated Normal Walking": "Simulated walk", "Current Sensor Buffer": "Current sensor buffer"
            }[option],
    )
        sm = st.session_state.sensor_manager
        if source == "Current Sensor Buffer":
            st.caption(f"{len(sm.buffer):,} buffered samples. Use a recording of normal walking.")
        else:
            duration = st.slider("Recording length (seconds)", 3, 20, 6, 1)
        if st.button("Recalibrate Baseline" if calibration else "Start Calibration", type="primary"):
            try:
                with st.spinner("Calculating the baseline…"):
                    if source == "Current Sensor Buffer":
                        result = calibrate_from_readings(db, uid, list(sm.buffer), sm.simulator.sampling_hz)
                    else:
                        result = run_simulated_calibration(
                            db=db, user=target, duration_sec=float(duration), sampling_hz=sm.simulator.sampling_hz,
                            seed_offset=len(db.get_calibration_history(uid)) * 31,
                        )
                st.session_state.active_user_id = uid
                st.toast(f"Saved {result['sample_count']:,} samples for {target['name']}.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not record a baseline: {exc}")

with evidence:
    render_section("Saved baseline", target["name"])
    if calibration:
        render_readouts(
            ("Status", target["calibration_status"]),
            ("Samples", f"{calibration['sample_count']:,}"),
            ("Recorded", str(calibration["created_at"])[:10]),
        )
        tab_features, tab_history, tab_compare = st.tabs(["Measurements", "History", "Compare wearers"])
        with tab_features:
            rows = [
                {
                    "Feature": feature.replace("_", " ").capitalize(),
                    "Mean": calibration["baseline_mean"].get(feature),
                    "Std. deviation": calibration["baseline_std"].get(feature),
                }
                for feature in config.BASE_FEATURE_NAMES
            ]
            st.dataframe(
                pd.DataFrame(rows), hide_index=True, height=335, width="stretch",
                column_config={
                    "Mean": st.column_config.NumberColumn(format="%.3f"),
                    "Std. deviation": st.column_config.NumberColumn(format="%.3f"),
                },
            )
        with tab_history:
            history = db.get_calibration_history(uid)
            st.dataframe(
                pd.DataFrame([
                    {
                        "Recorded": item["created_at"], "Status": "Active" if item["is_active"] else "Archived",
                        "Samples": item["sample_count"], "Duration (s)": item["duration_sec"],
                        "Pressure (kPa)": item["baseline_mean"].get("pressure_mean"),
                    }
                    for item in history
                ]),
                hide_index=True, width="stretch",
            )
    else:
        st.info("This wearer has no saved baseline.")
        tab_compare = st.expander("Compare wearers")

    with tab_compare:
        rows = []
        for user_id, user in users.items():
            baseline = db.get_active_calibration(user_id)
            if baseline:
                mean = baseline["baseline_mean"]
                rows.append({
                    "Wearer": user["name"], "Length (mm)": user["foot_length_mm"],
                    "Pressure (kPa)": mean.get("pressure_mean"), "Heel / toe": mean.get("heel_to_toe_ratio"),
                    "Accel. (m/s²)": mean.get("accel_mag_mean"), "Gyro (rad/s)": mean.get("gyro_mag_mean"),
                })
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("Baseline comparisons appear after a recording is saved.")
