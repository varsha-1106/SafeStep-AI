"""AI slip-risk checks. Same control bar, status, and plantar pressure as the dashboard."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.alert_system import AlertManager
from modules.gait_analysis import annotate_decision, prepare_gait
from modules.risk_engine import RiskDecisionEngine
from modules.sensor_manager import SensorManager
from utils.demo_alarm import record_window_outcome
from utils.helpers import get_active_user, get_ai_model, get_database, plot_foot_pressure_map, run_live_pipeline_step
from utils.monitor_layout import (
    refresh_monitor_view,
    render_gait_focus,
    render_raw_motion,
    render_simulation_control_bar,
    run_scripted_window,
)

db = get_database()
model = get_ai_model()
user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager
risk_engine: RiskDecisionEngine = st.session_state.risk_engine
alert_mgr: AlertManager = st.session_state.alert_manager

render_simulation_control_bar(start_key="ai_start_btn", stop_key="ai_stop_btn", step_key="ai_step_btn")

if user is None:
    st.error("No active user profile selected.")
    st.stop()

uid = int(user["user_id"])
calibration = db.get_active_calibration(uid)


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_detection_status() -> None:
    _df, prediction, decision = refresh_monitor_view()
    render_gait_focus(decision, prediction)


render_detection_status()

with st.container(border=True):
    st.markdown("**Scenario checks**")
    st.caption(
        "Classifies one simulated window and updates the status above. "
        "Model scores shown here are synthetic-data results, not a clinical validation. "
        "Pressure and motion do not measure floor moisture or oil."
    )
    b1, b2, b3, b4, b5 = st.columns(5)

    with b1:
        if st.button("Run Current Window", type="primary", icon=":material/play_arrow:", width="stretch"):
            if len(sm.buffer) < 10:
                run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
            else:
                win_df = sm.get_buffer_df(tail_n=config.WINDOW_SIZE_SAMPLES)
                pred = model.predict_window(win_df, calibration=calibration, sampling_hz=sm.simulator.sampling_hz)
                prepare_gait(pred, win_df, sm.simulator.sampling_hz, history_df=sm.get_buffer_df())
                dec = risk_engine.evaluate(uid, pred)
                annotate_decision(dec, pred)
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
                latest_row = win_df.iloc[-1].to_dict()
                alert_ev = alert_mgr.trigger_alert_if_confirmed(
                    user_id=uid,
                    source_mode=sm.mode,
                    decision=dec,
                    sensor_snapshot=latest_row,
                    serial_client=sm.serial_client,
                )
                record_window_outcome(pred, dec, alert_ev)
            st.rerun()

    with b2:
        if st.button("Test Normal Window", icon=":material/directions_walk:", width="stretch"):
            run_scripted_window("Normal Walking", n_windows=1)
            st.rerun()

    with b3:
        if st.button("Test Ambiguous Window", icon=":material/help:", width="stretch"):
            run_scripted_window("Ambiguous Transition", n_windows=1)
            st.rerun()

    with b4:
        if st.button("Test Single Risk Window", icon=":material/warning:", width="stretch"):
            run_scripted_window("Unstable Walking Pattern", n_windows=1)
            st.rerun()

    with b5:
        if st.button(
            f"Confirm Risk ({risk_engine.required_consecutive}x)",
            type="secondary",
            icon=":material/notifications_active:",
            width="stretch",
        ):
            run_scripted_window("Unstable Walking Pattern", n_windows=risk_engine.required_consecutive, bypass_cooldown=True)
            st.rerun()

prediction = st.session_state.last_prediction

detail_left, detail_right = st.columns([1.15, 1.0], gap="medium")
with detail_left:
    with st.container(border=True):
        st.markdown("**Why this status**")
        if prediction:
            feats = prediction["features"]
            pressure_z = f"{feats['z_pressure_mean']:+.2f} σ" if prediction["is_calibrated"] else "Not calibrated"
            motion_z = f"{feats['z_accel_mag_std']:+.2f} σ" if prediction["is_calibrated"] else "Not calibrated"
            st.caption(f"Pressure deviation {pressure_z} · Motion variability {motion_z}")
            contrib_df = pd.DataFrame(prediction["top_contributors"])
            if not contrib_df.empty:
                contrib_df = contrib_df[["feature", "value", "unit", "z_score"]].rename(
                    columns={
                        "feature": "Contributing feature",
                        "value": "Measured value",
                        "unit": "Unit",
                        "z_score": "Personal z-score",
                    }
                )
                st.dataframe(contrib_df, hide_index=True)
            if not calibration:
                st.warning(
                    f"{user['name']} has no personal baseline yet. Calibrate on Adaptive Calibration before reading z-scores.",
                    icon=":material/tune:",
                )
        else:
            st.caption("Run a scenario check to list the features behind the status.")

    with st.expander("Decision thresholds and synthetic model", expanded=False):
        meta = model.metadata or {}
        st.caption(
            f"Synthetic-data results for {meta.get('model_name', 'RandomForestClassifier')}: "
            f"held-out accuracy {meta.get('accuracy', 0.0) * 100:.0f}%. Not a clinical validation."
        )
        conf_thr = st.slider(
            "Confidence threshold (%)",
            min_value=50,
            max_value=95,
            value=int(round(risk_engine.confidence_threshold * 100)),
            step=5,
            key="ai_conf_slider",
        )
        risk_thr = st.slider(
            "Slip-risk probability threshold (%)",
            min_value=40,
            max_value=90,
            value=int(round(risk_engine.risk_threshold * 100)),
            step=5,
            key="ai_risk_slider",
        )
        consec_req = st.slider(
            "Required consecutive risk windows",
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

        n_est = st.slider("Number of trees", 50, 300, 150, 25, key="retrain_trees")
        max_d = st.slider("Max tree depth", 4, 20, 12, 2, key="retrain_depth")
        if st.button("Train model now", icon=":material/refresh:", key="retrain_btn"):
            with st.spinner("Training the Random Forest on synthetic subject-grouped windows..."):
                new_meta = model.retrain(db=db, n_estimators=n_est, max_depth=max_d)
            st.success(
                f"Retrained on {new_meta['n_samples_total']} synthetic windows. "
                f"Held-out synthetic F1: {new_meta['f1_score'] * 100:.1f}%."
            )
            st.rerun()

with detail_right:
    with st.container(border=True):
        st.markdown("**Plantar view of this window**")
        if prediction:
            feats = prediction["features"]
            st.plotly_chart(
                plot_foot_pressure_map(feats["heel_mean"], feats["mid_mean"], feats["toe_mean"], height=280),
                width="stretch",
            )
        else:
            st.caption("The foot map fills in after the first classified window.")
        render_raw_motion(sm.get_buffer_df())

st.markdown("**Haptic command**")
vib_col, recent_col = st.columns([1.0, 1.2], gap="medium")
with vib_col:
    with st.container(border=True):
        st.caption("Builds the vibration command. This does not actuate a motor unless hardware mode sends it.")
        vib_pwm = st.slider("Motor PWM intensity (0-255)", 80, 255, 210, 10, key="vib_pwm")
        vib_dur = st.slider("Pulse duration (ms)", 100, 1500, 400, 50, key="vib_dur")
        vib_pat = st.selectbox("Pulse pattern", ["SINGLE_PULSE", "DOUBLE_PULSE", "RAPID_TRIPLE"], index=1, key="vib_pat")
        if st.button("Simulate haptic alert command", icon=":material/sensors:", width="stretch"):
            sim_res = alert_mgr.simulate_vibration_test(intensity=vib_pwm, duration_ms=vib_dur, pattern=vib_pat)
            st.info(sim_res["message"], icon=":material/info:")
            st.code(sim_res["command_json"], language="json")
        if st.session_state.last_alert_event:
            ev = st.session_state.last_alert_event
            st.caption(f"Last logged alert #{ev['alert_id']} · {ev['severity']} · {ev['tx_status']}")

with recent_col:
    with st.container(border=True):
        st.markdown("**Recent RISK CONFIRMED alerts**")
        recent_alerts = db.get_alerts(user_id=uid, limit=8)
        if recent_alerts:
            alert_table = pd.DataFrame(recent_alerts)[
                ["alert_id", "timestamp", "severity", "risk_score", "decision_status"]
            ].rename(
                columns={
                    "alert_id": "ID",
                    "timestamp": "Time",
                    "severity": "Severity",
                    "risk_score": "Risk score",
                    "decision_status": "Status",
                }
            )
            st.dataframe(alert_table, hide_index=True, height=230)
            if st.button("Acknowledge active alerts", icon=":material/done_all:", key="ai_ack_all"):
                count = db.acknowledge_all_alerts(user_id=uid)
                st.toast(f"Acknowledged {count} alert(s).")
                st.rerun()
        else:
            st.caption("No RISK CONFIRMED alert has been logged for this profile yet.")
