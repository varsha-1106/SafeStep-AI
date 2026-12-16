"""Monitoring analytics and labelled performance metrics computation."""

from __future__ import annotations

from typing import Any

import pandas as pd

from database.database import DatabaseManager


def compute_monitoring_summary(
    db: DatabaseManager,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Compute real analytics from SQLite prediction_history and alert_history."""
    preds = db.get_predictions(user_id=user_id, limit=2000)
    alerts = db.get_alerts(user_id=user_id, limit=2000)

    pred_df = pd.DataFrame(preds) if preds else pd.DataFrame()
    alert_df = pd.DataFrame(alerts) if alerts else pd.DataFrame()

    total_obs = len(pred_df)
    normal_cnt = int((pred_df["decision_status"] == "NORMAL").sum()) if total_obs else 0
    uncertain_cnt = int((pred_df["decision_status"] == "UNCERTAIN").sum()) if total_obs else 0
    confirmed_cnt = int((pred_df["decision_status"] == "RISK CONFIRMED").sum()) if total_obs else 0
    avg_proc_ms = float(pred_df["processing_time_ms"].mean()) if total_obs else 0.0

    # Ground-truth FPR computed ONLY on simulated observations with known Normal Walking label
    fpr_value: float | None = None
    fpr_sample_size = 0
    if total_obs and "scenario" in pred_df.columns:
        normal_gt = pred_df[pred_df["scenario"] == "Normal Walking"]
        fpr_sample_size = len(normal_gt)
        if fpr_sample_size > 0:
            false_positives = int((normal_gt["decision_status"] == "RISK CONFIRMED").sum())
            fpr_value = round(false_positives / fpr_sample_size, 4)

    return {
        "total_observations": total_obs,
        "normal_predictions": normal_cnt,
        "uncertain_predictions": uncertain_cnt,
        "confirmed_predictions": confirmed_cnt,
        "total_alerts": len(alert_df),
        "unacknowledged_alerts": int((alert_df["acknowledged"] == 0).sum()) if not alert_df.empty else 0,
        "avg_processing_ms": round(avg_proc_ms, 3),
        "simulated_fpr": fpr_value,
        "fpr_sample_size": fpr_sample_size,
        "predictions_df": pred_df,
        "alerts_df": alert_df,
    }


def compute_user_comparison(db: DatabaseManager) -> pd.DataFrame:
    """Aggregate prediction and alert statistics per user profile."""
    users = db.list_users()
    preds = db.get_predictions(limit=5000)
    alerts = db.get_alerts(limit=5000)

    pred_df = pd.DataFrame(preds) if preds else pd.DataFrame()
    alert_df = pd.DataFrame(alerts) if alerts else pd.DataFrame()

    rows: list[dict[str, Any]] = []
    for u in users:
        uid = int(u["user_id"])
        u_preds = pred_df[pred_df["user_id"] == uid] if not pred_df.empty else pd.DataFrame()
        u_alerts = alert_df[alert_df["user_id"] == uid] if not alert_df.empty else pd.DataFrame()
        rows.append(
            {
                "User ID": uid,
                "Name": u["name"],
                "Calibration": u["calibration_status"],
                "Fit State": u["fit_state"],
                "Observations": len(u_preds),
                "Avg Risk (%)": round(float(u_preds["risk_prob"].mean()) * 100.0, 1) if not u_preds.empty else 0.0,
                "Confirmed Alerts": len(u_alerts),
            }
        )
    return pd.DataFrame(rows)
