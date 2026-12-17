"""Shared state helpers and Plotly dark industrial chart builders."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from database.database import DatabaseManager
from modules.adaptive_fit import recommend_adjustment_state
from modules.alert_system import AlertManager
from modules.ai_model import SlipRiskModel
from modules.gait_analysis import annotate_decision, prepare_gait
from modules.hardware_serial import list_available_ports
from modules.risk_engine import RiskDecision, RiskDecisionEngine
from utils.demo_alarm import record_window_outcome
from modules.sensor_manager import SensorManager


@st.cache_resource
def get_database() -> DatabaseManager:
    """One manager per process; it rebuilds the database file if that goes missing."""
    return DatabaseManager()


def get_ai_model() -> SlipRiskModel:
    # Streamlit re-imports modules after a hot update but keeps cached objects. Keying on the
    # class means new model code is used straight away instead of an instance of the old one.
    return _load_ai_model(id(SlipRiskModel))


@st.cache_resource
def _load_ai_model(class_id: int) -> SlipRiskModel:
    model = SlipRiskModel()
    if not model.is_loaded:
        model.ensure_ready(db=get_database())
    return model


def init_session_state() -> None:
    """Initialize per-session objects once cleanly."""
    db = get_database()
    settings = db.get_settings()

    if "app_start_mono" not in st.session_state:
        st.session_state.app_start_mono = time.monotonic()
    if "active_user_id" not in st.session_state:
        users = db.list_users()
        st.session_state.active_user_id = users[0]["user_id"] if users else None
    if "sensor_manager" not in st.session_state:
        sm = SensorManager()
        mode = settings.get("operating_mode", "SIMULATION")
        # The saved mode is shared by every visitor. With no USB serial device (always so on
        # a hosted copy) hardware mode can never receive data, so start in the simulator.
        has_device = any("USB" in port["hwid"].upper() for port in list_available_ports())
        sm.set_mode("SIMULATION" if mode == "HARDWARE" and not has_device else mode)
        sm.simulator.set_sampling_hz(int(float(settings.get("sampling_hz", config.DEFAULT_SIMULATION_HZ))))
        sm.simulator.set_scenario(config.DEMO_SCENARIO)
        st.session_state.sensor_manager = sm
    if "risk_engine" not in st.session_state:
        st.session_state.risk_engine = RiskDecisionEngine(
            confidence_threshold=float(settings.get("confidence_threshold", config.DEFAULT_CONFIDENCE_THRESHOLD)),
            risk_threshold=float(settings.get("risk_threshold", config.DEFAULT_RISK_THRESHOLD)),
            required_consecutive=int(float(settings.get("consecutive_windows", config.DEFAULT_CONSECUTIVE_WINDOWS))),
        )
    if "alert_manager" not in st.session_state:
        st.session_state.alert_manager = AlertManager(db=db)
    if "session_id" not in st.session_state:
        st.session_state.session_id = f"sess-{int(time.time())}"
    if "last_prediction" not in st.session_state:
        st.session_state.last_prediction = None
    if "last_decision" not in st.session_state:
        st.session_state.last_decision = None
    if "last_alert_event" not in st.session_state:
        st.session_state.last_alert_event = None
    if "last_alarm_raised" not in st.session_state:
        st.session_state.last_alarm_raised = False
    if "played_alarm_id" not in st.session_state:
        st.session_state.played_alarm_id = None
    if "sim_paused" not in st.session_state:
        st.session_state.sim_paused = False
    if "persist_telemetry" not in st.session_state:
        st.session_state.persist_telemetry = True


def get_active_user() -> dict[str, Any] | None:
    db = get_database()
    uid = st.session_state.get("active_user_id")
    if uid is not None:
        user = db.get_user(uid)
        if user is not None:
            return user
    users = db.list_users()
    if users:
        st.session_state.active_user_id = users[0]["user_id"]
        return users[0]
    return None


def run_live_pipeline_step(batch_size: int = 10, log_to_db: bool = True) -> tuple[pd.DataFrame, dict[str, Any] | None, RiskDecision | None]:
    """Acquire sensor batch, run AI inference on latest window, evaluate risk, and log alerts."""
    db = get_database()
    user = get_active_user()
    if user is None:
        return pd.DataFrame(), None, None

    uid = int(user["user_id"])
    sm: SensorManager = st.session_state.sensor_manager
    sm.simulator.set_user_gait_profile(uid, float(user.get("foot_length_mm", 265.0)))

    batch = sm.step(batch_size=batch_size)
    if batch and log_to_db and st.session_state.get("persist_telemetry", True):
        db.insert_sensor_readings_batch(
            user_id=uid,
            session_id=st.session_state.session_id,
            source_mode=sm.mode,
            scenario=sm.simulator.scenario if sm.mode == "SIMULATION" else "Hardware Stream",
            readings=batch,
        )

    df = sm.get_buffer_df()
    if len(df) < 10:
        return df, st.session_state.last_prediction, st.session_state.last_decision

    window_df = df.tail(config.WINDOW_SIZE_SAMPLES)
    calibration = db.get_active_calibration(uid)
    model = get_ai_model()
    if not model.is_loaded:
        return df, None, None

    prediction = model.predict_window(
        window_df,
        calibration=calibration,
        sampling_hz=sm.simulator.sampling_hz,
    )
    prepare_gait(prediction, window_df, sm.simulator.sampling_hz, history_df=df)
    risk_engine: RiskDecisionEngine = st.session_state.risk_engine
    decision = risk_engine.evaluate(uid, prediction)
    annotate_decision(decision, prediction)

    scenario_label = str(window_df["scenario"].iloc[-1]) if "scenario" in window_df.columns else sm.simulator.scenario
    if log_to_db:
        db.insert_prediction(
            user_id=uid,
            source_mode=sm.mode,
            scenario=scenario_label,
            predicted_class=prediction["predicted_class"],
            normal_prob=prediction["normal_prob"],
            risk_prob=prediction["risk_prob"],
            confidence=prediction["confidence"],
            decision_status=decision.decision_status,
            consecutive_count=decision.consecutive_count,
            deviation_index=prediction["deviation_index"],
            explanation=decision.explanation,
            processing_time_ms=prediction["processing_time_ms"],
        )

    alert_mgr: AlertManager = st.session_state.alert_manager
    latest_row = window_df.iloc[-1].to_dict()
    alert_event = alert_mgr.trigger_alert_if_confirmed(
        user_id=uid,
        source_mode=sm.mode,
        decision=decision,
        sensor_snapshot=latest_row,
        serial_client=sm.serial_client,
    )

    record_window_outcome(prediction, decision, alert_event)

    return df, prediction, decision


def format_uptime(start_mono: float) -> str:
    elapsed = max(0, int(time.monotonic() - start_mono))
    mins, secs = divmod(elapsed, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}h {mins:02d}m {secs:02d}s"
    return f"{mins:02d}m {secs:02d}s"


# ----------------------------------------------------------------------
# Plotly Dark Industrial Chart Builders
# ----------------------------------------------------------------------
def _apply_dark_layout(fig: go.Figure, title: str, y_title: str, height: int = 300) -> go.Figure:
    """Quiet chart chrome: no plot background, faint grid, legend top-left, title only when given."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="#C9CDD3"), x=0, xanchor="left") if title else None,
        height=height,
        margin=dict(l=64, r=12, t=40 if title else 28, b=28),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", color="#8B9098", size=11),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1.0, font=dict(size=11), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#171A1F", bordercolor="#2A2E35", font=dict(color="#E6E8EB")),
        xaxis=dict(gridcolor="rgba(255,255,255,0.04)", zeroline=False, showline=False, title=None, ticks=""),
        yaxis=dict(gridcolor="rgba(255,255,255,0.06)", zeroline=False, showline=False, title=dict(text=y_title, font=dict(size=11)), ticks=""),
    )
    return fig


