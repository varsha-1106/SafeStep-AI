"""Shared monitoring layout: toolbar, hero status, 3D view and the Details tabs."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

import config
from modules.gait_analysis import annotate_decision, prepare_gait
from modules.preprocessing import preprocess_window
from modules.sensor_manager import SensorManager
from modules.sensor_simulator import SensorSimulator
from utils.demo_alarm import render_alarm_rules, render_shoe_command, record_window_outcome, window_alarm_reason
from utils.helpers import (
    get_active_user,
    get_ai_model,
    get_database,
    plot_imu_accel,
    plot_imu_gyro,
    plot_pressure_channels,
    plot_risk_trend,
    run_live_pipeline_step,
)
from utils.styles import render_status_hero, render_status_strip

_STATUSES = ("NORMAL", "UNCERTAIN", "RISK CONFIRMED")


# ----------------------------------------------------------------------
# State → words
# ----------------------------------------------------------------------
def status_view(decision: Any, prediction: dict[str, Any] | None) -> dict[str, Any]:
    """Everything the hero needs, in words first. Numbers stay in Details."""
    sm: SensorManager = st.session_state.sensor_manager
    engine = st.session_state.risk_engine
    alert_mgr = st.session_state.alert_manager
    uid = st.session_state.get("active_user_id")
    remaining = alert_mgr.cooldown_remaining(int(uid)) if uid is not None else 0.0

    view: dict[str, Any] = {
        "status": "IDLE",
        "risk_prob": None,
        "confidence": None,
        "windows": 0,
        "windows_needed": engine.required_consecutive,
        "risk_gate": engine.risk_threshold,
        "conf_gate": engine.confidence_threshold,
        "live": bool(sm.is_monitoring),
        "paused": bool(st.session_state.get("sim_paused")),
        "scenario": sm.simulator.scenario if sm.mode == "SIMULATION" else "Hardware stream",
        "cooldown": f"{remaining:.0f} s left" if remaining > 0 else "Ready",
        "haptics": "Off",
        "headline": "Start the simulation to classify the first gait window.",
    }
    if decision is None:
        return view

    status = decision.decision_status if decision.decision_status in _STATUSES else "UNCERTAIN"
    view.update(
        status=status,
        risk_prob=float(decision.risk_prob),
        confidence=float(decision.confidence_pct) / 100.0,
        windows=int(decision.consecutive_count),
    )
    low_confidence = view["confidence"] < engine.confidence_threshold
    if status == "NORMAL":
        view["headline"] = "Steady gait. No action needed."
    elif status == "UNCERTAIN" and low_confidence:
        view["headline"] = "The model is not sure about this step, so no alarm. The shoe gives a light pulse."
        view["haptics"] = "Light pulse"
    elif status == "UNCERTAIN":
        view["headline"] = (
            f"Slip risk is rising. Waiting for {engine.required_consecutive} risky windows in a row "
            "before alerting. The shoe gives a light pulse."
        )
        view["haptics"] = "Light pulse"
    else:
        raised = bool(st.session_state.get("last_alarm_raised"))
        view["haptics"] = "Alert buzz"
        view["headline"] = (
            "Near-slip confirmed. The shoe buzzed to alert the wearer."
            if raised
            else "Slip risk still confirmed. The alert already went out; the cooldown stops repeats."
        )
    return view


# ----------------------------------------------------------------------
# Toolbar
# ----------------------------------------------------------------------
def run_scripted_window(mode: str, n_windows: int = 1, bypass_cooldown: bool = False) -> None:
    """Classify hand-picked simulated windows: Normal, an ambiguous mix, or risky gait.

    Used by the dashboard preview and the AI page checks. Goes through the same model,
    risk engine and alert manager as the live stream.
    """
    db = get_database()
    model = get_ai_model()
    user = get_active_user()
    if user is None:
        return
    uid = int(user["user_id"])
    st.session_state.sim_paused = False
    sm: SensorManager = st.session_state.sensor_manager
    risk_engine = st.session_state.risk_engine
    alert_mgr = st.session_state.alert_manager
    calibration = db.get_active_calibration(uid)
    sim = SensorSimulator(
        seed=config.RANDOM_SEED + int(pd.Timestamp.now().microsecond % 10000),
        sampling_hz=sm.simulator.sampling_hz,
    )
    sim.set_user_gait_profile(uid, float(user.get("foot_length_mm", 265.0)))

    for _ in range(n_windows):
        if mode == "Ambiguous Transition":
            half = config.WINDOW_SIZE_SAMPLES // 2
            batch = sim.next_batch(count=half, scenario="Normal Walking") + sim.next_batch(
                count=config.WINDOW_SIZE_SAMPLES - half, scenario="Unusual Pressure Distribution"
            )
            label = "Ambiguous Transition (Mixed)"
        else:
            batch = sim.next_batch(count=config.WINDOW_SIZE_SAMPLES, scenario=mode)
            label = mode

        sm.buffer.extend(batch)
        win_df = preprocess_window(batch)
        pred = model.predict_window(win_df, calibration=calibration, sampling_hz=sm.simulator.sampling_hz)
        prepare_gait(pred, win_df, sm.simulator.sampling_hz, history_df=sm.get_buffer_df())
        dec = risk_engine.evaluate(uid, pred)
        annotate_decision(dec, pred)
        db.insert_prediction(
            user_id=uid,
            source_mode=sm.mode,
            scenario=label,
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
        alert_ev = alert_mgr.trigger_alert_if_confirmed(
            user_id=uid,
            source_mode=sm.mode,
            decision=dec,
            sensor_snapshot=win_df.iloc[-1].to_dict(),
            serial_client=sm.serial_client,
            bypass_cooldown=bypass_cooldown,
        )
        record_window_outcome(pred, dec, alert_ev)


def _set_monitoring(on: bool) -> None:
    sm: SensorManager = st.session_state.sensor_manager
    sm.is_monitoring = on
    st.session_state.sim_paused = not on
    if on:
        run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)


def _step_window() -> None:
    st.session_state.sim_paused = False
    run_live_pipeline_step(batch_size=config.WINDOW_SIZE_SAMPLES, log_to_db=True)


def _clear_buffer() -> None:
    sm: SensorManager = st.session_state.sensor_manager
    sm.is_monitoring = False
    st.session_state.sim_paused = False
    sm.reset_buffer()
    st.session_state.last_prediction = None
    st.session_state.last_decision = None


def render_simulation_control_bar(
    *, start_key: str, stop_key: str, step_key: str, preview: bool = False, view_key: str | None = None
) -> None:
    """Scenario, one Start/Pause toggle, Step, and optionally the 3D view switch and a state preview menu.

    The view switch lives here, outside the auto-refreshing fragment, so a full rerun keeps the choice.
    """
    sm: SensorManager = st.session_state.sensor_manager
    hardware = sm.mode == "HARDWARE"
    no_device = hardware and not sm.serial_client.is_connected
    if no_device:
        st.info("No ESP32 is connected, so there is nothing to start. Connect one, or choose Simulator, in Device settings.")
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        scenarios = [config.DEMO_SCENARIO, *config.SIMULATION_SCENARIOS]
        current = sm.simulator.scenario if sm.simulator.scenario in scenarios else scenarios[0]
        scenario = st.selectbox(
            "Gait scenario",
            options=scenarios,
            index=scenarios.index(current),
            key=f"{step_key}_scenario",
            disabled=hardware,
            label_visibility="collapsed",
            width=260,
        )
        if scenario != sm.simulator.scenario:
            sm.simulator.set_scenario(scenario)

        # Actions run as callbacks so the script never stops halfway through the toolbar
        # (an early st.rerun() would drop the state of widgets further along the bar).
        if sm.is_monitoring:
            st.button("Pause", icon=":material/pause:", key=stop_key, on_click=_set_monitoring, args=(False,))
        else:
            st.button("Start", type="primary", icon=":material/play_arrow:", key=start_key, on_click=_set_monitoring, args=(True,), disabled=no_device)
        st.button("Step", icon=":material/skip_next:", key=step_key, help="Classify one more window", on_click=_step_window, disabled=no_device)

        st.space("stretch")
        if view_key:
            from utils.gait_view import VIEWS

            st.segmented_control(
                "3D view",
                options=list(VIEWS),
                default="Walker view",
                key=view_key,
                label_visibility="collapsed",
            )
        if preview:
            render_preview_menu(step_key)
        with st.popover("", icon=":material/tune:", help="Stream options"):
            replay = st.toggle(
                "Replay a recorded walk",
                key=f"{step_key}_replay",
                disabled=hardware,
                help="Loop one offline simulated walk for this scenario. Same three pressure sensors and six-axis IMU.",
            )
            sm.simulator.set_replay(bool(replay) and sm.mode == "SIMULATION")
            st.button("Clear buffer", icon=":material/restart_alt:", key=f"{step_key}_reset", width="stretch", on_click=_clear_buffer)


def render_preview_menu(prefix: str) -> None:
    """Push one of the three states through the real pipeline, for demos."""
    engine = st.session_state.risk_engine
    with st.popover("Preview a state", icon=":material/science:"):
        st.caption("Runs a scripted window through the model and the risk engine.")
        st.button("Normal step", icon=":material/check_circle:", key=f"{prefix}_pv_normal", width="stretch",
                  on_click=run_scripted_window, args=("Normal Walking",))
        st.button("Uncertain step", icon=":material/help:", key=f"{prefix}_pv_uncertain", width="stretch",
                  on_click=run_scripted_window, args=("Ambiguous Transition",))
        st.button(
            f"Near-slip ({engine.required_consecutive} risky windows)",
            icon=":material/warning:",
            key=f"{prefix}_pv_risk",
            width="stretch",
            on_click=run_scripted_window,
            args=("Unstable Walking Pattern", engine.required_consecutive, True),
        )


# ----------------------------------------------------------------------
# Status
# ----------------------------------------------------------------------
def refresh_monitor_view() -> tuple[pd.DataFrame, dict[str, Any] | None, Any]:
    """Take one live batch while a simulation is running, otherwise show the current buffer."""
    sm: SensorManager = st.session_state.sensor_manager
    if sm.is_monitoring:
        return run_live_pipeline_step(batch_size=10, log_to_db=True)
    return sm.get_buffer_df(), st.session_state.last_prediction, st.session_state.last_decision


def render_status_hero_for(decision: Any, prediction: dict[str, Any] | None) -> None:
    render_status_hero(status_view(decision, prediction))
    render_shoe_command(decision)


def render_gait_focus(decision: Any, prediction: dict[str, Any] | None) -> None:
    """Compact status line for pages whose main job is something else."""
    render_status_strip(status_view(decision, prediction))
    render_shoe_command(decision)


# ----------------------------------------------------------------------
# Details
# ----------------------------------------------------------------------
def render_details(df: pd.DataFrame, decision: Any, prediction: dict[str, Any] | None) -> None:
    """Numbers and charts, one tab each, below the fold."""
    db = get_database()
    uid = st.session_state.get("active_user_id")
    engine = st.session_state.risk_engine
    # Only the open tab is drawn: building every hidden chart made each live update slow,
    # and Pause has to wait for the update in progress.
    trend, pressure, motion, why, history = st.tabs(
        ["Trend", "Pressure", "Motion", "Why this status", "History"], key="details_tabs", on_change="rerun"
    )

    if trend.open:
        with trend:
            _render_trend(uid, engine, decision)
    elif pressure.open:
        with pressure:
            _render_pressure(df)
    elif motion.open:
        with motion:
            render_raw_motion(df, include_charts=True, expander=False)
    elif why.open:
        with why:
            _render_why(engine, decision, prediction)
    elif history.open:
        with history:
            render_recent_status(db.get_predictions(user_id=uid, limit=12) if uid else [])


def _render_trend(uid: int | None, engine: Any, decision: Any) -> None:
    db = get_database()
    rows = db.get_predictions(user_id=uid, limit=60) if uid else []
    if rows:
        st.plotly_chart(plot_risk_trend(pd.DataFrame(rows), engine.risk_threshold, height=260), width="stretch")
    else:
        st.caption("No classified window yet.")
    if decision is not None:
        with st.container(horizontal=True):
            st.metric("Slip risk", f"{decision.risk_score:.1f}%")
            st.metric("Confidence", f"{decision.confidence_pct:.1f}%")
            st.metric(
                "Risk windows in a row",
                f"{min(decision.consecutive_count, decision.required_consecutive)} of {decision.required_consecutive}",
                help="The count keeps rising while risk persists; the alarm needs this many in a row.",
            )


def _render_pressure(df: pd.DataFrame) -> None:
    sm: SensorManager = st.session_state.sensor_manager
    latest = sm.get_latest_sample()
    with st.container(horizontal=True):
        for label, key in (("Heel", "heel"), ("Mid-foot", "mid"), ("Toe", "toe")):
            st.metric(label, f"{float(latest[key]):.0f} kPa" if latest else "—")
    st.plotly_chart(plot_pressure_channels(df.tail(150), height=260), width="stretch")


def _render_why(engine: Any, decision: Any, prediction: dict[str, Any] | None) -> None:
    st.markdown(window_alarm_reason(decision, engine))
    gait = (prediction or {}).get("gait") if isinstance(prediction, dict) else None
    if isinstance(gait, dict) and gait.get("sentence"):
        cadence = gait.get("cadence_per_min")
        st.caption(
            f"Gait phase: {gait.get('dominant_phase') or '—'} · Centre of pressure: {gait.get('cop_label') or '—'} · "
            f"Heel strikes: {f'{cadence:.0f}/min' if cadence else '—'}. Estimated from three pressure sensors and the six-axis IMU."
        )
    render_alarm_rules(engine, st.session_state.alert_manager)


def render_recent_status(rows: list[dict[str, Any]], limit: int = 12) -> None:
    """Recent decisions using the same status words as the hero."""
    if not rows:
        st.caption("No classified window yet.")
        return
    table = pd.DataFrame(
        [
            {
                "Time": row.get("timestamp", ""),
                "Scenario": row.get("scenario", ""),
                "Status": row.get("decision_status", ""),
                "Risk": float(row["risk_prob"]) * 100 if row.get("risk_prob") is not None else None,
                "Confidence": float(row["confidence"]) * 100 if row.get("confidence") is not None else None,
                "Windows": row.get("consecutive_count", ""),
            }
            for row in rows[:limit]
        ]
    )
    st.dataframe(
        table,
        hide_index=True,
        column_config={
            "Risk": st.column_config.ProgressColumn("Risk", format="%.0f%%", min_value=0, max_value=100),
            "Confidence": st.column_config.NumberColumn("Confidence", format="%.0f%%"),
        },
    )


def render_raw_motion(df: pd.DataFrame, *, include_charts: bool = False, expander: bool = True) -> None:
    """Accelerometer and gyroscope charts plus the latest raw sample."""
    sm: SensorManager = st.session_state.sensor_manager
    latest = sm.get_latest_sample()

    def _body() -> None:
        if include_charts and df is not None and not df.empty:
            left, right = st.columns(2)
            with left:
                st.plotly_chart(plot_imu_accel(df.tail(150), height=230), width="stretch")
            with right:
                st.plotly_chart(plot_imu_gyro(df.tail(150), height=230), width="stretch")
        if latest:
            raw = pd.DataFrame(
                [
                    {
                        "Accel X (m/s²)": latest.get("ax"),
                        "Accel Y (m/s²)": latest.get("ay"),
                        "Accel Z (m/s²)": latest.get("az"),
                        "Gyro X (rad/s)": latest.get("gx"),
                        "Gyro Y (rad/s)": latest.get("gy"),
                        "Gyro Z (rad/s)": latest.get("gz"),
                    }
                ]
            )
            st.dataframe(raw, hide_index=True)
        else:
            st.caption("No motion sample yet.")

    if expander:
        with st.expander("Raw accelerometer and gyroscope", expanded=False):
            _body()
    else:
        _body()
