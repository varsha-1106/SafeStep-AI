"""Shoe view and Walker view: one Three.js component driven by the simulated state.

Source: frontend/*.mjs, bundled to assets/safestep_view.bundle.js (`npm run build` in frontend/).
Models are served by Streamlit static serving from static/models/ (see assets/CREDITS.md).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import streamlit as st

_BUNDLE = Path(__file__).resolve().parents[1] / "assets" / "safestep_view.bundle.js"
_CSS = ":host { display: block; height: 100%; }"
VIEWS = {"Shoe view": "shoe", "Walker view": "walker"}

# Model files under static/models/. The SafeStep exports are the default; the legacy
# files (sneaker.glb, xbot.glb) stay available, and the viewer falls back gracefully
# on them (generic sneaker, procedural cautious walk and stumble). Override to try them:
#   SAFESTEP_SHOE_MODEL=sneaker.glb SAFESTEP_WALKER_MODEL=xbot.glb streamlit run app.py
SHOE_MODEL = os.environ.get("SAFESTEP_SHOE_MODEL") or "safestep_shoe.glb"
WALKER_MODEL = os.environ.get("SAFESTEP_WALKER_MODEL") or "safestep_walker.glb"


def _component_js() -> str:
    if not _BUNDLE.is_file():
        return (
            "export default function (component) {\n"
            "  const note = document.createElement('p');\n"
            "  note.textContent = '3D view bundle is missing. Run npm run build in frontend/.';\n"
            "  component.parentElement.append(note);\n"
            "}\n"
        )
    # A leading comment keeps this an inline module rather than a file path.
    return "/* SafeStep 3D views */\n" + _BUNDLE.read_text(encoding="utf-8")


_JS = _component_js()
_COMPONENT = None


def _component():
    """Register on the active Streamlit runtime. Each AppTest run has its own registry."""
    global _COMPONENT
    from streamlit.runtime import Runtime

    if Runtime.exists():
        registry = Runtime.instance().bidi_component_registry
        if registry.get("safestep_view") is None or _COMPONENT is None:
            _COMPONENT = st.components.v2.component("safestep_view", js=_JS, css=_CSS)
    elif _COMPONENT is None:
        _COMPONENT = st.components.v2.component("safestep_view", js=_JS, css=_CSS)
    return _COMPONENT


def _static_url(name: str) -> str:
    """URL of a file in static/models/ for the browser.

    Without a configured base path the URL is relative ("app/static/models/x.glb")
    so the browser resolves it against the page. That keeps it working when a
    proxy mounts the app under a prefix it doesn't tell Streamlit about, as
    Community Cloud does ("/~/+/"); an absolute "/app/static/..." would hit the
    proxy's own page there and load HTML instead of the model.
    """
    name = Path(name).name  # a bare file name inside static/models/
    base = (st.get_option("server.baseUrlPath") or "").strip("/")
    return f"/{base}/app/static/models/{name}" if base else f"app/static/models/{name}"


def _number(sample: dict[str, Any] | None, key: str, default: float = 0.0) -> float:
    if not sample or sample.get(key) is None:
        return default
    return float(sample[key])


def render_gait_view(
    sample: dict[str, Any] | None,
    decision: Any,
    scenario: str,
    *,
    view: str,
    key: str,
    height: int = 520,
) -> None:
    """Draw the shoe or the walker for the current simulated window."""
    status = "IDLE"
    if decision is not None and getattr(decision, "decision_status", None):
        status = str(decision.decision_status)
    alert = st.session_state.get("last_alert_event") or {}
    _component()(
        key=key,
        width="stretch",
        height=height,
        data={
            "view_id": key,
            "view": view if view in VIEWS.values() else "shoe",
            "status": status,
            "paused": bool(st.session_state.get("sim_paused")),
            "alarm_id": alert.get("alert_id") if status == "RISK CONFIRMED" else None,
            "scenario": (sample or {}).get("scenario") or scenario or "Normal Walking",
            "heel": _number(sample, "heel"),
            "mid": _number(sample, "mid"),
            "toe": _number(sample, "toe"),
            "ax": _number(sample, "ax"),
            "ay": _number(sample, "ay"),
            "az": _number(sample, "az", 9.81),
            "gx": _number(sample, "gx"),
            "gy": _number(sample, "gy"),
            "gz": _number(sample, "gz"),
            "assets": {"shoe": _static_url(SHOE_MODEL), "walker": _static_url(WALKER_MODEL)},
        },
    )