# One colour per channel, used in every chart and in the 3D insole map legend.
CHANNEL_COLORS = {"heel": "#60A5FA", "mid": "#2DD4BF", "toe": "#C084FC"}
AXIS_COLORS = ["#60A5FA", "#2DD4BF", "#C084FC"]


def plot_pressure_channels(df: pd.DataFrame, normalized: bool = False, height: int = 300) -> go.Figure:
    fig = go.Figure()
    if df.empty:
        return _apply_dark_layout(fig, "Plantar Pressure (Waiting for Telemetry)", "kPa", height=height)

    x = list(range(len(df)))
    cols = [("heel_norm", "Heel (Norm)") if normalized else ("heel", "Heel (kPa)"),
            ("mid_norm", "Mid-Foot (Norm)") if normalized else ("mid", "Mid-Foot (kPa)"),
            ("toe_norm", "Toe (Norm)") if normalized else ("toe", "Toe (kPa)")]
    colors = [CHANNEL_COLORS["heel"], CHANNEL_COLORS["mid"], CHANNEL_COLORS["toe"]]

    for (col, label), color in zip(cols, colors):
        fig.add_trace(go.Scatter(x=x, y=df[col], mode="lines", name=label, line=dict(color=color, width=1.8, shape="spline")))

    y_title = "Normalized (0-1)" if normalized else "Pressure (kPa)"
    return _apply_dark_layout(fig, "Three-Channel FSR Plantar Pressure", y_title, height=height)


