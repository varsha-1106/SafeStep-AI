"""Alert history. Same control bar, gait status, and plantar pressure as the dashboard."""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from modules.analytics import compute_monitoring_summary
from modules.report_generator import (
    alerts_to_csv_bytes,
    generate_session_report_markdown,
    predictions_to_csv_bytes,
)
from modules.sensor_manager import SensorManager
from utils.helpers import get_active_user, get_ai_model, get_database
from utils.monitor_layout import refresh_monitor_view, render_gait_focus, render_simulation_control_bar

db = get_database()
model = get_ai_model()
users = db.list_users()
active_user = get_active_user()
sm: SensorManager = st.session_state.sensor_manager

render_simulation_control_bar(start_key="alert_start_btn", stop_key="alert_stop_btn", step_key="alert_step_btn")


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_alert_status() -> None:
    _df, prediction, decision = refresh_monitor_view()
    render_gait_focus(decision, prediction)


render_alert_status()

st.markdown("**Alert history**")
st.caption("Logged alerts use the same status words. A saved alert is RISK CONFIRMED.")

with st.container(border=True):
    f1, f2, f3, f4 = st.columns([1.2, 1.0, 1.0, 1.2])
    with f1:
        user_options = ["All Users"] + [u["user_id"] for u in users]
        selected_u_filter = st.selectbox(
            "Filter by User",
            options=user_options,
            format_func=lambda x: "All Users" if x == "All Users" else next(u["name"] for u in users if u["user_id"] == x),
            key="ah_user_filter",
        )
    with f2:
        sev_filter = st.selectbox("Severity", ["All", "HIGH", "CRITICAL"], key="ah_sev_filter")
    with f3:
        ack_filter = st.selectbox("Acknowledgement", ["All", "Active Only", "Acknowledged Only"], key="ah_ack_filter")
    with f4:
        today = datetime.now().date()
        date_range = st.date_input(
            "Date Range",
            value=(today - timedelta(days=30), today),
            key="ah_date_range",
        )

uid_arg = None if selected_u_filter == "All Users" else int(selected_u_filter)
ack_arg = None if ack_filter == "All" else (0 if ack_filter == "Active Only" else 1)

alerts = db.get_alerts(user_id=uid_arg, severity=sev_filter, acknowledged=ack_arg, limit=1000)

# Apply date range filter safely
if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    start_d, end_d = date_range[0].isoformat(), date_range[1].isoformat()
    alerts = [a for a in alerts if start_d <= str(a["timestamp"])[:10] <= end_d]

summary = compute_monitoring_summary(db, user_id=uid_arg)

# Action & Export Toolbar
with st.container(border=True):
    c_act, c_exp1, c_exp2, c_exp3 = st.columns(4)
    with c_act:
        if st.button("Acknowledge Filtered Active Alerts", icon=":material/done_all:", width="stretch"):
            count = db.acknowledge_all_alerts(user_id=uid_arg)
            st.success(f"Acknowledged {count} alert(s).")
            st.rerun()
    with c_exp1:
        st.download_button(
            label="Export Alerts CSV",
            data=alerts_to_csv_bytes(alerts),
            file_name=f"safestep_alerts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            icon=":material/download:",
            width="stretch",
        )
    with c_exp2:
        preds = db.get_predictions(user_id=uid_arg, limit=1000)
        st.download_button(
            label="Export Predictions CSV",
            data=predictions_to_csv_bytes(preds),
            file_name=f"safestep_predictions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            icon=":material/download:",
            width="stretch",
        )
    with c_exp3:
        report_user = db.get_user(uid_arg) if uid_arg is not None else active_user
        report_md = generate_session_report_markdown(
            user=report_user,
            summary=summary,
            model_metadata=model.metadata,
            alerts=alerts,
        )
        st.download_button(
            label="Download Session Report (.md)",
            data=report_md.encode("utf-8"),
            file_name=f"safestep_session_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md",
            mime="text/markdown",
            icon=":material/description:",
            width="stretch",
        )

if alerts:
    df_alerts = pd.DataFrame(alerts)
    df_alerts["Acknowledgement"] = df_alerts["acknowledged"].map({1: "Acknowledged", 0: "Active"})
    display_cols = [
        "alert_id", "user_name", "timestamp", "source_mode", "severity",
        "risk_score", "confidence", "decision_status", "heel", "mid", "toe", "Acknowledgement",
    ]
    st.dataframe(
        df_alerts[display_cols].rename(
            columns={
                "alert_id": "Event ID",
                "user_name": "User",
                "timestamp": "Timestamp",
                "source_mode": "Mode",
                "severity": "Severity",
                "risk_score": "Risk (%)",
                "confidence": "Confidence (%)",
                "decision_status": "Gait status",
                "heel": "Heel (kPa)",
                "mid": "Mid (kPa)",
                "toe": "Toe (kPa)",
            }
        ),
        hide_index=True,
    )

    active_ids = [a["alert_id"] for a in alerts if not a["acknowledged"]]
    if active_ids:
        with st.container(border=True):
            c_sel, c_btn = st.columns([2.0, 1.0])
            with c_sel:
                ack_id = st.selectbox("Acknowledge Individual Event ID", options=active_ids, key="ah_single_ack_id")
            with c_btn:
                st.space("small")
                if st.button("Acknowledge Selected Event", icon=":material/check:", width="stretch"):
                    db.acknowledge_alert(ack_id)
                    st.success(f"Alert #{ack_id} marked as acknowledged.")
                    st.rerun()
else:
    st.info("No alerts match these filters. Confirm a risk window on AI & Hazard Detection to log RISK CONFIRMED.", icon=":material/notifications_off:")
