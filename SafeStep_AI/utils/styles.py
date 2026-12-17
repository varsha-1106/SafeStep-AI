"""SafeStep AI design system: one dark, calm surface in the style of Oura/Whoop and Linear.

Rules the UI follows
- One hero status per screen. Everything else is secondary.
- Words and meters up front; exact numbers live under "Details".
- 4/8 px spacing scale, Inter, three text sizes (12 / 14 / 44) plus section titles at 15.
- Colour means state only: green NORMAL, amber UNCERTAIN, red RISK CONFIRMED.
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

import config

STATE_COLORS = {
    "NORMAL": "#34D399",
    "UNCERTAIN": "#FBBF24",
    "RISK CONFIRMED": "#F87171",
    "IDLE": "#6B7280",
}

CUSTOM_CSS = """
<style>
:root {
  --ss-bg: #0B0C0E;
  --ss-surface: #121418;
  --ss-surface-2: #171A1F;
  --ss-line: rgba(255,255,255,0.07);
  --ss-line-strong: rgba(255,255,255,0.12);
  --ss-text: #E6E8EB;
  --ss-muted: #8B9098;
  --ss-faint: #5D636C;
  --ss-green: #34D399;
  --ss-amber: #FBBF24;
  --ss-red: #F87171;
  --ss-radius: 14px;
}

/* Page rhythm */
.block-container { padding-top: 1.25rem; padding-bottom: 3rem; max-width: 1360px; }
[data-testid="stVerticalBlock"] { gap: 0.75rem; }
h1, h2, h3 { letter-spacing: -0.01em; }
[data-testid="stHeader"] { background: transparent; }

/* Bordered containers become quiet surfaces */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {
  border-color: var(--ss-line) !important;
  border-radius: var(--ss-radius) !important;
  background: var(--ss-surface);
}
[data-testid="stMetric"] { background: transparent; }
[data-testid="stMetricLabel"] p { color: var(--ss-muted); font-size: 12px; }
[data-testid="stMetricValue"] { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }

/* Tabs: underline style */
[data-baseweb="tab-list"] { gap: 20px; border-bottom: 1px solid var(--ss-line); }
[data-baseweb="tab"] { padding: 8px 0 10px; font-size: 13px; color: var(--ss-muted); }
[data-baseweb="tab"][aria-selected="true"] { color: var(--ss-text); }
[data-testid="stExpander"] details { border-color: var(--ss-line); border-radius: 12px; }

/* Sidebar */
[data-testid="stSidebar"] { border-right: 1px solid var(--ss-line); }
[data-testid="stSidebarNav"] a span { font-size: 13px; }

/* Streamlit fades elements to 33% while it reruns. With a live update every second or so
   that reads as flicker, so keep them solid. */
[data-testid="stLayoutWrapper"]:has(> .st-key-ss_beep) { display: none; }
[data-stale="true"] { opacity: 1 !important; transition: none !important; }

/* Slim top bar */
.ss-topbar { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;
  padding: 2px 2px 14px; margin-bottom: 4px; border-bottom: 1px solid var(--ss-line); }