def plot_imu_accel(df: pd.DataFrame, height: int = 290) -> go.Figure:
    fig = go.Figure()
    if df.empty:
        return _apply_dark_layout(fig, "Accelerometer (Waiting for Telemetry)", "m/s²", height=height)
    x = list(range(len(df)))
    for col, label, color in [
        ("ax", "Accel X", AXIS_COLORS[0]),
        ("ay", "Accel Y", AXIS_COLORS[1]),
        ("az", "Accel Z", AXIS_COLORS[2]),
    ]:
        fig.add_trace(go.Scatter(x=x, y=df[col], mode="lines", name=label, line=dict(color=color, width=1.6)))
    return _apply_dark_layout(fig, "MPU6050 Linear Acceleration (m/s²)", "m/s²", height=height)


def plot_imu_gyro(df: pd.DataFrame, height: int = 290) -> go.Figure:
    fig = go.Figure()
    if df.empty:
        return _apply_dark_layout(fig, "Gyroscope (Waiting for Telemetry)", "rad/s", height=height)
    x = list(range(len(df)))
    for col, label, color in [
        ("gx", "Gyro X", AXIS_COLORS[0]),
        ("gy", "Gyro Y", AXIS_COLORS[1]),
        ("gz", "Gyro Z", AXIS_COLORS[2]),
    ]:
        fig.add_trace(go.Scatter(x=x, y=df[col], mode="lines", name=label, line=dict(color=color, width=1.6)))
    return _apply_dark_layout(fig, "MPU6050 Angular Velocity (rad/s)", "rad/s", height=height)


