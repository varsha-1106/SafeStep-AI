"""Industrial AI UI styling helpers and top status header for SafeStep AI."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

import config


CUSTOM_CSS = """
<style>
/* Compact industrial polish */
.block-container {
    padding-top: 1.4rem;
    padding-bottom: 2rem;
}
.safestep-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    background: #111827;
    border: 1px solid #1E293B;
    border-left: 4px solid #2563EB;
    border-radius: 8px;
    padding: 0.75rem 1.1rem;
    margin-bottom: 1rem;
}
.safestep-header-title {
    font-size: 0.95rem;
    font-weight: 600;
    color: #F8FAFC;
    letter-spacing: 0.01em;
}
.safestep-header-sub {
    font-size: 0.78rem;
    color: #94A3B8;
}
.safestep-pills {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
}
.ss-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.25rem 0.6rem;
    border-radius: 6px;
    font-size: 0.76rem;
    font-weight: 600;
    border: 1px solid #334155;
    background: #0F172A;
    color: #E2E8F0;
}
.ss-pill-blue { border-color: #2563EB; color: #93C5FD; background: rgba(37, 99, 235, 0.14); }
.ss-pill-cyan { border-color: #06B6D4; color: #67E8F9; background: rgba(6, 182, 212, 0.12); }
.ss-pill-green { border-color: #10B981; color: #6EE7B7; background: rgba(16, 185, 129, 0.14); }
.ss-pill-amber { border-color: #F59E0B; color: #FCD34D; background: rgba(245, 158, 11, 0.14); }
.ss-pill-red { border-color: #EF4444; color: #FCA5A5; background: rgba(239, 68, 68, 0.16); }

.status-banner {
    border-radius: 8px;
    padding: 0.9rem 1.1rem;
    border: 1px solid #1E293B;
    margin-bottom: 0.85rem;
}
.status-GREEN { background: rgba(16, 185, 129, 0.12); border-left: 5px solid #10B981; }
.status-AMBER { background: rgba(245, 158, 11, 0.12); border-left: 5px solid #F59E0B; }
.status-RED { background: rgba(239, 68, 68, 0.15); border-left: 5px solid #EF4444; }
</style>
"""


def inject_custom_css() -> None:
    st.html(CUSTOM_CSS)


def render_top_header(
    page_title: str,
    user: dict[str, Any] | None,
    mode: str,
    connection_label: str,
    unack_alerts: int,
) -> None:
    """Render the persistent industrial top telemetry header bar."""
    now_str = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
    user_label = user["name"] if user else "No Active User"
    mode_cls = "ss-pill-cyan" if mode == "SIMULATION" else "ss-pill-blue"
    mode_txt = "SIMULATION MODE" if mode == "SIMULATION" else "HARDWARE MODE"

    if unack_alerts > 0:
        alert_cls = "ss-pill-red"
        alert_txt = f"{unack_alerts} Active Alert{'s' if unack_alerts != 1 else ''}"
    else:
        alert_cls = "ss-pill-green"
        alert_txt = "Alerts Clear"

    conn_cls = "ss-pill-green" if ("Active" in connection_label or "Connected" in connection_label) else "ss-pill"

    st.html(
        f"""
        <div class="safestep-header">
            <div>
                <div class="safestep-header-title">{config.APP_NAME} &nbsp;|&nbsp; {page_title}</div>
                <div class="safestep-header-sub">{now_str} &nbsp;&bull;&nbsp; Active Profile: <strong>{user_label}</strong></div>
            </div>
            <div class="safestep-pills">
                <span class="ss-pill {mode_cls}">{mode_txt}</span>
                <span class="ss-pill {conn_cls}">{connection_label}</span>
                <span class="ss-pill {alert_cls}">{alert_txt}</span>
            </div>
        </div>
        """
    )


def render_status_banner(indicator_color: str, status_title: str, detail_text: str) -> None:
    """Render GREEN / AMBER / RED hazard assessment banner."""
    safe_color = indicator_color if indicator_color in ("GREEN", "AMBER", "RED") else "AMBER"
    st.html(
        f"""
        <div class="status-banner status-{safe_color}">
            <div style="font-size: 1.05rem; font-weight: 700; color: #F8FAFC; margin-bottom: 0.2rem;">
                [{safe_color}] {status_title}
            </div>
            <div style="font-size: 0.88rem; color: #CBD5E1;">{detail_text}</div>
        </div>
        """
    )