.ss-crumb { font-size: 13px; color: var(--ss-muted); }
.ss-crumb strong { color: var(--ss-text); font-weight: 600; font-size: 15px; margin-left: 6px; }
.ss-meta { display:flex; gap:16px; align-items:center; font-size:12px; color: var(--ss-muted); }
.ss-meta span { display:inline-flex; align-items:center; gap:6px; }
.ss-meta i { width:6px; height:6px; border-radius:50%; background: var(--ss-faint); display:inline-block; }
.ss-meta .ok i { background: var(--ss-green); }
.ss-meta .warn { color: #FCA5A5; }
.ss-meta .warn i { background: var(--ss-red); }

/* Hero status */
.ss-hero { position:relative; overflow:hidden; height: 100%; min-height: 520px; box-sizing: border-box;
  display:flex; flex-direction:column; padding: 28px 28px 24px; border-radius: var(--ss-radius);
  background: var(--ss-surface); border: 1px solid var(--ss-line); }
.ss-hero::before { content:""; position:absolute; inset:-40% -40% auto auto; width: 420px; height: 420px; border-radius: 50%;
  background: radial-gradient(closest-side, color-mix(in srgb, var(--c) 22%, transparent), transparent);
  pointer-events:none; }
.ss-kicker { display:flex; align-items:center; gap:8px; font-size:12px; font-weight:500; color: var(--ss-muted);
  letter-spacing: .06em; text-transform: uppercase; }
.ss-live { width:8px; height:8px; border-radius:50%; background: var(--c); box-shadow: 0 0 0 4px color-mix(in srgb, var(--c) 20%, transparent); }
.ss-hero[data-live="1"] .ss-live { animation: ssLive 1.25s ease-in-out infinite; }
@keyframes ssLive { 50% { box-shadow: 0 0 0 8px color-mix(in srgb, var(--c) 0%, transparent); } }
.ss-word { margin: 18px 0 8px; font-size: 44px; line-height: 1.05; font-weight: 650; letter-spacing: -0.02em; color: var(--c); }
.ss-line { margin: 0; max-width: 34ch; font-size: 15px; line-height: 1.5; color: var(--ss-text); }
.ss-gates { margin-top: auto; display:flex; flex-direction:column; gap: 18px; padding-top: 28px; }
.ss-gate-head { display:flex; justify-content:space-between; align-items:baseline; font-size: 12px; color: var(--ss-muted); margin-bottom: 8px; }
.ss-gate-head b { font-weight: 500; color: var(--ss-text); font-size: 13px; }
.ss-meter { position:relative; height: 6px; border-radius: 3px; background: rgba(255,255,255,0.06); }
.ss-meter > i { position:absolute; left:0; top:0; bottom:0; border-radius: 3px; background: var(--m, var(--ss-muted)); transition: width .6s ease; }
.ss-meter > u { position:absolute; top:-4px; bottom:-4px; width: 2px; border-radius: 1px; background: rgba(255,255,255,0.45); text-decoration: none; }
.ss-pips { display:flex; gap: 6px; }
.ss-pips i { flex: 1; height: 6px; border-radius: 3px; background: rgba(255,255,255,0.06); }
.ss-pips i.on { background: var(--m, var(--ss-red)); }
.ss-foot { display:flex; gap: 18px; flex-wrap: wrap; margin-top: 22px; padding-top: 16px; border-top: 1px solid var(--ss-line);
  font-size: 12px; color: var(--ss-muted); }
.ss-foot b { color: var(--ss-text); font-weight: 500; }

/* Compact status strip for secondary pages */
.ss-strip { display:flex; align-items:center; gap: 14px; flex-wrap: wrap; padding: 12px 16px; border-radius: 12px;
  background: var(--ss-surface); border: 1px solid var(--ss-line); border-left: 3px solid var(--c); }
.ss-strip-word { font-weight: 650; font-size: 15px; color: var(--c); }
.ss-strip-line { font-size: 13px; color: var(--ss-text); flex: 1; min-width: 220px; }
.ss-strip-meta { font-size: 12px; color: var(--ss-muted); }

/* Secondary pages */
.ss-page-heading { padding: 18px 0 9px; }
.ss-page-heading h1 { margin: 0; padding: 0; font-size: clamp(30px, 4vw, 42px);
  line-height: 1.08; letter-spacing: -0.045em; font-weight: 650; overflow-wrap: anywhere; }
.ss-page-heading p { margin: 10px 0 0; color: #a5abb5; max-width: 68ch; line-height: 1.55; }
.ss-readouts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 135px), 1fr));
  gap: 1px; border-block: 1px solid var(--ss-line); }
.ss-readouts div { display: flex; flex-direction: column; gap: 4px; min-width: 0;
  padding: 12px 14px; border-inline-start: 1px solid var(--ss-line); }