def plot_foot_pressure_map(heel: float, mid: float, toe: float, height: int = 340) -> go.Figure:
    """Create a clean anatomical sole schematic colored by live FSR pressure zones."""
    fig = go.Figure()

    # Sole outline polygon
    sole_x = [0.35, 0.25, 0.22, 0.28, 0.24, 0.26, 0.36, 0.55, 0.72, 0.78, 0.74, 0.72, 0.65, 0.50, 0.35]
    sole_y = [0.08, 0.16, 0.30, 0.48, 0.66, 0.82, 0.93, 0.96, 0.89, 0.74, 0.56, 0.38, 0.20, 0.08, 0.08]
    fig.add_trace(
        go.Scatter(
            x=sole_x,
            y=sole_y,
            fill="toself",
            fillcolor="rgba(30, 41, 59, 0.55)",
            line=dict(color="#475569", width=2),
            mode="lines",
            hoverinfo="skip",
            showlegend=False,
        )
    )

    zones = [
        ("Toe FSR", 0.50, 0.79, toe),
        ("Mid-Foot FSR", 0.49, 0.50, mid),
        ("Heel FSR", 0.49, 0.21, heel),
    ]

    def _zone_color(kpa: float) -> str:
        ratio = min(1.0, max(0.0, kpa / 320.0))
        if ratio < 0.35:
            return "#3B82F6"
        if ratio < 0.68:
            return "#06B6D4"
        if ratio < 0.85:
            return "#F59E0B"
        return "#EF4444"

    for name, cx, cy, val in zones:
        size = 38 + min(34.0, (val / 350.0) * 34.0)
        color = _zone_color(val)
        fig.add_trace(
            go.Scatter(
                x=[cx],
                y=[cy],
                mode="markers+text",
                marker=dict(size=size, color=color, opacity=0.82, line=dict(color="#F8FAFC", width=2)),
                text=[f"{name}<br>{val:.1f} kPa"],
                textposition="middle center",
                textfont=dict(color="#F8FAFC", size=11),
                hovertemplate=f"<b>{name}</b><br>Pressure: {val:.1f} kPa<extra></extra>",
                showlegend=False,
            )
        )

    total_pressure = float(heel + mid + toe)
    if total_pressure >= 30.0:
        cop = (float(toe) - float(heel)) / (total_pressure + 10.0)
        cop_y = 0.50 + max(-1.0, min(1.0, cop)) * 0.29
        fig.add_trace(
            go.Scatter(
                x=[0.49],
                y=[cop_y],
                mode="markers",
                marker=dict(size=14, color="#F8FAFC", symbol="diamond", line=dict(color="#0F172A", width=2)),
                name="Centre of pressure",
                hovertemplate=f"Centre of pressure {cop:+.2f}<extra></extra>",
                showlegend=False,
            )
        )

    fig.update_layout(
        title=dict(text="Plantar Pressure Distribution Map", font=dict(size=14, color="#F1F5F9")),
        height=height,
        margin=dict(l=16, r=16, t=42, b=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(range=[0, 1], showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(range=[0, 1.02], showgrid=False, zeroline=False, showticklabels=False),
    )
    return fig


def plot_shoe_schematic(
    selected_state: str,
    recommended_state: str,
    foot_length_mm: float,
    foot_width_mm: float,
    height: int = 340,
) -> go.Figure:
    """Engineering schematic of the planned AdaptiveFit sliding/locking sole mechanism."""
    spec = config.ADAPTIVE_FIT_STATES.get(selected_state, config.ADAPTIVE_FIT_STATES["Medium"])
    ext_len = spec["length_offset_mm"]
    ext_wid = spec["width_offset_mm"]

    # Normalized rail extension factor for schematic geometry
    shift_x = {"Small": -0.05, "Medium": 0.0, "Large": 0.07}.get(selected_state, 0.0)
    expand_y = {"Small": -0.03, "Medium": 0.0, "Large": 0.045}.get(selected_state, 0.0)

    fig = go.Figure()

    # 1. Heel Section (Anchored Base)
    fig.add_shape(
        type="rect", x0=0.08, y0=0.28, x1=0.33, y1=0.72,
        fillcolor="rgba(37, 99, 235, 0.25)", line=dict(color="#3B82F6", width=2),
    )
    fig.add_annotation(x=0.205, y=0.50, text="HEEL<br>BASE", showarrow=False, font=dict(color="#E2E8F0", size=11))

    # 2. Mid-Foot Expandable Sliding Rail Region
    fig.add_shape(
        type="rect", x0=0.34, y0=0.31 - expand_y, x1=0.60 + shift_x * 0.5, y1=0.69 + expand_y,
        fillcolor="rgba(6, 182, 212, 0.20)", line=dict(color="#06B6D4", width=2, dash="dash"),
    )
    fig.add_annotation(
        x=0.47 + shift_x * 0.25, y=0.50,
        text=f"EXPANDABLE<br>MID-SOLE RAIL<br>({spec['lock_notch']})",
        showarrow=False, font=dict(color="#67E8F9", size=10),
    )

    # 3. Forefoot Sliding Section
    fig.add_shape(
        type="rect", x0=0.61 + shift_x * 0.5, y0=0.26 - expand_y, x1=0.88 + shift_x, y1=0.74 + expand_y,
        fillcolor="rgba(16, 185, 129, 0.22)", line=dict(color="#10B981", width=2),
    )
    fig.add_annotation(
        x=0.745 + shift_x * 0.75, y=0.50,
        text="FOREFOOT<br>ADJUSTABLE ZONE",
        showarrow=False, font=dict(color="#A7F3D0", size=11),
    )

    # Mechanical guide rail + locking pins
    fig.add_trace(
        go.Scatter(
            x=[0.28, 0.76 + shift_x * 0.7],
            y=[0.20, 0.20],
            mode="lines+markers",
            line=dict(color="#94A3B8", width=3),
            marker=dict(size=9, color="#38BDF8"),
            name="Sliding Guide Rail",
            hoverinfo="skip",
        )
    )

    notch_x = {"Small": 0.42, "Medium": 0.50, "Large": 0.58}.get(selected_state, 0.50)
    fig.add_trace(
        go.Scatter(
            x=[0.42, 0.50, 0.58],
            y=[0.13, 0.13, 0.13],
            mode="markers+text",
            marker=dict(
                size=[14 if x == notch_x else 9 for x in (0.42, 0.50, 0.58)],
                color=["#F59E0B" if x == notch_x else "#475569" for x in (0.42, 0.50, 0.58)],
            ),
            text=["S", "M", "L"],
            textposition="bottom center",
            textfont=dict(color="#CBD5E1", size=11),
            name="Locking Notches",
            hoverinfo="skip",
        )
    )

    eff_l = foot_length_mm + ext_len
    eff_w = foot_width_mm + ext_wid
    subtitle = (
        f"Selected: {selected_state} | Recommended: {recommended_state} | "
        f"Target Envelope: {eff_l:.1f} mm × {eff_w:.1f} mm (Conceptual Schematic)"
    )

    fig.update_layout(
        title=dict(text=subtitle, font=dict(size=13, color="#F1F5F9")),
        height=height,
        margin=dict(l=16, r=16, t=44, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        xaxis=dict(range=[0.0, 1.02], showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(range=[0.0, 0.90], showgrid=False, zeroline=False, showticklabels=False),
    )
    return fig


def plot_risk_trend(pred_df: pd.DataFrame, risk_threshold: float = 0.60, height: int = 290) -> go.Figure:
    fig = go.Figure()
    if pred_df.empty:
        return _apply_dark_layout(fig, "Slip-Risk Probability Trend", "Probability (%)", height=height)

    ordered = pred_df.sort_values("prediction_id").tail(80)
    x = list(range(len(ordered)))
    fig.add_trace(
        go.Scatter(
            x=x, y=ordered["risk_prob"] * 100.0,
            mode="lines+markers", name="Slip risk",
            line=dict(color="#F87171", width=2, shape="spline"), marker=dict(size=4),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x, y=ordered["confidence"] * 100.0,
            mode="lines", name="Confidence",
            line=dict(color="#8B9098", width=1.4, dash="dot"),
        )
    )
    fig.add_hline(y=risk_threshold * 100.0, line_dash="dash", line_width=1, line_color="rgba(251,191,36,0.6)", annotation_text="Risk gate", annotation_font_color="#FBBF24", annotation_font_size=11)
    fig = _apply_dark_layout(fig, "Slip risk and confidence, recent windows", "", height=height)
    fig.update_yaxes(range=[0, 105], ticksuffix="%")
    return fig


def plot_confusion_matrix(cm: list[list[int]], height: int = 300) -> go.Figure:
    labels = ["Normal (0)", "Slip-Risk (1)"]
    z = np.array(cm) if cm else np.zeros((2, 2), dtype=int)
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[f"Pred {l}" for l in labels],
            y=[f"True {l}" for l in labels],
            text=z,
            texttemplate="%{text}",
            colorscale="Blues",
            showscale=False,
        )
    )
    fig.update_layout(
        title=dict(text="Confusion Matrix (Synthetic Held-Out Subjects)", font=dict(size=14, color="#F1F5F9")),
        height=height,
        margin=dict(l=60, r=20, t=44, b=40),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#CBD5E1", size=12),
    )
    return fig
