"""Plan and record a manual setting for the proposed adjustable sole."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from modules.adaptive_fit import FIT_PREFERENCES, apply_fit_configuration, recommend_adjustment_state
from utils.helpers import get_active_user, get_database, plot_shoe_schematic
from utils.styles import render_page_heading, render_readouts, render_section

db = get_database()
user = get_active_user()

render_page_heading("Sole adjustment", "Preview a position for the proposed sliding sole and save it to the wearer’s profile.")
if not user:
    st.info("Select or create a wearer profile to set a fit.")
    st.stop()

uid = user["user_id"]
states = list(config.ADAPTIVE_FIT_STATES)
current = user["fit_state"] if user["fit_state"] in states else "Medium"
preferred = user["fit_preference"]
preference_index = FIT_PREFERENCES.index(preferred) if preferred in FIT_PREFERENCES else 1

schematic, controls = st.columns([1.6, 1], gap="large")

with controls:
    render_section("Measurements", user["name"])
    with st.container(border=True):
        length_col, width_col = st.columns(2)
        length = length_col.number_input(
            "Length (mm)", 160.0, 340.0, float(user["foot_length_mm"]), 1.0, key=f"af_length_{uid}"
        )
        width = width_col.number_input(
            "Width (mm)", 60.0, 140.0, float(user["foot_width_mm"]), 1.0, key=f"af_width_{uid}"
        )
        size = st.number_input(
            "Shoe size (EU)", 32.0, 50.0, float(user["shoe_size_eu"]), 0.5, key=f"af_eu_{uid}"
        )
        preference = st.selectbox("Fit preference", FIT_PREFERENCES, index=preference_index, key=f"af_pref_{uid}")
        recommendation = recommend_adjustment_state(length, width, size, preference)
        selected = st.segmented_control(
            "Sole position", states, default=current, key=f"af_state_{uid}"
        ) or current
        notes = st.text_input("Notes (optional)", key=f"af_notes_{uid}")
        if st.button("Apply Fit Configuration", type="primary", width="stretch"):
            try:
                apply_fit_configuration(db, uid, length, width, size, selected, preference, notes)
                st.toast(f"Saved {selected.lower()} fit for {user['name']}.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save the fit: {exc}")

with schematic:
    spec = config.ADAPTIVE_FIT_STATES[selected]
    render_readouts(
        ("Saved position", current),
        ("Suggested position", recommendation["recommended_state"]),
        ("Selected notch", spec["lock_notch"]),
    )
    render_section("Sole preview", "Mechanical concept")
    figure = plot_shoe_schematic(
        selected_state=selected, recommended_state=recommendation["recommended_state"],
        foot_length_mm=length, foot_width_mm=width, height=350,
    )
    st.plotly_chart(figure.update_layout(title_text=" "), width="stretch")
    st.caption(
        f"Selected offsets: {spec['length_offset_mm']:+.1f} mm length, "
        f"{spec['width_offset_mm']:+.1f} mm width. Saving records a software setting only."
    )

fit_history = db.get_fit_history(uid, limit=50)
with st.expander("Saved adjustments", expanded=bool(fit_history)):
    if fit_history:
        fields = {
            "created_at": "Saved", "adjustment_state": "Position", "lock_notch": "Notch",
            "recommended_state": "Suggested", "foot_length_mm": "Length (mm)", "foot_width_mm": "Width (mm)",
            "shoe_size_eu": "EU size", "notes": "Notes", "record_id": "ID",
        }
        st.dataframe(pd.DataFrame(fit_history)[list(fields)].rename(columns=fields), hide_index=True, width="stretch")
    else:
        st.caption("No adjustments saved for this wearer.")
