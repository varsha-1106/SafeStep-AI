"""Review, acknowledge, and export logged risk events."""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from modules.analytics import compute_monitoring_summary
from modules.report_generator import alerts_to_csv_bytes, generate_session_report_markdown, predictions_to_csv_bytes
from modules.sensor_manager import SensorManager
from utils.demo_alarm import render_shoe_command
from utils.helpers import get_active_user, get_ai_model, get_database
from utils.monitor_layout import refresh_monitor_view, render_simulation_control_bar
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
sm: SensorManager = st.session_state.sensor_manager

render_page_heading("Alert log")

with st.expander("Monitoring controls"):
    render_simulation_control_bar(start_key="alert_start_btn", stop_key="alert_stop_btn", step_key="alert_step_btn")


@st.fragment(run_every="1.25s" if sm.is_monitoring else None)
def render_log() -> None:
    if sm.is_monitoring:
        _frame, _prediction, decision = refresh_monitor_view()
        render_shoe_command(decision)

    names = {user["user_id"]: user["name"] for user in db.list_users()}
    today = datetime.now().date()
    with st.container(horizontal=True, gap="small", vertical_alignment="bottom"):
        wearer = st.selectbox(
            "Wearer", [None, *names], format_func=lambda uid: names.get(uid, "All wearers"),
            key="ah_user_filter", width=195,
        )
        severity = st.selectbox("Severity", ["All", "HIGH", "CRITICAL"], key="ah_sev_filter", width=140)
        state = st.selectbox(
            "Status", ["All", "Open", "Acknowledged"], key="ah_ack_filter", width=160
        )
        dates = st.date_input("Date range", (today - timedelta(days=30), today), key="ah_date_range", width=230)

    acknowledged = {"All": None, "Open": 0, "Acknowledged": 1}[state]
    alerts = db.get_alerts(user_id=wearer, severity=severity, acknowledged=acknowledged, limit=1000)
    if isinstance(dates, (tuple, list)) and len(dates) == 2:
        start, end = (date.isoformat() for date in dates)
        alerts = [event for event in alerts if start <= str(event["timestamp"])[:10] <= end]

    open_ids = [event["alert_id"] for event in alerts if not event["acknowledged"]]
    render_readouts(
        ("Matching events", f"{len(alerts):,}"), ("Open", f"{len(open_ids):,}"),
        ("Critical", f"{sum(event['severity'] == 'CRITICAL' for event in alerts):,}"),
    )

    if alerts:
        queue, detail = st.columns([1.8, 1], gap="large")
        with queue:
            render_section("Events")
            st.dataframe(
                pd.DataFrame([
                    {
                        "Event": event["alert_id"], "Time": event["timestamp"], "Wearer": event["user_name"],
                        "Severity": event["severity"], "Risk": event["risk_score"],
                        "Status": "Acknowledged" if event["acknowledged"] else "Open",
                        "Source": event["source_mode"],
                    }
                    for event in alerts
                ]),
                hide_index=True, width="stretch",
                column_config={
                    "Event": st.column_config.NumberColumn(format="#%d"),
                    "Risk": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f%%"),
                },
            )
            if open_ids and st.button(f"Acknowledge {len(open_ids)} matching {'alert' if len(open_ids) == 1 else 'alerts'}"):
                count = db.acknowledge_alerts(open_ids)
                st.toast(f"Acknowledged {count} alerts.")
                st.rerun()

        with detail:
            render_section("Event details")
            with st.container(border=True):
                event_map = {event["alert_id"]: event for event in alerts}
                alert_id = st.selectbox("Event", list(event_map), format_func=lambda value: f"#{value}")
                event = event_map[alert_id]
                render_readouts(
                    ("Risk", f"{event['risk_score']:.0f}%"),
                    ("Confidence", f"{event['confidence']:.0f}%"),
                )
                st.caption(
                    " · ".join(f"{label} {event[key]:.0f} kPa" for label, key in
                               [("Heel", "heel"), ("Mid-foot", "mid"), ("Toe", "toe")])
                )
                if event["acknowledged"]:
                    st.caption("Acknowledged")
                elif st.button("Acknowledge Selected Event", type="primary"):
                    db.acknowledge_alert(alert_id)
                    st.toast(f"Acknowledged alert #{alert_id}.")
                    st.rerun()
    else:
        st.info("No events match these filters.")

    with st.popover("Export", icon=":material/download:"):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        st.download_button("Filtered alerts (CSV)", alerts_to_csv_bytes(alerts), f"safestep_alerts_{stamp}.csv", "text/csv")
        predictions = db.get_predictions(user_id=wearer, limit=1000)
        st.download_button(
            "Wearer predictions (CSV)", predictions_to_csv_bytes(predictions),
            f"safestep_predictions_{stamp}.csv", "text/csv",
        )
        report = generate_session_report_markdown(
            user=db.get_user(wearer) if wearer is not None else get_active_user(),
            summary=compute_monitoring_summary(db, user_id=wearer), model_metadata=get_ai_model().metadata, alerts=alerts,
        )
        st.download_button("Session report (Markdown)", report, f"safestep_session_report_{stamp}.md", "text/markdown")


render_log()
