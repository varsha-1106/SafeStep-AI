"""Module 11: Performance Analytics (Synthetic ML Evaluation + Monitoring Telemetry)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from modules.analytics import compute_monitoring_summary, compute_user_comparison
from utils.helpers import get_ai_model, get_database, plot_confusion_matrix, plot_risk_trend

db = get_database()
model = get_ai_model()

st.subheader("Performance & Safety Analytics", icon=":material/analytics:")
st.info(
    "Evaluation Integrity Notice: Machine learning classification metrics below come exclusively from "
    "held-out synthetic simulation subjects. Real-world physical sensor validation awaits ESP32 hardware trials.",
    icon=":material/science:",
)

# Section 1: Synthetic Machine Learning Metrics
meta = model.metadata or {}
latest_train = db.get_latest_training_record()
metrics_src = meta if meta else (latest_train or {})

with st.container(border=True):
    st.markdown("#### 1. Synthetic-data results")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Synthetic test accuracy", f"{metrics_src.get('accuracy', 0.0) * 100:.2f}%")
    c2.metric("Synthetic precision", f"{metrics_src.get('precision', metrics_src.get('precision_score', 0.0)) * 100:.2f}%")
    c3.metric("Synthetic recall", f"{metrics_src.get('recall', metrics_src.get('recall_score', 0.0)) * 100:.2f}%")
    c4.metric("Synthetic F1", f"{metrics_src.get('f1_score', 0.0) * 100:.2f}%")
    c5.metric("Synthetic test samples", str(metrics_src.get("n_test_samples", metrics_src.get("n_samples", 0))))
    st.caption(
        "Synthetic-data results from held-out simulated subjects. Not a clinical validation. "
        + str(metrics_src.get("validation_note") or "")
    )

    col_cm, col_imp = st.columns(2)
    with col_cm:
        cm = metrics_src.get("confusion_matrix", [[0, 0], [0, 0]])
        st.plotly_chart(plot_confusion_matrix(cm, height=300), width="stretch")
    with col_imp:
        imps = metrics_src.get("feature_importances", {})
        if imps:
            top_items = list(imps.items())[:10]
            imp_df = pd.DataFrame(top_items, columns=["Feature", "Importance"]).iloc[::-1]
            fig_imp = go.Figure(
                go.Bar(x=imp_df["Importance"], y=imp_df["Feature"], orientation="h", marker_color="#06B6D4")
            )
            fig_imp.update_layout(
                title="Top 10 Random Forest Feature Importances",
                height=300,
                margin=dict(l=140, r=20, t=42, b=32),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="#0F172A",
                font=dict(color="#CBD5E1"),
            )
            st.plotly_chart(fig_imp, width="stretch")

# Section 2: Application Monitoring Metrics (All Logged Activity)
summary = compute_monitoring_summary(db, user_id=None)
with st.container(border=True):
    st.markdown("#### 2. Simulated Application Monitoring Metrics")
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Total Windows", str(summary["total_observations"]))
    m2.metric("Normal", str(summary["normal_predictions"]))
    m3.metric("Uncertain", str(summary["uncertain_predictions"]))
    m4.metric("Confirmed Risk", str(summary["confirmed_predictions"]))
    m5.metric(
        "Simulated FPR",
        f"{summary['simulated_fpr'] * 100:.2f}%" if summary["simulated_fpr"] is not None else "N/A",
        help="False-positive rate calculated only when simulated 'Normal Walking' scenario ground-truth is logged.",
    )
    m6.metric("Avg Inference", f"{summary['avg_processing_ms']:.2f} ms")

pred_df: pd.DataFrame = summary["predictions_df"]
alert_df: pd.DataFrame = summary["alerts_df"]

col_c1, col_c2 = st.columns(2)
with col_c1:
    with st.container(border=True):
        if not pred_df.empty:
            counts = pred_df["decision_status"].value_counts().reset_index()
            counts.columns = ["Decision", "Count"]
            fig_pie = px.bar(
                counts, x="Decision", y="Count", color="Decision",
                color_discrete_map={"NORMAL": "#10B981", "UNCERTAIN": "#F59E0B", "RISK CONFIRMED": "#EF4444"},
                title="Decision Outcome Distribution",
            )
            fig_pie.update_layout(
                height=290, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#0F172A", font=dict(color="#CBD5E1")
            )
            st.plotly_chart(fig_pie, width="stretch")
        else:
            st.caption("No prediction history logged yet.")

with col_c2:
    with st.container(border=True):
        st.plotly_chart(
            plot_risk_trend(pred_df, risk_threshold=st.session_state.risk_engine.risk_threshold, height=290),
            width="stretch",
        )

# Section 3: Pressure & Motion Variation + User Comparison
col_v1, col_v2 = st.columns(2)
with col_v1:
    with st.container(border=True):
        st.markdown("#### User Profile Comparison")
        comp_df = compute_user_comparison(db)
        if not comp_df.empty:
            st.dataframe(comp_df, hide_index=True)
        else:
            st.caption("No user profiles available.")

with col_v2:
    with st.container(border=True):
        st.markdown("#### Alert Frequency by Severity")
        if not alert_df.empty:
            sev_counts = alert_df["severity"].value_counts().reset_index()
            sev_counts.columns = ["Severity", "Alerts"]
            fig_sev = px.bar(
                sev_counts, x="Severity", y="Alerts", color="Severity",
                color_discrete_map={"HIGH": "#F59E0B", "CRITICAL": "#EF4444"},
                title="Logged Alert Breakdown",
            )
            fig_sev.update_layout(
                height=260, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#0F172A", font=dict(color="#CBD5E1")
            )
            st.plotly_chart(fig_sev, width="stretch")
        else:
            st.caption("No alert events recorded yet.")
