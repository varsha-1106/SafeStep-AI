"""CSV and Markdown session report generator for SafeStep AI."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd


def alerts_to_csv_bytes(alerts: list[dict[str, Any]]) -> bytes:
    """Serialize alert history records to UTF-8 CSV bytes."""
    if not alerts:
        cols = [
            "alert_id", "user_id", "user_name", "timestamp", "source_mode",
            "severity", "risk_score", "confidence", "decision_status",
            "heel", "mid", "toe", "ax", "ay", "az", "gx", "gy", "gz",
            "vibration_command", "acknowledged", "notes",
        ]
        return pd.DataFrame(columns=cols).to_csv(index=False).encode("utf-8")
    df = pd.DataFrame(alerts)
    return df.to_csv(index=False).encode("utf-8")


def predictions_to_csv_bytes(predictions: list[dict[str, Any]]) -> bytes:
    """Serialize prediction history records to UTF-8 CSV bytes."""
    if not predictions:
        return pd.DataFrame(
            columns=[
                "prediction_id", "user_id", "timestamp", "source_mode", "scenario",
                "predicted_class", "normal_prob", "risk_prob", "confidence",
                "decision_status", "consecutive_count", "deviation_index", "explanation",
            ]
        ).to_csv(index=False).encode("utf-8")
    return pd.DataFrame(predictions).to_csv(index=False).encode("utf-8")


def generate_session_report_markdown(
    user: dict[str, Any] | None,
    summary: dict[str, Any],
    model_metadata: dict[str, Any],
    alerts: list[dict[str, Any]],
) -> str:
    """Build a structured downloadable session report in Markdown format."""
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    user_name = user["name"] if user else "All Users"
    cal_status = user["calibration_status"] if user else "N/A"
    fit_state = user["fit_state"] if user else "N/A"

    lines = [
        "# SafeStep AI — Session Monitoring & Hazard Report",
        f"- **Generated At:** {generated_at}",
        f"- **Active Profile:** {user_name}",
        f"- **Calibration Status:** {cal_status}",
        f"- **AdaptiveFit State:** {fit_state}",
        "",
        "## 1. Monitoring Summary (Software Prototype Data)",
        f"- **Total Prediction Windows:** {summary.get('total_observations', 0)}",
        f"- **Normal Predictions:** {summary.get('normal_predictions', 0)}",
        f"- **Uncertain Predictions:** {summary.get('uncertain_predictions', 0)}",
        f"- **Confirmed Slip-Risk Windows:** {summary.get('confirmed_predictions', 0)}",
        f"- **Total Logged Alerts:** {summary.get('total_alerts', 0)}",
        f"- **Unacknowledged Alerts:** {summary.get('unacknowledged_alerts', 0)}",
        f"- **Average Inference Time:** {summary.get('avg_processing_ms', 0.0):.3f} ms",
        "",
        "## 2. Synthetic-data results",
        f"- **Algorithm:** {model_metadata.get('model_name', 'RandomForestClassifier')}",
        f"- **Dataset Type:** {model_metadata.get('dataset_type', 'Synthetic Simulation')}",
        f"- **Synthetic Accuracy:** {model_metadata.get('accuracy', 0.0) * 100:.2f}% on held-out synthetic subjects only. Not a clinical validation.",
        f"- **Synthetic F1-Score:** {model_metadata.get('f1_score', 0.0) * 100:.2f}%",
        f"- **Last Trained:** {model_metadata.get('trained_at', 'N/A')}",
        "",
        "## 3. Recent Alert Events (Top 15)",
    ]

    if not alerts:
        lines.append("No alerts recorded in the selected filter range.")
    else:
        lines.append("| Alert ID | Timestamp | Mode | Severity | Risk (%) | Confidence (%) | Status |")
        lines.append("|---|---|---|---|---|---|---|")
        for a in alerts[:15]:
            ack_txt = "Acknowledged" if a.get("acknowledged") else "Active"
            lines.append(
                f"| {a.get('alert_id')} | {a.get('timestamp')} | {a.get('source_mode')} | "
                f"{a.get('severity')} | {a.get('risk_score'):.1f} | {a.get('confidence'):.1f} | {ack_txt} |"
            )

    lines.extend(
        [
            "",
            "---",
            "*Disclaimer: SafeStep AI software prototype uses simulated sensor telemetry unless an ESP32 hardware stream is explicitly connected. Model metrics reflect synthetic-data evaluation only.*",
        ]
    )
    return "\n".join(lines)