.ss-readouts dt { order: 2; color: #a5abb5; font-size: 12px; }
.ss-readouts dd { margin: 0; color: var(--ss-text); font-size: 19px; font-weight: 600;
  font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.stHtml dl.ss-readouts { margin: 0 0 4px; padding-inline: 0 !important; }

/* Section heading */
.ss-section { display:flex; justify-content:space-between; align-items:baseline; margin: 8px 0 -2px; }
.ss-section h2 { margin:0; padding:0; font-size: 15px; font-weight: 600; color: var(--ss-text); }
.ss-section span { font-size: 12px; color: var(--ss-muted); }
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
    """One quiet line: where you are, whose data, and whether anything needs attention."""
    user_label = html.escape(user["name"]) if user else "No active user"
    mode_txt = "Simulation" if mode == "SIMULATION" else "Hardware"
    conn_ok = "Active" in connection_label or "Connected" in connection_label
    if unack_alerts > 0:
        alert_html = f'<span class="warn"><i></i>{unack_alerts} unacknowledged alert{"s" if unack_alerts != 1 else ""}</span>'
    else:
        alert_html = '<span class="ok"><i></i>No open alerts</span>'
    st.html(
        f"""
        <div class="ss-topbar">
          <div class="ss-crumb">{html.escape(config.APP_NAME)} /<strong>{html.escape(page_title)}</strong></div>
          <div class="ss-meta">
            <span>{user_label}</span>
            <span class="{'ok' if conn_ok else ''}"><i></i>{html.escape(connection_label) if mode_txt.lower() in connection_label.lower() else f"{mode_txt} · {html.escape(connection_label)}"}</span>
            {alert_html}
          </div>
        </div>
        """
    )


def render_section(title: str, hint: str = "") -> None:
    hint_html = f"<span>{html.escape(hint)}</span>" if hint else ""
    st.html(f'<div class="ss-section"><h2>{html.escape(title)}</h2>{hint_html}</div>')


def render_page_heading(title: str, description: str = "") -> None:
    detail = f"<p>{html.escape(description)}</p>" if description else ""
    st.html(f'<header class="ss-page-heading"><h1>{html.escape(title)}</h1>{detail}</header>')


def render_readouts(*items: tuple[str, str]) -> None:
    readings = "".join(
        f"<div><dt>{html.escape(label)}</dt><dd>{html.escape(value)}</dd></div>"
        for label, value in items
    )
    st.html(f'<dl class="ss-readouts">{readings}</dl>')


def _meter(fraction: float, gate: float | None, color: str) -> str:
    width = max(0.0, min(1.0, fraction)) * 100.0
    gate_html = f'<u style="left:calc({gate * 100.0:.1f}% - 1px)"></u>' if gate is not None else ""
    return f'<div class="ss-meter" style="--m:{color}"><i style="width:{width:.1f}%"></i>{gate_html}</div>'


def risk_word(risk_prob: float | None, gate: float) -> str:
    if risk_prob is None:
        return "—"
    if risk_prob >= gate:
        return "High"
    if risk_prob >= gate * 0.6:
        return "Elevated"
    return "Low"


def confidence_word(conf: float | None, gate: float) -> str:
    if conf is None:
        return "—"
    if conf < gate:
        return "Too low to decide"
    return "High" if conf >= 0.85 else "Sufficient"


def render_status_hero(view: dict[str, Any]) -> None:
    """The one hero status. `view` comes from monitor_layout.status_view()."""
    status = view["status"]
    color = STATE_COLORS.get(status, STATE_COLORS["IDLE"])
    risk = view.get("risk_prob")
    conf = view.get("confidence")
    risk_gate = view["risk_gate"]
    conf_gate = view["conf_gate"]
    risk_color = STATE_COLORS["RISK CONFIRMED"] if risk is not None and risk >= risk_gate else (
        STATE_COLORS["UNCERTAIN"] if risk is not None and risk >= risk_gate * 0.6 else "#9CA3AF")
    conf_color = STATE_COLORS["UNCERTAIN"] if conf is not None and conf < conf_gate else "#9CA3AF"
    need = int(view["windows_needed"])
    windows = min(int(view.get("windows") or 0), need)
    pips = "".join(f'<i class="{"on" if i < windows else ""}"></i>' for i in range(need))
    word = {"IDLE": "Waiting", "NORMAL": "Normal", "UNCERTAIN": "Uncertain", "RISK CONFIRMED": "Slip risk"}.get(status, status)

    st.html(
        f"""
        <section class="ss-hero" style="--c:{color}" data-live="{1 if view.get('live') else 0}" data-status="{html.escape(status)}">
          <div class="ss-kicker"><span class="ss-live"></span>{'Live gait status' if view.get('live') else 'Paused · last reading' if view.get('paused') else 'Gait status'}</div>
          <div class="ss-word">{html.escape(word)}</div>
          <p class="ss-line">{html.escape(view['headline'])}</p>
          <div class="ss-gates">
            <div>
              <div class="ss-gate-head"><span>Slip risk</span><b>{risk_word(risk, risk_gate)}</b></div>
              {_meter(risk or 0.0, risk_gate, risk_color)}
            </div>
            <div>
              <div class="ss-gate-head"><span>Model confidence</span><b>{confidence_word(conf, conf_gate)}</b></div>
              {_meter(conf or 0.0, conf_gate, conf_color)}
            </div>
            <div>
              <div class="ss-gate-head"><span>Risk windows in a row</span><b>{windows} of {need}</b></div>
              <div class="ss-pips" style="--m:{STATE_COLORS['RISK CONFIRMED'] if windows else '#9CA3AF'}">{pips}</div>
            </div>
          </div>
          <div class="ss-foot">
            <span>Shoe haptics <b>{html.escape(view['haptics'])}</b></span>
            <span>Alert cooldown <b>{html.escape(view['cooldown'])}</b></span>
          </div>
        </section>
        """
    )


def render_status_strip(view: dict[str, Any]) -> None:
    """Compact version of the hero for pages whose main job is something else."""
    status = view["status"]
    color = STATE_COLORS.get(status, STATE_COLORS["IDLE"])
    word = {"IDLE": "Waiting", "NORMAL": "Normal", "UNCERTAIN": "Uncertain", "RISK CONFIRMED": "Slip risk"}.get(status, status)
    st.html(
        f"""
        <div class="ss-strip" style="--c:{color}">
          <span class="ss-strip-word">{html.escape(word)}</span>
          <span class="ss-strip-line">{html.escape(view['headline'])}</span>
          <span class="ss-strip-meta">Risk {risk_word(view.get('risk_prob'), view['risk_gate']).lower()} ·
            {min(int(view.get('windows') or 0), int(view['windows_needed']))} of {int(view['windows_needed'])} windows · haptics {html.escape(view['haptics'].lower())}</span>
        </div>
        """
    )
