"""Laptop demo alarm: visible gates, plain reason, and one short beep per raised alert."""

from __future__ import annotations

import streamlit as st

from modules.alert_system import AlertManager
from modules.risk_engine import RiskDecisionEngine, explain_alarm_outcome


def record_window_outcome(prediction: dict | None, decision, alert_event: dict | None) -> None:
    """Remember the latest window so the screen and the beep use the same decision."""
    st.session_state.last_prediction = prediction
    st.session_state.last_decision = decision
    st.session_state.last_alarm_raised = alert_event is not None
    if alert_event is not None:
        st.session_state.last_alert_event = alert_event


def arm_demo_audio() -> None:
    """Unlock a short beep on the first click. Later alarms can play if the browser allows it."""
    st.html(
        """
        <script>
        (function () {
          if (window.__ssArmed) return;
          window.__ssArmed = true;
          const arm = function () {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) return;
            if (!window.__ssAudio) window.__ssAudio = new Ctx();
            if (window.__ssAudio.state === "suspended") window.__ssAudio.resume();
          };
          document.addEventListener("pointerdown", arm, true);
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def play_demo_beep(alert_id: int) -> None:
    """Play once per alert id. A repeat render of the same alarm stays silent."""
    token = str(int(alert_id))
    if st.session_state.get("played_alarm_id") == token:
        return
    st.session_state.played_alarm_id = token
    st.html(
        f"""
        <script>
        (function () {{
          const token = "{token}";
          if (window.__ssPlayed === token) return;
          const ctx = window.__ssAudio;
          if (!ctx) return;
          const tone = function (freq, t0, dur) {{
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = "sine";
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.0001, t0);
            gain.gain.exponentialRampToValueAtTime(0.06, t0 + 0.02);
            gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(t0);
            osc.stop(t0 + dur + 0.02);
          }};
          const start = function () {{
            if (window.__ssPlayed === token) return;
            window.__ssPlayed = token;
            const t = ctx.currentTime;
            tone(880, t, 0.12);
            tone(1175, t + 0.14, 0.16);
          }};
          if (ctx.state === "suspended") ctx.resume().then(start).catch(function () {{}});
          else start();
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def render_alarm_rules(engine: RiskDecisionEngine, alert_mgr: AlertManager) -> None:
    """Show the gates the alarm actually uses."""
    conf_pct = engine.confidence_threshold * 100.0
    risk_pct = engine.risk_threshold * 100.0
    windows = engine.required_consecutive
    cooldown = alert_mgr.cooldown_seconds
    st.markdown(
        f"""
| Gate | Setting | Effect |
|---|---|---|
| Model confidence | {conf_pct:.0f}% | Below this the window is UNCERTAIN and no alarm is raised |
| Slip-risk probability | {risk_pct:.0f}% | At or above this the window counts as risky |
| Risky windows in a row | {windows} | Needed before RISK CONFIRMED |
| Alert cooldown | {cooldown:.0f} s | The shoe alert does not repeat inside this time |
"""
    )
    command = shoe_command_text()
    if command:
        st.caption("Last shoe command")
        st.code(command, language="json")


def window_alarm_reason(decision, engine: RiskDecisionEngine) -> str:
    """Plain reason for the current window, including the cooldown."""
    if decision is None:
        return "No decision window yet, so no alarm is raised."
    alert_mgr: AlertManager = st.session_state.alert_manager
    user_id = st.session_state.get("active_user_id")
    remaining = alert_mgr.cooldown_remaining(int(user_id)) if user_id is not None else 0.0
    prediction = st.session_state.get("last_prediction") or {}
    gait = prediction.get("gait") if isinstance(prediction, dict) else None
    gait_note = str(gait.get("sentence") or "") if isinstance(gait, dict) else ""
    return explain_alarm_outcome(
        decision,
        alarm_raised=bool(st.session_state.get("last_alarm_raised")),
        cooldown_remaining=remaining,
        confidence_threshold=engine.confidence_threshold,
        risk_threshold=engine.risk_threshold,
        cooldown_seconds=alert_mgr.cooldown_seconds,
        gait_note=gait_note,
    )


def render_shoe_command(decision) -> None:
    """When a new alert is raised: one beep and one toast. The command itself is in Details."""
    if decision is None or decision.decision_status != "RISK CONFIRMED":
        return
    event = st.session_state.get("last_alert_event") or {}
    if not event.get("vibration_command") or not st.session_state.get("last_alarm_raised"):
        return
    alert_id = int(event["alert_id"])
    if st.session_state.get("toasted_alarm_id") != alert_id:
        st.session_state.toasted_alarm_id = alert_id
        st.toast("Near-slip confirmed. Shoe alert sent.", icon=":material/vibration:")
    with st.container(key="ss_beep"):  # hidden in CSS so the beep script never shifts the layout
        play_demo_beep(alert_id)


def shoe_command_text() -> str | None:
    """The last vibration command sent to the shoe, if any."""
    event = st.session_state.get("last_alert_event") or {}
    return event.get("vibration_command")
