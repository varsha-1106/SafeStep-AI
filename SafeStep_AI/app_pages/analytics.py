"""Explore recent monitoring records and held-out model evaluation."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from modules.analytics import compute_monitoring_summary, compute_user_comparison
from utils.helpers import get_ai_model, get_database, plot_confusion_matrix, plot_risk_trend
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
model = get_ai_model()

render_page_heading("Performance")
monitoring, evaluation = st.tabs(["Monitoring records", "Synthetic evaluation"])

with monitoring:
    names = {user["user_id"]: user["name"] for user in db.list_users()}
    wearer = st.selectbox(
        "Wearer", [None, *names], format_func=lambda uid: names.get(uid, "All wearers"), width=260
    )
    summary = compute_monitoring_summary(db, user_id=wearer)
    total = summary["total_observations"]
    render_readouts(
        ("Classified windows", f"{total:,}"),
        ("Confirmed risk", f"{summary['confirmed_predictions']:,}"),
        ("Logged alerts", f"{summary['total_alerts']:,}"),
        ("Mean inference", f"{summary['avg_processing_ms']:.1f} ms" if total else "—"),
    )

    predictions = summary["predictions_df"]
    alerts = summary["alerts_df"]
    trend, breakdown = st.columns([1.7, 1], gap="large")
    with trend:
        render_section("Risk over time")
        if predictions.empty:
            st.info("Classified windows will appear here after a monitoring run.")
        else:
            fig = plot_risk_trend(predictions, risk_threshold=st.session_state.risk_engine.risk_threshold, height=320)
            st.plotly_chart(fig.update_layout(title_text=" "), width="stretch")
    with breakdown:
        render_section("Decisions")
        outcomes = [
            ("NORMAL", summary["normal_predictions"]),
            ("UNCERTAIN", summary["uncertain_predictions"]),
            ("RISK CONFIRMED", summary["confirmed_predictions"]),
        ]
        if total:
            for status, count in outcomes:
                st.progress(count / total, text=f"{status.title()} · {count:,}")
        else:
            st.caption("No decisions recorded.")

        if not alerts.empty:
            render_section("Log by severity")
            counts = alerts["severity"].value_counts()
            st.dataframe(counts.rename_axis("Severity").reset_index(name="Alerts"), hide_index=True, width="stretch")

        fpr = summary["simulated_fpr"]
        if fpr is not None:
            st.caption(f"Simulated false alarms: {fpr:.1%} of {summary['fpr_sample_size']:,} normal-walking windows.")

    if wearer is None:
        with st.expander("Compare wearer records"):
            comparison = compute_user_comparison(db)
            if comparison.empty:
                st.caption("No wearer profiles.")
            else:
                st.dataframe(comparison, hide_index=True, width="stretch")

with evaluation:
    st.caption("Evaluation uses held-out simulated wearers. Physical sensor validation is pending.")
    metrics = model.metadata or db.get_latest_training_record() or {}
    if not metrics:
        st.info("Train a model to see evaluation results.")
    else:
        precision = metrics.get("precision", metrics.get("precision_score"))
        recall = metrics.get("recall", metrics.get("recall_score"))
        scores = [("Accuracy", metrics.get("accuracy")), ("Precision", precision),
                  ("Recall", recall), ("F1", metrics.get("f1_score"))]
        render_readouts(*((name, f"{score:.1%}" if score is not None else "—") for name, score in scores))
        samples = metrics.get("n_test_samples", metrics.get("n_samples"))
        matrix, features = st.columns([1, 1.2], gap="large")
        with matrix:
            render_section("Classification results", f"{samples:,} test samples" if samples else "")
            if metrics.get("confusion_matrix"):
                fig = plot_confusion_matrix(metrics["confusion_matrix"], height=320)
                st.plotly_chart(fig.update_layout(title_text=" "), width="stretch")
        with features:
            render_section("Model feature importance")
            importances = metrics.get("feature_importances", {})
            if importances:
                strongest = sorted(importances.items(), key=lambda item: item[1], reverse=True)[:10][::-1]
                fig = go.Figure(go.Bar(
                    x=[value for _, value in strongest],
                    y=[name.replace("_", " ") for name, _ in strongest],
                    orientation="h", marker_color="#8795AC",
                ))
                fig.update_layout(title_text=" ", height=320, margin=dict(l=10, r=14, t=12, b=30),
                                  xaxis_title="Importance", yaxis=dict(automargin=True))
                st.plotly_chart(fig, width="stretch")
            else:
                st.caption("Feature importance is unavailable for this result.")
        if metrics.get("validation_note"):
            st.caption(str(metrics["validation_note"]))
