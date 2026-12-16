"""Inspect model decisions, replay test windows, and tune thresholds."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.alert_system import AlertManager
from modules.gait_analysis import annotate_decision, prepare_gait
from modules.risk_engine import RiskDecisionEngine
from modules.sensor_manager import SensorManager
from utils.demo_alarm import record_window_outcome, render_shoe_command, window_alarm_reason
from utils.helpers import get_active_user, get_ai_model, get_database, plot_foot_pressure_map, run_live_pipeline_step
from utils.monitor_layout import (
    refresh_monitor_view,
    render_raw_motion,
    render_simulation_control_bar,
    run_scripted_window,
    status_view,
)
from utils.styles import render_page_heading, render_readouts, render_section, render_status_strip

db = get_database()
model = get_ai_model()
user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager
risk_engine: RiskDecisionEngine = st.session_state.risk_engine
alert_mgr: AlertManager = st.session_state.alert_manager

render_page_heading("Detection review", "Inspect a classified window or replay a simulated test case.")
if user is None:
    st.info("Select a wearer to run detection.")
    st.stop()

uid = int(user["user_id"])
calibration = db.get_active_calibration(uid)


def classify_current() -> None:
    if len(sm.buffer) < 10:
        run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)
        return

    frame = sm.get_buffer_df(tail_n=config.WINDOW_SIZE_SAMPLES)
    frequency = sm.simulator.sampling_hz
    prediction = model.predict_window(frame, calibration=calibration, sampling_hz=frequency)
    prepare_gait(prediction, frame, frequency, history_df=sm.get_buffer_df())
    decision = risk_engine.evaluate(uid, prediction)
    annotate_decision(decision, prediction)
    db.insert_prediction(
        user_id=uid, source_mode=sm.mode, scenario=str(frame["scenario"].iloc[-1]),
        predicted_class=prediction["predicted_class"], normal_prob=prediction["normal_prob"],
        risk_prob=prediction["risk_prob"], confidence=prediction["confidence"],
        decision_status=decision.decision_status, consecutive_count=decision.consecutive_count,
        deviation_index=prediction["deviation_index"], explanation=decision.explanation,
        processing_time_ms=prediction["processing_time_ms"],
    )
    alert = alert_mgr.trigger_alert_if_confirmed(
        user_id=uid, source_mode=sm.mode, decision=decision,
        sensor_snapshot=frame.iloc[-1].to_dict(), serial_client=sm.serial_client,
    )
    record_window_outcome(prediction, decision, alert)


with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
    st.button("Run Current Window", type="primary", on_click=classify_current)
    with st.popover("Live stream"):
        render_simulation_control_bar(start_key="ai_start_btn", stop_key="ai_stop_btn", step_key="ai_step_btn")
    with st.popover("Test windows"):
        st.caption("These cases use simulated pressure and motion.")
        offline = sm.mode == "SIMULATION"
        for label, scenario in [
            ("Test Normal Window", "Normal Walking"),
            ("Test Ambiguous Window", "Ambiguous Transition"),
            ("Test Single Risk Window", "Unstable Walking Pattern"),
        ]:
            st.button(label, on_click=run_scripted_window, args=(scenario,), disabled=not offline, width="stretch")
        required = risk_engine.required_consecutive
        st.button(
            f"Confirm Risk ({required}x)", args=("Unstable Walking Pattern", required, True),
            on_click=run_scripted_window, disabled=not offline, width="stretch",
        )


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_review() -> None:
    frame, prediction, decision = refresh_monitor_view()
    view = status_view(decision, prediction)
    if sm.mode == "SIMULATION" and view["status"] == "RISK CONFIRMED":
        view["headline"] = (
            "Simulated alert logged."
            if st.session_state.get("last_alarm_raised")
            else "Risk remains confirmed. The alert is in cooldown."
        )
    render_status_strip(view)
    render_shoe_command(decision)
    if decision is None or not prediction:
        st.caption("Run a window to see the model scores and sensor evidence.")
        return

    render_readouts(
        ("Risk score", f"{decision.risk_score:.1f}%"),
        ("Confidence", f"{decision.confidence_pct:.1f}%"),
        (f"Risk windows · {decision.required_consecutive} required", str(decision.consecutive_count)),
        ("Inference", f"{prediction['processing_time_ms']:.1f} ms"),
    )
    evidence, pressure = st.columns([1.5, 1], gap="large")
    with evidence:
        render_section("Decision evidence")
        contributors = pd.DataFrame(prediction["top_contributors"])
        if not contributors.empty:
            fields = {"feature": "Feature", "value": "Reading", "unit": "Unit"}
            if prediction["is_calibrated"]:
                fields["z_score"] = "Personal z-score"
            st.dataframe(contributors[list(fields)].rename(columns=fields), hide_index=True, width="stretch")
        if not calibration:
            st.caption("Record a walking baseline to compare this window with the wearer’s normal gait.")
        with st.expander("Decision and alert details"):
            st.markdown(window_alarm_reason(decision, risk_engine))
        render_raw_motion(frame)
    with pressure:
        render_section("Window pressure")
        features = prediction["features"]
        fig = plot_foot_pressure_map(features["heel_mean"], features["mid_mean"], features["toe_mean"], height=265)
        st.plotly_chart(fig.update_layout(title_text=" "), width="stretch")


render_review()

configuration, alerts = st.columns([1.15, 1], gap="large")
with configuration:
    render_section("Model and haptics")
    with st.expander("Decision rules and model training"):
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
    with st.expander("Test a haptic command"):
        st.caption("Preview the command packet sent by the alert system.")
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

with alerts:
    render_section("Recent alerts", user["name"])
    recent = db.get_alerts(user_id=uid, limit=5)
    if recent:
        fields = {"alert_id": "ID", "timestamp": "Time", "severity": "Severity", "risk_score": "Risk (%)"}
        st.dataframe(pd.DataFrame(recent)[list(fields)].rename(columns=fields), hide_index=True, width="stretch")
        if any(not event["acknowledged"] for event in recent):
            if st.button("Acknowledge active alerts", key="ai_ack_all"):
                count = db.acknowledge_all_alerts(user_id=uid)
                st.toast(f"Acknowledged {count} alerts.")
                st.rerun()
    else:
        st.caption("No alerts for this wearer.")
    st.page_link("app_pages/alert_history.py", label="Open alert log", icon=":material/arrow_forward:")
