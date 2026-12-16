"""Modules 5, 6, 7 & 8: AI Model, Uncertainty Decision Engine, Personalized Hazard Monitoring & Alerts."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.alert_system import AlertManager
from modules.preprocessing import preprocess_window
from modules.risk_engine import RiskDecisionEngine
from modules.sensor_manager import SensorManager
from modules.sensor_simulator import SensorSimulator
from utils.helpers import (
    get_active_user,
    get_ai_model,
    get_database,
    plot_foot_pressure_map,
    run_live_pipeline_step,
)
from utils.styles import render_status_banner

db = get_database()
model = get_ai_model()
user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager
risk_engine: RiskDecisionEngine = st.session_state.risk_engine
alert_mgr: AlertManager = st.session_state.alert_manager

st.subheader("AI Slip-Risk Detection & Personalized Hazard Monitoring", icon=":material/psychology:")
st.caption(
    "Predictions are produced by the trained Random Forest Classifier using extracted gait & personalized z-score features. "
    "Note: Model confidence represents classifier certainty on sensor patterns, not a physical/medical guarantee of slipping, "
    "and pressure/IMU sensors do not directly detect floor moisture or oil."
)

if user is None:
    st.error("No active user profile selected.")
    st.stop()

uid = int(user["user_id"])
calibration = db.get_active_calibration(uid)

# Top Row: Model Interface + Uncertainty Decision Controls
col_model, col_thresholds = st.columns([1.2, 1.1], gap="medium")

with col_model:
    with st.container(border=True):
        st.markdown("#### AI Model Interface")
        meta = model.metadata or {}
        status_badge = ":green-badge[Ready]" if model.is_loaded else ":red-badge[Not Loaded]"
        st.markdown(f"**Model:** `{meta.get('model_name', 'RandomForestClassifier')}` &nbsp; {status_badge}")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Train Samples", str(meta.get("n_train_samples", "—")))
        m2.metric("Features", str(meta.get("n_features", len(config.ALL_FEATURE_NAMES))))
        m3.metric("Synthetic Acc", f"{meta.get('accuracy', 0.0) * 100:.1f}%")
        m4.metric("Trained At", str(meta.get("trained_at", "N/A"))[-8:])

        with st.expander("Retrain Random Forest Pipeline (Synthetic Data)", icon=":material/model_training:"):
            n_est = st.slider("Number of Trees", 50, 300, 150, 25, key="retrain_trees")
            max_d = st.slider("Max Tree Depth", 4, 20, 12, 2, key="retrain_depth")
            if st.button("Train Model Now", type="primary", icon=":material/refresh:", key="retrain_btn"):
                with st.spinner("Generating subject-grouped synthetic dataset and training Random Forest..."):
                    new_meta = model.retrain(db=db, n_estimators=n_est, max_depth=max_d)
                st.success(
                    f"Model trained ({new_meta['n_samples_total']} windows, {new_meta['n_features']} features). "
                    f"Synthetic Test F1: {new_meta['f1_score'] * 100:.1f}%."
                )
                st.rerun()

with col_thresholds:
    with st.container(border=True):
        st.markdown("#### Uncertainty & Confirmation Thresholds")
        conf_thr = st.slider(
            "Confidence Threshold (%)",
            min_value=50,
            max_value=95,
            value=int(round(risk_engine.confidence_threshold * 100)),
            step=5,
            key="ai_conf_slider",
        )
        risk_thr = st.slider(
            "Slip-Risk Probability Threshold (%)",
            min_value=40,
            max_value=90,
            value=int(round(risk_engine.risk_threshold * 100)),
            step=5,
            key="ai_risk_slider",
        )
        consec_req = st.slider(
            "Required Consecutive Risk Windows",
            min_value=1,
            max_value=6,
            value=int(risk_engine.required_consecutive),
            step=1,
            key="ai_consec_slider",
        )
        if (
            conf_thr / 100.0 != risk_engine.confidence_threshold
            or risk_thr / 100.0 != risk_engine.risk_threshold
            or consec_req != risk_engine.required_consecutive
        ):
            risk_engine.configure(
                confidence_threshold=conf_thr / 100.0,
                risk_threshold=risk_thr / 100.0,
                required_consecutive=consec_req,
            )
            db.update_setting("confidence_threshold", str(risk_engine.confidence_threshold))
            db.update_setting("risk_threshold", str(risk_engine.risk_threshold))
            db.update_setting("consecutive_windows", str(risk_engine.required_consecutive))

# Execution Action Bar
with st.container(border=True):
    st.markdown("#### Execute Real-Time or Scenario Inference")
    b1, b2, b3, b4, b5 = st.columns(5)

    def _run_custom_window(scenario_mode: str, n_windows: int = 1, bypass_cooldown: bool = False) -> None:
        sim = SensorSimulator(
            seed=config.RANDOM_SEED + int(pd.Timestamp.now().microsecond % 10000),
            sampling_hz=sm.simulator.sampling_hz,
        )
        sim.set_user_gait_profile(uid, float(user.get("foot_length_mm", 265.0)))

        for w_idx in range(n_windows):
            if scenario_mode == "Ambiguous Transition":
                # Blend normal and unusual pressure samples into one transitional window
                half = config.WINDOW_SIZE_SAMPLES // 2
                s1 = sim.next_batch(count=half, scenario="Normal Walking")
                s2 = sim.next_batch(count=config.WINDOW_SIZE_SAMPLES - half, scenario="Unusual Pressure Distribution")
                batch = s1 + s2
                scen_label = "Ambiguous Transition (Mixed)"
            else:
                batch = sim.next_batch(count=config.WINDOW_SIZE_SAMPLES, scenario=scenario_mode)
                scen_label = scenario_mode

            sm.buffer.extend(batch)
            win_df = preprocess_window(batch)
            pred = model.predict_window(win_df, calibration=calibration, sampling_hz=sm.simulator.sampling_hz)
            dec = risk_engine.evaluate(uid, pred)
            db.insert_prediction(
                user_id=uid,
                source_mode=sm.mode,
                scenario=scen_label,
                predicted_class=pred["predicted_class"],
                normal_prob=pred["normal_prob"],
                risk_prob=pred["risk_prob"],
                confidence=pred["confidence"],
                decision_status=dec.decision_status,
                consecutive_count=dec.consecutive_count,
                deviation_index=pred["deviation_index"],
                explanation=dec.explanation,
                processing_time_ms=pred["processing_time_ms"],
            )
            latest_row = win_df.iloc[-1].to_dict()
            alert_ev = alert_mgr.trigger_alert_if_confirmed(
                user_id=uid,
                source_mode=sm.mode,
                decision=dec,
                sensor_snapshot=latest_row,
                serial_client=sm.serial_client,
                bypass_cooldown=bypass_cooldown,
            )
            st.session_state.last_prediction = pred
            st.session_state.last_decision = dec
            if alert_ev is not None:
                st.session_state.last_alert_event = alert_ev

    with b1:
        if st.button("Run Current Window", type="primary", icon=":material/play_arrow:", width="stretch"):
            if len(sm.buffer) < 10:
                run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
            else:
                win_df = sm.get_buffer_df(tail_n=config.WINDOW_SIZE_SAMPLES)
                pred = model.predict_window(win_df, calibration=calibration, sampling_hz=sm.simulator.sampling_hz)
                dec = risk_engine.evaluate(uid, pred)
                st.session_state.last_prediction = pred
                st.session_state.last_decision = dec
                db.insert_prediction(
                    user_id=uid,
                    source_mode=sm.mode,
                    scenario=str(win_df["scenario"].iloc[-1]),
                    predicted_class=pred["predicted_class"],
                    normal_prob=pred["normal_prob"],
                    risk_prob=pred["risk_prob"],
                    confidence=pred["confidence"],
                    decision_status=dec.decision_status,
                    consecutive_count=dec.consecutive_count,
                    deviation_index=pred["deviation_index"],
                    explanation=dec.explanation,
                    processing_time_ms=pred["processing_time_ms"],
                )
            st.rerun()

    with b2:
        if st.button("Test Normal Window", icon=":material/directions_walk:", width="stretch"):
            _run_custom_window("Normal Walking", n_windows=1)
            st.rerun()

    with b3:
        if st.button("Test Ambiguous Window", icon=":material/help:", width="stretch"):
            # Temporarily ensure high confidence threshold or mixed transition demonstrates UNCERTAIN
            _run_custom_window("Ambiguous Transition", n_windows=1)
            st.rerun()

    with b4:
        if st.button("Test Single Risk Window", icon=":material/warning:", width="stretch"):
            _run_custom_window("Unstable Walking Pattern", n_windows=1)
            st.rerun()

    with b5:
        if st.button(f"Confirm Risk ({risk_engine.required_consecutive}x)", type="secondary", icon=":material/notifications_active:", width="stretch"):
            _run_custom_window("Unstable Walking Pattern", n_windows=risk_engine.required_consecutive, bypass_cooldown=True)
            st.rerun()

# Display Decision Banner & Personalized Hazard Breakdown
prediction = st.session_state.last_prediction
decision = st.session_state.last_decision

if decision and prediction:
    render_status_banner(
        indicator_color=decision.indicator_color,
        status_title=f"{decision.decision_status} — {prediction['class_label']}",
        detail_text=decision.explanation,
    )

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Normal Prob", f"{decision.normal_prob * 100:.1f}%")
    k2.metric("Slip-Risk Score", f"{decision.risk_score:.1f}%")
    k3.metric("Model Confidence", f"{decision.confidence_pct:.1f}%")
    k4.metric("Consecutive Windows", f"{decision.consecutive_count} / {decision.required_consecutive}")
    k5.metric("Personal Deviation", f"{prediction['deviation_index']:.2f} σ" if prediction["is_calibrated"] else "Uncalibrated")

    left_h, right_h = st.columns([1.2, 1.0], gap="medium")
    with left_h:
        with st.container(border=True):
            st.markdown("#### Personalized Hazard & Feature Attribution")
            feats = prediction["features"]
            d1, d2 = st.columns(2)
            d1.metric("Pressure Deviation (Z)", f"{feats['z_pressure_mean']:+.2f} σ" if prediction["is_calibrated"] else "0.00 σ")
            d2.metric("Motion Variability (Z)", f"{feats['z_accel_mag_std']:+.2f} σ" if prediction["is_calibrated"] else "0.00 σ")

            contrib_df = pd.DataFrame(prediction["top_contributors"])
            if not contrib_df.empty:
                contrib_df = contrib_df[["feature", "value", "unit", "z_score"]].rename(
                    columns={"feature": "Contributing Feature", "value": "Measured Value", "unit": "Unit", "z_score": "Personal Z-Score"}
                )
                st.dataframe(contrib_df, hide_index=True)

            if not calibration:
                st.warning(
                    f"User '{user['name']}' is not yet calibrated. Visit **Adaptive Calibration** to personalize z-score deviations.",
                    icon=":material/tune:",
                )

    with right_h:
        with st.container(border=True):
            feats = prediction["features"]
            st.plotly_chart(
                plot_foot_pressure_map(feats["heel_mean"], feats["mid_mean"], feats["toe_mean"], height=300),
                width="stretch",
            )
else:
    st.info("Click any inference button above to evaluate a sensor window with the Random Forest model.", icon=":material/analytics:")

# Alert & Vibration Management Control
st.subheader("Alert & Haptic Vibration Command Interface", icon=":material/vibration:")
col_vib, col_recent = st.columns([1.0, 1.4], gap="medium")

with col_vib:
    with st.container(border=True):
        st.markdown("#### Software Vibration Simulation & ESP32 Command")
        st.caption(
            "Demonstrates preparing the MOSFET vibration-motor activation command. "
            "Software simulation never claims a physical motor has vibrated."
        )
        vib_pwm = st.slider("Motor PWM Intensity (0-255)", 80, 255, 210, 10, key="vib_pwm")
        vib_dur = st.slider("Pulse Duration (ms)", 100, 1500, 400, 50, key="vib_dur")
        vib_pat = st.selectbox("Pulse Pattern", ["SINGLE_PULSE", "DOUBLE_PULSE", "RAPID_TRIPLE"], index=1, key="vib_pat")

        if st.button("Simulate Haptic Alert Command", icon=":material/sensors:", width="stretch"):
            sim_res = alert_mgr.simulate_vibration_test(intensity=vib_pwm, duration_ms=vib_dur, pattern=vib_pat)
            st.info(sim_res["message"], icon=":material/info:")
            st.code(sim_res["command_json"], language="json")

        if st.session_state.last_alert_event:
            ev = st.session_state.last_alert_event
            st.success(f"Last Logged Alert #{ev['alert_id']} ({ev['severity']}) — {ev['tx_status']}")

with col_recent:
    with st.container(border=True):
        st.markdown("#### Recent Risk Events & Alerts")
        recent_alerts = db.get_alerts(user_id=uid, limit=10)
        if recent_alerts:
            adf = pd.DataFrame(recent_alerts)[
                ["alert_id", "timestamp", "severity", "risk_score", "confidence", "acknowledged"]
            ]
            adf["acknowledged"] = adf["acknowledged"].map({1: "Ack", 0: "Active"})
            adf.columns = ["ID", "Timestamp", "Severity", "Risk (%)", "Conf (%)", "Status"]
            st.dataframe(adf, hide_index=True, height=250)
            if st.button("Acknowledge Active Alerts for User", icon=":material/done_all:", key="ai_ack_all"):
                cnt = db.acknowledge_all_alerts(user_id=uid)
                st.toast(f"Acknowledged {cnt} alert(s).")
                st.rerun()
        else:
            st.caption("No confirmed slip-risk alerts recorded for this user yet.")
